"""Is this episode already posted in the channel of the series?  (The autorename bot asks before it offers to upload one.)

The posts of a channel do not say which season they belong to.  The season comes from the BANNER above them: a post (usually a
picture with a caption) that has a line like

    🎬Title : Black Clover Season 2

Every post below a banner, up to the next banner, belongs to that banner's season.  So the episode is looked for only inside
the section of the right banner - season 2 episode 22 is never taken from the section of a season 3 banner.

The title of the banner is matched loosely (the format says "Naruto", the banner "Naruto Shippuden Season 2"), but a season
alone never matches: the title has to fit too.  Nothing else in a post is read for the season.

Some channels post a whole range of episodes in one post ("Episodes 361 to 380 - Click the button below to download", with
buttons such as "Download Episodes 361 to 380").  Such a post holds the episode too, but its link is the link of the range, which
is never replaced: it is found only when no post of the episode itself is (``Found.span`` is the range it holds).
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from telethon import errors, types

from .replace_engine import TelegramStuck, fetch_messages, get_top_id, is_skippable
from .tgutil import button_url, explain_rpc, peer_of, with_url

log = logging.getLogger(__name__)

WINDOW = 100  # message ids asked for in one request (Telegram's maximum)
SCAN_IDS = 6000  # the scan reads at most this many ids, counted down from the newest post ...
SCAN_SECONDS = 80.0  # ... and for at most this long (the autorename bot stops waiting after two minutes)
UP_WINDOWS = 30  # windows looked at upwards from the newest post My posts knows, to find the real newest post
EMPTY_TOP = 60  # windows without a post tolerated at the top (the channel's event counter can be far above its newest id)


class Problem(Exception):
    """The check could not be made: the reason goes back to the autorename bot as it is."""


def words_of(text: Optional[str]) -> tuple:
    """The words of a name: lower case, no punctuation ("Bleach: Thousand-Year Blood War" -> bleach thousand year blood war)."""
    return tuple(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", text or "").casefold()).split())


# ------------------------------------------------------------------------------------------------------- titles
_SEASON_WORD = re.compile(r"(?i)\bseason[\s._:-]*0*(\d{1,3})(?!\d)")  # Season 2, season2, Season: 02
_SEASON_ORD = re.compile(r"(?i)\b0*(\d{1,3})(?:st|nd|rd|th)[\s._-]+season\b")  # 2nd Season
_SEASON_S = re.compile(r"(?<![A-Za-z0-9'’])[Ss]0*(\d{1,2})(?![A-Za-z0-9])")  # S2, S02, (S3)
_SEASON_ANY = re.compile(r"(?i)\bseasons?\b")
_GROUPS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}")
_BANNER = re.compile(r"(?im)^[^\w\n]*?🎬️?[ \t]*title[ \t]*[:：][ \t]*(.*?)[ \t]*$")


@dataclass(frozen=True)
class TitleInfo:
    shown: str  # the title as written, spaces tidied: "Naruto Shippuden Season 2"
    name: str  # ... without its season marker and (brackets): "Naruto Shippuden"
    words: tuple  # the same as words
    season: Optional[int] = None  # the season number the title says; None when it says none
    vague: bool = False  # it talks about a season without saying which ("Final Season", "Seasons 1-5") or says two different ones


def parse_title(raw: Optional[str]) -> TitleInfo:
    """A title ("Black Clover Season 2", "Attack on Titan (S3)", "Naruto 2nd Season", "Bleach [1080p]") into its name and season."""
    shown = " ".join((raw or "").split())
    numbers = {int(m.group(1)) for rx in (_SEASON_WORD, _SEASON_ORD, _SEASON_S) for m in rx.finditer(shown)}
    vague = len(numbers) > 1 or (not numbers and bool(_SEASON_ANY.search(shown)))
    rest = shown
    while True:  # brackets inside brackets too
        again = _GROUPS.sub(" ", rest)
        if again == rest:
            break
        rest = again
    for rx in (_SEASON_WORD, _SEASON_ORD, _SEASON_S):
        rest = rx.sub(" ", rest)
    if vague:
        rest = _SEASON_ANY.sub(" ", rest)
    name = " ".join(rest.split())
    return TitleInfo(shown, name, words_of(name), next(iter(numbers)) if len(numbers) == 1 else None, vague)


def banner_season(info: TitleInfo) -> Optional[int]:
    """The season a banner stands for: the one its title says, 1 when it says none, None (never matches) when it is vague."""
    if info.vague:
        return None
    return 1 if info.season is None else info.season


def title_tier(query: tuple, banner: tuple) -> Optional[int]:
    """How well the name of a banner fits the name asked for: 0 the same words, 1 one starts with the other ("naruto" and
    "naruto shippuden"), 2 all the words of the shorter one are in the other; None - it is another series."""
    if not query or not banner:
        return None
    if query == banner:
        return 0
    short, long = sorted((query, banner), key=len)
    if long[: len(short)] == short:
        return 1
    return 2 if set(short) <= set(long) else None


def banner_title(text: Optional[str]) -> Optional[str]:
    """The title of a banner post (the text after "🎬Title :"); None for any other post."""
    m = _BANNER.search(text or "")
    return m.group(1) if m else None


# ------------------------------------------------------------------------------------------------------- episodes
_EPISODE = re.compile(r"(?i)\b(?:episode|ep)\.?[ \t]*[:#-]?[ \t]*0*(\d{1,4})\b")


def episodes_in(text: Optional[str]) -> frozenset:
    """The episode numbers a text names ("Episode 08", "Ep. 8", "EP08"; "Episodes 01 to 20" names none)."""
    return frozenset(int(m.group(1)) for m in _EPISODE.finditer(text or ""))


_RANGE = re.compile(
    r"(?i)\b(?P<label>episodes?|eps?)\.?[ \t]*[:#]?[ \t]*0*(?P<a>\d{1,4})[ \t]*(?P<sep>to|till|until|[-–—~])[ \t]*"
    r"(?:(?:episodes?|eps?|e)\.?[ \t]*[:#]?[ \t]*)?0*(?P<b>\d{1,4})\b"
)
_DASHES = "-–—~"


def ranges_in(text: Optional[str]) -> tuple:
    """The ranges of episodes a text names, as (first, last): "Episodes 01 to 20", "Eps 21-40", "Ep. 05 till 10", "Episodes 5 – 10".
    A range runs upwards ("Episodes 20 to 1" is none); a dash after a singular word ("Episode 5 - 10") is no range."""
    found: list = []
    for m in _RANGE.finditer(text or ""):
        first, last = int(m.group("a")), int(m.group("b"))
        if first > last or (m.group("sep") in _DASHES and m.group("label").casefold() in ("episode", "ep")):
            continue
        if (first, last) not in found:
            found.append((first, last))
    return tuple(found)


@dataclass(frozen=True)
class PostInfo:
    """What the check needs of a post of the channel."""

    id: int
    episodes: frozenset  # the episodes its text or the name of one of its link buttons names
    buttons: tuple  # its link buttons: (row, column, name, url, episodes the name names)
    ranges: tuple = ()  # the ranges of episodes its text or the name of one of its link buttons names: (first, last), see ranges_in


def read_post(m) -> PostInfo:
    buttons = []
    markup = getattr(m, "reply_markup", None)
    if isinstance(markup, types.ReplyInlineMarkup):
        for r, row in enumerate(markup.rows):
            for c, b in enumerate(row.buttons):
                url = button_url(b)
                if url:
                    label = getattr(b, "text", "") or ""
                    buttons.append((r, c, label, url, episodes_in(label)))
    named = set(episodes_in(getattr(m, "message", "")))
    ranges = list(ranges_in(getattr(m, "message", "")))
    for b in buttons:
        named |= b[4]
        ranges += [r for r in ranges_in(b[2]) if r not in ranges]
    return PostInfo(m.id, frozenset(named), tuple(buttons), tuple(ranges))


def pick_button(post: PostInfo, episode: int) -> Optional[tuple]:
    """The link button of an episode post that holds the episode's link: the one whose name says the episode (when exactly one
    does), else the only link button of the post (when its name does not say another episode); else None - the post cannot be
    changed automatically.  One function for the check and for the replacement, so they never disagree."""
    named = [b for b in post.buttons if episode in b[4]]
    if len(named) == 1:
        return named[0]
    if not named and len(post.buttons) == 1 and not post.buttons[0][4]:
        return post.buttons[0]
    return None


def span_of(post: PostInfo, episode: int) -> Optional[tuple]:
    """The range of episodes (first, last) the post names that holds the episode - the narrowest one when it names several; None."""
    inside = [r for r in post.ranges if r[0] <= episode <= r[1]]
    return min(inside, key=lambda r: (r[1] - r[0], r[0])) if inside else None


def range_button(post: PostInfo, episode: int) -> Optional[tuple]:
    """The link button of a post of a range of episodes that is for the episode: the one whose name gives a range with the episode in
    it (when exactly one does), else the only link button of the post (when its name gives no range); else None."""
    named = [b for b in post.buttons if any(a <= episode <= z for a, z in ranges_in(b[2]))]
    if len(named) == 1:
        return named[0]
    if len(post.buttons) == 1 and not ranges_in(post.buttons[0][2]):
        return post.buttons[0]
    return None


def relinked(markup, row: int, column: int, url: str):
    """The keyboard with the link of the button at (row, column) changed to `url`; every other button stays as it is."""
    rows = []
    for r, kr in enumerate(markup.rows):
        buttons = list(kr.buttons)
        if r == row:
            buttons[column] = with_url(buttons[column], url)
        rows.append(types.KeyboardButtonRow(buttons))
    return types.ReplyInlineMarkup(rows)


# ---------------------------------------------------------------------------------------------------- the answer
@dataclass
class Banner:
    id: int
    shown: str  # its title as written ("Black Clover Season 2")
    name: str  # ... without the season marker ("Black Clover")
    words: tuple
    tier: int  # how well the title fits (see title_tier)
    posts: list  # the posts of its season (PostInfo), newest first


@dataclass
class Found:
    banner: Banner
    post: PostInfo
    button: Optional[tuple]  # (row, column, name, url, episodes) of the button that holds the link; None when a post of a range has none that is clear
    notes: list = field(default_factory=list)
    span: Optional[tuple] = None  # (first, last): the post holds a range of episodes with this episode in it (its link is the link of the range)


@dataclass
class Outcome:
    found: Optional[Found] = None
    notes: list = field(default_factory=list)  # only what is worth telling when nothing was found


def decide(banners: list, asked: str, season: int, episode: int) -> Outcome:
    """The answer from the banners of the wanted season whose title fits (newest first)."""
    if not banners:
        return Outcome()
    best = min(b.tier for b in banners)
    nearest = [b for b in banners if b.tier == best]
    names = {}
    for b in nearest:
        names.setdefault(b.words, b.name)
    if len(names) > 1:
        shown = ", ".join(sorted(names.values(), key=str.casefold)[:5])
        return Outcome(notes=[f"Several banners match “{asked}” season {season}: {shown} - I cannot tell which series it is."])
    banner = nearest[0]  # the same banner more than once: the newest one counts
    ep = f"{episode:02d}"
    hits = [p for p in banner.posts if p.buttons and episode in p.episodes]
    usable = [(p, pick_button(p, episode)) for p in hits]
    usable = [(p, b) for p, b in usable if b is not None]
    if not usable:
        ranged = [p for p in banner.posts if p.buttons and span_of(p, episode)]  # (newest first, like all the posts)
        if ranged:  # no post of the episode itself that can be used: it is in a post of a range of episodes
            post = ranged[0]
            notes = [f"Episode {ep} is in {len(ranged)} ranged posts of that season; the newest one (message {post.id}) is used."] if len(ranged) > 1 else []
            return Outcome(found=Found(banner, post, range_button(post, episode), notes, span_of(post, episode)))
        if not hits:
            return Outcome()
        p = hits[0]
        why = "its only link button names another episode" if len(p.buttons) == 1 else f"its post has {len(p.buttons)} link buttons and none is clearly the episode"
        return Outcome(notes=[f"Episode {ep} is already posted (message {p.id}) but {why}, so I cannot replace its link automatically."])
    post, button = usable[0]
    notes = []
    if len(hits) > 1:
        notes.append(f"Episode {ep} is in {len(hits)} posts of that season; the newest one I can change (message {post.id}) is used.")
    return Outcome(found=Found(banner, post, button, notes))


# ------------------------------------------------------------------------------------------------------- the scan
async def _read(client, peer, ids: list) -> list:
    try:
        return await fetch_messages(client, peer, ids)
    except errors.RPCError as e:
        raise Problem(f"Telegram would not let the bot read the channel: {explain_rpc(e)}")
    except TelegramStuck as e:
        raise Problem(str(e))


async def _newest(ctx, ch) -> int:
    """Where the scan starts: the newest message id of the channel, or - when nothing better is known - something above it."""
    client, peer = ctx.client, peer_of(ch)
    saved = await ctx.db.max_saved_id(ch.id)
    if saved:  # My posts knows the channel: look upwards from its newest post
        first = newest = saved
        for _ in range(UP_WINDOWS):
            live = [m for m in await _read(client, peer, list(range(first, first + WINDOW))) if not is_skippable(m)]
            if not live:
                break
            newest = max(m.id for m in live)
            first = newest + 1
        return newest
    top = await get_top_id(client, peer)  # the event counter: never below the newest id, but it can be far above it
    if not top:
        raise Problem("I could not find out where the newest post of the channel is.")
    return top


async def find_episode(ctx, ch, *, asked: str, season: int, episode: int, clock=time.monotonic) -> Outcome:
    """Look in channel `ch` for `episode` of `season` of the series `asked`, reading the channel live from its newest post down."""
    words = parse_title(asked).words
    if not words:
        return Outcome(notes=["The message has no title to look for."])
    client, peer = ctx.client, peer_of(ch)
    hi = await _newest(ctx, ch)
    started = clock()
    banners: list = []
    pending: list = []  # the posts seen since the last banner: they sit above it, so they are its season
    seen = scanned = empty = 0
    capped = False
    while hi >= 1:
        lo = max(1, hi - WINDOW + 1)
        window = await _read(client, peer, list(range(lo, hi + 1)))
        live = sorted((m for m in window if not is_skippable(m)), key=lambda m: m.id, reverse=True)
        seen += len(live)
        if not seen:
            empty += 1
            if empty > EMPTY_TOP:
                raise Problem("I could not find the newest post of the channel.")
        else:
            scanned += hi - lo + 1
        done = False
        for m in live:
            title = banner_title(m.message)
            if title is None:
                pending.append(read_post(m))
                continue
            section, pending = pending, []
            info = parse_title(title)
            if banner_season(info) != season:
                continue
            tier = title_tier(words, info.words)
            if tier is None:
                continue
            banners.append(Banner(m.id, info.shown, info.name, info.words, tier, section))
            if tier == 0:  # the newest banner with exactly this title and season: nothing can be better
                done = True
                break
        if done:
            break
        hi = lo - 1
        if hi >= 1 and seen and (scanned >= SCAN_IDS or clock() - started >= SCAN_SECONDS):
            capped = True
            break
    out = decide(banners, asked, season, episode)
    if capped and out.found is None:
        out.notes.append(f"I only looked at the newest {seen} posts of the channel.")
    return out
