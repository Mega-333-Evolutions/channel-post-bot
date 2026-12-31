"""Automatic publishing: the autorename bot copies a renamed episode into the Database Channel and says so in the
communication chat; this bot then makes the post for it in the channel that message names.

The message of the autorename bot (it writes the Channel and Episode lines from the format the episode was renamed with):

    File uploaded to the Database Channel
    Episode: 05
    Channel: -1001234567890
    File: Black Clover - S2 E05.mkv
    Post: 1234          <- the copy in the Database Channel (without it: the latest post of that channel)
    Ref: 3f9a1c         <- repeated in every answer

  1. The message arrives -> this bot answers "received".
  2. It looks at that post of the Database Channel and waits for the 🔁 Share URL button the file-store bot adds to it a
     few seconds later (never less than MIN_SHARE_URL_WAIT seconds). It looks through the bot; when the bot cannot see
     the post or its buttons, the userbot looks as well (see userbot.UserbotReader).
  3. The post is made from two templates the owner edits with /autopublish: the message text ("Episode {episode}" and
     so on) and the button name ("Download Episode {episode}"). The button opens the file link of the Share URL button.
     It goes to the channel the message names - nothing is guessed from the file name.
  4. "Post published successfully" - or "Publication failed: <why>" - goes back to the communication chat.

Deleting: the "Delete post" button of the autorename bot writes "Delete the published post" in the communication chat
(Channel / Message / File / Ref lines: the channel and the message id of the post, as this bot reported them). This bot then
deletes that post in the channel - only one it published by itself - and in My posts, and answers "Post deleted successfully"
(also when the post was already gone) or "Deletion failed: <why>".

Batches: after the autorename bot sorted a series into the Database Channel it asks the File Share Bot for one link per batch of
episodes, then writes "Publish the batches" (Channel / Ref / Part lines and a "Batch: 01-20 <link>" line per post). "Message
received" at once; the posts are made ("Episodes 01 to 20", with its download button) and "Batch posts published" (Posted: /
First: lines) or "Publication failed: <why>" goes back. What was posted for a Ref is noted, so a request sent again after a
failure posts only what is missing.

The link of a post of the Database Channel: its 🔁 Share URL button when it has one (the file-store bot used to add it), else
the File Share Bot is asked for it ("Get the file link"); only when that bot does not answer is the button waited for.

Two more questions, asked before an episode is uploaded again (episodes.py explains how the season is found):

    Check if the episode is already uploaded    Channel / Title / Season / Episode / File / Ref lines
        -> "Message received" at once, then "Episode check finished" (Found: yes - and where the post is - or Found: no)
           or "Check failed: <why>". It only reads, so it does not wait for the lock a publication holds.
           An episode that is only in a post of a range of episodes is Found: yes with a "Range: 361 to 380" line (and the
           range's button, when there is a clear one): such a post is never changed by "Replace the link".
    Replace the link of the published post      Channel / Message / Episode / Post / File / Ref lines (the post of the series
        channel to change, and the new file's post in the Database Channel) -> the link of that post's episode button becomes
        the Share URL link of the new file; "Post updated successfully" or "Replacement failed: <why>". Nothing is published.
        The notice of the channel under an earlier replaced episode is deleted (see replaced.py).
    Announce the replaced episode               Channel / Title / Season / Episode / Notify / File / Ref lines: after a replacement
        the owner decides whether the subscribers are told.  Notify: yes -> the post that has the episode is looked for in the channel
        (as the check does) and the notice "Episode 05 has been replaced ..." is posted as a reply to it; "Notice sent successfully".
        Notify: no -> only the channel's earlier notice is deleted (another episode was replaced); "Notice cleared".  A failure is
        "Notice failed: <why>".  A channel has at most one notice: it is deleted when something new is posted in it too.
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Optional, Tuple
from urllib.parse import unquote

from telethon import errors, types
from telethon.helpers import add_surrogate, del_surrogate

from .autopost import pad, title_of
from .buttons import norm_url
from .buttons_sync import ButtonsNotShown, ensure_markup
from .common import Ctx, send_post
from .config import MIN_SHARE_URL_WAIT
from .db import utcnow
from .episodes import Problem, find_episode, parse_title, pick_button, read_post, relinked
from .linkswap import apply_span_replacements
from .replace_engine import TelegramStuck, fetch_messages, get_top_id, is_skippable
from .replaced import clear_notice, send_notice
from .repost_engine import delete_batch, gone_ids
from .tgutil import button_url, de_entities, explain_rpc, flood_retry, peer_of, post_link, ser_entities, ser_markup
from .userbot import UserbotError, delete_problem_text

log = logging.getLogger(__name__)

POLL_SECONDS = 3.0  # between two looks at the post while the Share URL button is awaited
BOT_ONLY_SECONDS = 10.0  # for this long only the bot looks (the button is not there yet anyway); then the userbot looks too
KEEP_NOTICES = 200  # notices remembered, so one that is delivered twice is answered once
FILE_STORE_WAIT = 30.0  # seconds the File Share Bot has to answer "Get the file link"
BATCH_GAP = 1.5  # seconds between two posts of a batch request (a channel takes about 20 messages a minute)
BATCH_RECORDS = "batch:index"  # the settings key that lists the records of posted batches, oldest first
KEEP_BATCH_RECORDS = 300  # ... and how many of them are kept

SETTING_KEY = "autopublish"  # where the templates live (db.get_setting)
DEFAULT_TEXT = "Episode {episode}\n\nClick the button below to download 👇"
DEFAULT_BUTTON = "Download Episode {episode}"
TEXT_MAX = 3000  # of the message text template (a post may have 4096 characters)
BUTTON_MAX = 60  # of the button name template
BUTTON_SHOWN = 64  # a button name is cut at this length when the post is made

_NOTICE_RX = re.compile(r"(?i)file\s+uploaded\s+to\s+the\s+database\s+channel")
_DELETE_RX = re.compile(r"(?i)\A\s*delete\s+the\s+published\s+post\b")  # the first words of the message, not anywhere in it
_LINK_RX = re.compile(r"(?i)\A\s*get\s+the\s+share\s+url\b")
_CHECK_RX = re.compile(r"(?i)\A\s*check\s+if\s+the\s+episode\s+is\s+already\s+uploaded\b")
_REPLACE_RX = re.compile(r"(?i)\A\s*replace\s+the\s+link\s+of\s+the\s+published\s+post\b")
_ANNOUNCE_RX = re.compile(r"(?i)\A\s*announce\s+the\s+replaced\s+episode\b")
_BATCH_RX = re.compile(r"(?i)\A\s*publish\s+the\s+batches\b")
_BATCH_LINE_RX = re.compile(
    r"(?im)^[ \t]*batch[ \t]*:[ \t]*(?:s(\d{1,3})[ \t]+)?(\d{1,6})(?:[ \t]*-[ \t]*(\d{1,6}))?[ \t]+((?:https?|tg)://\S+)[ \t]*$"
)
_FILE_LINK_RX = re.compile(r"(?i)file\s+link\s+(ready|failed)\s*[:\-–]?[ \t]*(.*)")
_SHARE_RX = re.compile(r"(?i)\bshare\s*url\b")
_SHARE_LINK_RX = re.compile(r"(?i)^https?://(?:t\.me|telegram\.me|telegram\.dog)/share(?:/url)?\?(.*)$")
# {episode}, {episode number}, {episode_number}, {channel} (also {channel name}); spaces inside the braces do not matter
_VAR_RX = re.compile(r"\{\s*(?P<name>episode(?:[\s_]*(?:number|num))?|channel(?:[\s_]*(?:name|title))?)\s*\}", re.I)
_ANY_BRACES_RX = re.compile(r"\{[^{}\n]{0,40}\}")


class Failure(Exception):
    """Why a post could not be published: the text goes to the communication chat as it is."""


# ---------------------------------------------------------------------------------------------------- the notice
@dataclass
class Notice:
    file: str = ""  # the name the autorename bot gave the file
    episode: str = ""  # its episode number, as the autorename bot wrote it ("05": the zeros stay)
    channel: Optional[int] = None  # the channel to post in, as written (-100…); None when the message names none
    channel_raw: str = ""  # what stood after "Channel:" (shown when it is not an id)
    post_id: Optional[int] = None  # the copy in the Database Channel (None: the latest post is meant)
    ref: str = ""  # a token the answers repeat, so the autorename bot can tell which notice they belong to


def chat_number(raw: Optional[str]) -> Optional[int]:
    """A chat id from what a person or a bot wrote: -1001234567890, 1234567890 or a t.me/c/1234567890/5 link."""
    raw = (raw or "").strip()
    m = re.search(r"(?i)t\.me/c/(\d+)", raw)
    if m:
        return -1_000_000_000_000 - int(m.group(1))
    m = re.match(r"(-?\d{1,16})(?!\d)", raw)
    return int(m.group(1)) if m else None


def _field(text: Optional[str], label: str) -> str:
    """The value of a ``Label: value`` line of a message; empty when there is no such line."""
    m = re.search(rf"(?im)^\s*{label}\s*:\s*(.+?)\s*$", text or "")
    return m.group(1).strip() if m else ""


def parse_notice(text: Optional[str]) -> Optional[Notice]:
    """The message the autorename bot writes ("File uploaded to the Database Channel", then Episode / Channel / File /
    Post / Ref lines); None for anything else."""
    if not _NOTICE_RX.search(text or ""):
        return None

    def field_of(label: str) -> str:
        return _field(text, label)

    post = field_of("post")
    channel_raw = field_of("channel")
    return Notice(
        file=field_of("file"),
        episode=" ".join(field_of("episode").split())[:30],
        channel=chat_number(channel_raw),
        channel_raw=channel_raw[:60],
        post_id=int(post) if post.isdigit() else None,
        ref=field_of("ref")[:40],
    )


@dataclass
class DeleteNotice:
    """The autorename bot asking for a published post to be deleted."""

    channel: Optional[int] = None  # the channel the post is in, as written (-100…); None when the message names none
    channel_raw: str = ""  # what stood after "Channel:" (shown when it is not an id)
    message_id: Optional[int] = None  # the post, as a message of that channel (the "Message:" line of "Post published successfully")
    file: str = ""
    ref: str = ""  # repeated in every answer, as in the notice of an upload


def parse_delete_notice(text: Optional[str]) -> Optional[DeleteNotice]:
    """The message the autorename bot writes to have a post deleted ("Delete the published post", then Channel / Message /
    File / Ref lines); None for anything else."""
    if not _DELETE_RX.search(text or ""):
        return None
    channel_raw, message = _field(text, "channel"), _field(text, "message")
    return DeleteNotice(
        channel=chat_number(channel_raw),
        channel_raw=channel_raw[:60],
        message_id=int(message) if re.fullmatch(r"\d{1,12}", message) else None,
        file=_field(text, "file"),
        ref=_field(text, "ref")[:40],
    )


@dataclass
class LinkNotice:
    """The autorename bot asking only for the Share URL of a file in the Database Channel (nothing is published)."""

    post_id: Optional[int] = None  # the file in the Database Channel
    ref: str = ""


def parse_link_notice(text: Optional[str]) -> Optional[LinkNotice]:
    """"Get the share URL", then Post / Ref lines; None for anything else."""
    if not _LINK_RX.search(text or ""):
        return None
    post = _field(text, "post")
    return LinkNotice(post_id=int(post) if re.fullmatch(r"\d{1,12}", post) else None, ref=_field(text, "ref")[:40])


def link_received_text(notice: Optional[LinkNotice] = None) -> str:
    return "📥 Message received - looking for the Share URL…" + _tail(notice)


def link_ready_text(url: str, notes: list, notice: Optional[LinkNotice] = None) -> str:
    return "\n".join(["🔗 Share URL ready", f"URL: {url}", *[f"ℹ️ {n}" for n in notes]]) + _tail(notice)


def link_failed_text(reason: str, notice: Optional[LinkNotice] = None) -> str:
    return f"❌ Share URL failed: {' '.join((reason or 'unknown reason').split())[:600]}" + _tail(notice)


def _tail(notice: Any) -> str:
    return f"\nRef: {notice.ref}" if notice is not None and notice.ref else ""


def received_text(notice: Optional[Notice] = None) -> str:
    return "📥 Message received - checking the Database Channel…" + _tail(notice)


def failed_text(reason: str, notice: Optional[Notice] = None, file: str = "") -> str:
    reason = " ".join((reason or "unknown reason").split())
    name = file or (notice.file if notice is not None else "")
    return f"❌ Publication failed: {reason[:600]}" + (f"\nFile: {name}" if name else "") + _tail(notice)


@dataclass
class Published:
    channel: Any
    link: str  # the new post
    label: str  # the button that got the file link
    url: str  # ... and that link
    file: str
    episode: str = ""
    notes: list = field(default_factory=list)
    message_id: int = 0  # the new post as a message of its channel (what a deletion names)


def published_text(p: Published, notice: Optional[Notice] = None) -> str:
    lines = [
        "✅ Post published successfully",
        f"Channel: {p.channel.title}",
        f"Post: {p.link}",
    ]
    if p.message_id:
        lines.append(f"Message: {p.message_id}")
    lines.append(f"Button: {p.label} → {p.url}")
    if p.episode:
        lines.append(f"Episode: {p.episode}")
    lines += [f"ℹ️ {n}" for n in p.notes]
    if p.file:
        lines.append(f"File: {p.file}")
    return "\n".join(lines) + _tail(notice)


@dataclass
class Deleted:
    channel: Any
    message_id: int
    file: str = ""
    notes: list = field(default_factory=list)


def delete_received_text(notice: Optional[DeleteNotice] = None) -> str:
    return "📥 Message received - deleting the post…" + _tail(notice)


def deleted_text(d: Deleted, notice: Optional[DeleteNotice] = None) -> str:
    lines = ["🗑 Post deleted successfully", f"Channel: {d.channel.title}", f"Message: {d.message_id}"]
    lines += [f"ℹ️ {n}" for n in d.notes]
    if d.file:
        lines.append(f"File: {d.file}")
    return "\n".join(lines) + _tail(notice)


def delete_failed_text(reason: str, notice: Optional[DeleteNotice] = None) -> str:
    reason = " ".join((reason or "unknown reason").split())
    return f"❌ Deletion failed: {reason[:600]}" + (f"\nFile: {notice.file}" if notice is not None and notice.file else "") + _tail(notice)


# ------------------------------------------------------------------------------------- is the episode already posted?
@dataclass
class CheckNotice:
    """The autorename bot asking whether an episode of a season is already posted in the channel of the series."""

    channel: Optional[int] = None  # the channel of the series, as written (-100…); None when the message names none
    channel_raw: str = ""  # what stood after "Channel:" (shown when it is not an id)
    title: str = ""  # the series as the format of the autorename bot writes it ("Black Clover"); it may carry its season
    season: Optional[int] = None  # the "Season:" line; None when there is none (then the title's own season counts, else 1)
    season_raw: str = ""  # what stood after "Season:" (shown when it is no number)
    episode: Optional[int] = None  # "08" -> 8; None when the line is missing or no number
    episode_raw: str = ""  # as written ("08")
    file: str = ""
    ref: str = ""


def parse_check_notice(text: Optional[str]) -> Optional[CheckNotice]:
    """"Check if the episode is already uploaded", then Channel / Title / Season / Episode / File / Ref lines; None for anything else."""
    if not _CHECK_RX.search(text or ""):
        return None
    channel_raw, season_raw = _field(text, "channel"), _field(text, "season")
    episode_raw = " ".join(_field(text, "episode").split())[:30]
    return CheckNotice(
        channel=chat_number(channel_raw),
        channel_raw=channel_raw[:60],
        title=" ".join(_field(text, "title").split())[:200],
        season=int(season_raw) if re.fullmatch(r"\d{1,3}", season_raw) else None,
        season_raw=season_raw[:30],
        episode=int(episode_raw) if re.fullmatch(r"\d{1,4}", episode_raw) else None,
        episode_raw=episode_raw,
        file=_field(text, "file"),
        ref=_field(text, "ref")[:40],
    )


@dataclass
class ReplaceNotice:
    """The autorename bot asking for the link of a published episode post to become the link of a new file."""

    channel: Optional[int] = None
    channel_raw: str = ""
    message_id: Optional[int] = None  # the post to change (the "Message:" line of the check's answer)
    episode: Optional[int] = None
    episode_raw: str = ""
    post_id: Optional[int] = None  # the new file in the Database Channel: its 🔁 Share URL button holds the new link
    file: str = ""
    ref: str = ""


def parse_replace_notice(text: Optional[str]) -> Optional[ReplaceNotice]:
    """"Replace the link of the published post", then Channel / Message / Episode / Post / File / Ref lines; None for anything else."""
    if not _REPLACE_RX.search(text or ""):
        return None
    channel_raw, message, post = _field(text, "channel"), _field(text, "message"), _field(text, "post")
    episode_raw = " ".join(_field(text, "episode").split())[:30]
    return ReplaceNotice(
        channel=chat_number(channel_raw),
        channel_raw=channel_raw[:60],
        message_id=int(message) if re.fullmatch(r"\d{1,12}", message) else None,
        episode=int(episode_raw) if re.fullmatch(r"\d{1,4}", episode_raw) else None,
        episode_raw=episode_raw,
        post_id=int(post) if re.fullmatch(r"\d{1,12}", post) else None,
        file=_field(text, "file"),
        ref=_field(text, "ref")[:40],
    )


def check_received_text(notice: Optional[CheckNotice] = None) -> str:
    return "📥 Message received - looking for the episode in the channel…" + _tail(notice)


@dataclass
class Checked:
    channel: Any
    season: int
    episode: str  # as asked ("08")
    found: Any = None  # episodes.Found; None when the episode is not (usably) there
    notes: list = field(default_factory=list)
    file: str = ""


def checked_text(c: Checked, notice: Optional[CheckNotice] = None) -> str:
    lines = ["🔎 Episode check finished", f"Found: {'yes' if c.found is not None else 'no'}", f"Channel: {c.channel.title}", f"Season: {c.season}"]
    if c.found is not None:
        post, button = c.found.post, c.found.button
        lines += [
            f"Banner: {c.found.banner.shown}",
            f"Episode: {c.episode}",
            f"Message: {post.id}",
            f"Post: {post_link(c.channel, post.id)}",
        ]
        if c.found.span is not None:  # the post holds a range of episodes: its link is the link of the range, so it is not replaced
            lines.append(f"Range: {c.found.span[0]} to {c.found.span[1]}")
        if button is not None:
            lines.append(f"Button: {' '.join(button[2].split())} → {button[3]}")
    else:
        lines.append(f"Episode: {c.episode}")
    note = " ".join(" ".join(c.notes).split())
    if note:
        lines.append(f"Note: {note}")
    if c.file:
        lines.append(f"File: {c.file}")
    return "\n".join(lines) + _tail(notice)


def check_failed_text(reason: str, notice: Optional[CheckNotice] = None) -> str:
    reason = " ".join((reason or "unknown reason").split())
    return f"❌ Check failed: {reason[:600]}" + (f"\nFile: {notice.file}" if notice is not None and notice.file else "") + _tail(notice)


def replace_received_text(notice: Optional[ReplaceNotice] = None) -> str:
    return "📥 Message received - replacing the link…" + _tail(notice)


@dataclass
class Replaced:
    channel: Any
    message_id: int  # the post that got the new link
    link: str  # ... as a link
    label: str  # the button that got it
    url: str  # ... and the new link
    episode: str = ""
    file: str = ""
    notes: list = field(default_factory=list)


def replaced_text(r: Replaced, notice: Optional[ReplaceNotice] = None) -> str:
    lines = [
        "🔄 Post updated successfully",
        f"Channel: {r.channel.title}",
        f"Post: {r.link}",
        f"Message: {r.message_id}",
        f"Button: {' '.join(r.label.split())} → {r.url}",
    ]
    lines.append(f"Episode: {r.episode}")
    lines += [f"ℹ️ {n}" for n in r.notes]
    if r.file:
        lines.append(f"File: {r.file}")
    return "\n".join(lines) + _tail(notice)


def replace_failed_text(reason: str, notice: Optional[ReplaceNotice] = None) -> str:
    reason = " ".join((reason or "unknown reason").split())
    return f"❌ Replacement failed: {reason[:600]}" + (f"\nFile: {notice.file}" if notice is not None and notice.file else "") + _tail(notice)


# ------------------------------------------------------------------------------------ telling the subscribers it was replaced
@dataclass
class AnnounceNotice:
    """The autorename bot after a replacement: the owner wants the subscribers told (``Notify: yes``: a notice under the post that has the
    episode) or not (``Notify: no``: only the channel's earlier notice goes)."""

    channel: Optional[int] = None
    channel_raw: str = ""
    title: str = ""
    season: Optional[int] = None
    season_raw: str = ""
    episode: Optional[int] = None
    episode_raw: str = ""
    notify: Optional[bool] = None  # the "Notify:" line; None when it is missing or neither yes nor no
    notify_raw: str = ""
    file: str = ""
    ref: str = ""


_YES, _NO = {"yes", "y", "true", "1", "on"}, {"no", "n", "false", "0", "off"}


def parse_announce_notice(text: Optional[str]) -> Optional[AnnounceNotice]:
    """"Announce the replaced episode", then Channel / Title / Season / Episode / Notify / File / Ref lines; None for anything else."""
    if not _ANNOUNCE_RX.search(text or ""):
        return None
    channel_raw, season_raw = _field(text, "channel"), _field(text, "season")
    episode_raw = " ".join(_field(text, "episode").split())[:30]
    notify_raw = " ".join(_field(text, "notify").split())[:30]
    return AnnounceNotice(
        channel=chat_number(channel_raw),
        channel_raw=channel_raw[:60],
        title=" ".join(_field(text, "title").split())[:200],
        season=int(season_raw) if re.fullmatch(r"\d{1,3}", season_raw) else None,
        season_raw=season_raw[:30],
        episode=int(episode_raw) if re.fullmatch(r"\d{1,4}", episode_raw) else None,
        episode_raw=episode_raw,
        notify=True if notify_raw.lower() in _YES else False if notify_raw.lower() in _NO else None,
        notify_raw=notify_raw,
        file=_field(text, "file"),
        ref=_field(text, "ref")[:40],
    )


def announce_received_text(notice: Optional[AnnounceNotice] = None) -> str:
    if notice is not None and notice.notify is False:
        return "📥 Message received - clearing the channel's earlier notice…" + _tail(notice)
    return "📥 Message received - posting the notice…" + _tail(notice)


@dataclass
class Announced:
    channel: Any
    episode: str  # as asked ("08")
    sent: bool  # a new notice was posted (False: only the earlier one was deleted)
    message_id: int = 0  # the new notice
    post_id: int = 0  # the post it replies to
    notes: list = field(default_factory=list)
    file: str = ""


def announced_text(a: Announced, notice: Optional[AnnounceNotice] = None) -> str:
    if a.sent:
        lines = [
            "📣 Notice sent successfully",
            f"Channel: {a.channel.title}",
            f"Post: {post_link(a.channel, a.post_id)}",
            f"Message: {a.post_id}",
            f"Notice: {post_link(a.channel, a.message_id)}",
            f"Episode: {a.episode}",
        ]
    else:
        lines = ["🧹 Notice cleared", f"Channel: {a.channel.title}"]
    lines += [f"ℹ️ {n}" for n in a.notes]
    if a.file:
        lines.append(f"File: {a.file}")
    return "\n".join(lines) + _tail(notice)


def announce_failed_text(reason: str, notice: Optional[AnnounceNotice] = None) -> str:
    reason = " ".join((reason or "unknown reason").split())
    return f"❌ Notice failed: {reason[:600]}" + (f"\nFile: {notice.file}" if notice is not None and notice.file else "") + _tail(notice)


# ------------------------------------------------------------------------------------------------ batches of episodes
@dataclass
class EpisodeBatch:
    first: int
    last: int
    link: str
    season: Optional[int] = None  # given when the request covers several seasons


@dataclass
class BatchNotice:
    channel: Optional[int] = None
    channel_raw: str = ""
    ref: str = ""
    batches: list = field(default_factory=list)  # [EpisodeBatch]
    unreadable: int = 0  # "Batch:" lines that could not be read


def parse_batch_notice(text: Optional[str]) -> Optional[BatchNotice]:
    """"Publish the batches" (Channel / Ref / Part lines, then "Batch: 01-20 <link>" lines); None for anything else."""
    if not _BATCH_RX.search(text or ""):
        return None
    batches = [
        EpisodeBatch(int(first), int(last or first), link, int(season) if season else None)
        for season, first, last, link in _BATCH_LINE_RX.findall(text)
    ]
    raw = _field(text, "channel")
    lines = len(re.findall(r"(?im)^[ \t]*batch[ \t]*:", text))
    return BatchNotice(chat_number(raw), raw, _field(text, "ref")[:30], batches, lines - len(batches))


def batch_received_text(notice: BatchNotice) -> str:
    n = len(notice.batches)
    return f"📥 Message received - publishing {n} post{'s' if n != 1 else ''}…" + _tail(notice)


def batch_published_text(posted: int, total: int, first: str, notes: list, notice: BatchNotice) -> str:
    lines = ["✅ Batch posts published", f"Posted: {posted} of {total}"]
    if first:
        lines.append(f"First: {first}")
    return "\n".join(lines + [f"ℹ️ {n}" for n in notes]) + _tail(notice)


def batch_failed_text(reason: str, posted: int, total: int, notice: BatchNotice) -> str:
    reason = " ".join((reason or "unknown reason").split())
    return f"❌ Publication failed: {reason[:600]}\nPosted: {posted} of {total}" + _tail(notice)


class BatchFailure(Exception):
    """A batch request that stopped halfway: why, and how many of its posts are there."""

    def __init__(self, reason: str, posted: int):
        super().__init__(reason)
        self.posted = posted


# ------------------------------------------------------------------------------------------------ chat ids, names
def channel_id_of(value: int) -> int:
    """The id the database keeps for a channel, from the id as Telegram apps write it (-100…); a bare id stays as it is."""
    return -value - 1_000_000_000_000 if value <= -1_000_000_000_000 else abs(value)


def marked_chat_id(value: int) -> int:
    """A chat id the way Telethon reports it in events: a bare channel id gets its -100 in front, the rest stays."""
    return -1_000_000_000_000 - value if value > 0 else value


def norm(text: Optional[str]) -> str:
    """Lower case, no punctuation, single spaces: "Black-Clover_S2!" -> "black clover s2"."""
    return " ".join(re.sub(r"[\W_]+", " ", unicodedata.normalize("NFKC", text or "").casefold()).split())


def strip_ext(name: str) -> str:
    return re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name or "")


# --------------------------------------------------------------------------------------- the two templates
def _variable(name: str) -> str:
    return "episode" if name.lower().startswith("episode") else "channel"


def uses(template: Optional[str], variable: str) -> bool:
    """Does the template have {episode} (or {channel}) in it, by any of its spellings?"""
    return any(_variable(m.group("name")) == variable for m in _VAR_RX.finditer(template or ""))


def unknown_variables(template: Optional[str]) -> list:
    """The {words} of a template that are none of the variables ({ep}, {number} ...): they would end up in the post as typed."""
    return [m.group(0) for m in _ANY_BRACES_RX.finditer(template or "") if not _VAR_RX.fullmatch(m.group(0))]


def fill(template: Optional[str], values: dict) -> str:
    """The template with its variables replaced (values: {"episode": "05", "channel": "Black Clover"})."""
    return _VAR_RX.sub(lambda m: str(values.get(_variable(m.group("name")), "")), template or "")


def fill_text(text: Optional[str], entities: Optional[list], values: dict) -> tuple:
    """(text, entities) of the message template with its variables replaced; bold, links and the other formatting stay
    on the words they covered (offsets are UTF-16 units, as Telegram counts them)."""
    sur = add_surrogate(text or "")
    repls = [
        (m.start(), m.end(), add_surrogate(str(values.get(_variable(m.group("name")), ""))))
        for m in _VAR_RX.finditer(sur)
    ]
    if not repls:
        return text or "", list(entities or [])
    new_sur, new_ents = apply_span_replacements(sur, de_entities(entities), repls)
    return del_surrogate(new_sur), ser_entities(new_ents)


@dataclass
class Templates:
    text: str = DEFAULT_TEXT
    entities: list = field(default_factory=list)  # of the text: bold, links ... as ser_entities makes them
    button: str = DEFAULT_BUTTON
    custom_text: bool = False  # False: the default one is in use
    custom_button: bool = False


async def load_templates(db) -> Templates:
    raw = await db.get_setting(SETTING_KEY) or {}
    t = Templates()
    if isinstance(raw.get("text"), str) and raw["text"].strip():
        t.text, t.entities, t.custom_text = raw["text"], list(raw.get("entities") or []), True
    if isinstance(raw.get("button"), str) and raw["button"].strip():
        t.button, t.custom_button = raw["button"], True
    return t


async def save_templates(db, *, text: Optional[str] = None, entities: Optional[list] = None, button: Optional[str] = None) -> None:
    """Keep a new message text (with its formatting) and / or button name; what is not given stays as it was."""
    raw = dict(await db.get_setting(SETTING_KEY) or {})
    if text is not None:
        raw["text"], raw["entities"] = text, list(entities or [])
    if button is not None:
        raw["button"] = button
    await db.set_setting(SETTING_KEY, raw)


async def reset_templates(db, *, text: bool = False, button: bool = False) -> None:
    """Go back to the default message text and / or button name."""
    raw = dict(await db.get_setting(SETTING_KEY) or {})
    if text:
        raw.pop("text", None)
        raw.pop("entities", None)
    if button:
        raw.pop("button", None)
    if raw:
        await db.set_setting(SETTING_KEY, raw)
    else:
        await db.delete_setting(SETTING_KEY)


def render_post(t: Templates, values: dict) -> tuple:
    """(text, entities, button name) of a post made from the templates."""
    text, entities = fill_text(t.text, t.entities, values)
    label = " ".join(fill(t.button, values).split())[:BUTTON_SHOWN]
    return text, entities, label


# --------------------------------------------------------------------------------------- the post and its button
def is_file(msg: Any) -> bool:
    return getattr(msg, "document", None) is not None


def share_button(markup: Any) -> Optional[tuple]:
    """(text, link) of the first link button called "Share URL" (the 🔁 in front does not matter), else None."""
    if not isinstance(markup, types.ReplyInlineMarkup):
        return None
    for row in markup.rows:
        for b in row.buttons:
            url = button_url(b)
            if url and _SHARE_RX.search(getattr(b, "text", "") or ""):
                return b.text, url
    return None


def file_link(url: str) -> str:
    """The link the file store means. A "Share URL" button usually opens Telegram's share sheet for the file link
    (t.me/share/url?url=<file link>): the file link is what a post's button needs, so that wrapper is taken off.
    A share-sheet link that holds no link of its own gives "" (there is nothing to download from it)."""
    url = (url or "").strip()
    m = _SHARE_LINK_RX.match(url)
    if not m:
        return url
    inner = re.search(r"(?:^|&)url=(.*?)(?=&text=|$)", m.group(1))
    link = inner.group(1) if inner else ""
    if "%" in link:
        link = unquote(link)
    return link if re.match(r"(?i)^(https?://|tg://)\S+$", link) else ""


def name_of(msg: Any) -> str:
    f = getattr(msg, "file", None)
    return (getattr(f, "name", None) or "") if f is not None else ""


# ---------------------------------------------------------------------------------------------------- the engine
@dataclass
class Seen:
    """One look at the post: the message as one account saw it, the Share URL button on it (if any), and who looked."""

    msg: Any
    found: Optional[tuple]
    via: str  # "bot" | "userbot"


@dataclass
class Look:
    """What survives from one look to the next while the button is awaited."""

    reader: Any = None  # the userbot's reader, once it was needed (kept open until the wait is over)
    reader_failed: bool = False
    notes: dict = field(default_factory=dict)  # why something could not be read -> shown if everything fails


class AutoPublisher:
    def __init__(self, ctx: Ctx, *, sleep=asyncio.sleep, clock=time.monotonic):
        self.ctx = ctx
        self._sleep, self._clock = sleep, clock
        self.lock = asyncio.Lock()  # one post at a time
        self._handled: "OrderedDict[int, None]" = OrderedDict()
        self._asked: dict = {}  # Ref -> the future the answer of the File Share Bot goes to
        self.file_store_wait = FILE_STORE_WAIT

    @property
    def enabled(self) -> bool:
        return self.ctx.cfg.auto_publish

    # --------------------------------------------------------------------------------------------- entry point
    async def handle(self, event: Any) -> None:
        """A message of the autorename bot in the communication chat."""
        text = getattr(event, "raw_text", None)
        check = parse_check_notice(text)
        batch = parse_batch_notice(text)
        replacement = parse_replace_notice(text)
        announcement = parse_announce_notice(text)
        notice = parse_notice(text)
        removal = None if notice is not None else parse_delete_notice(text)
        lookup = None if notice is not None or removal is not None else parse_link_notice(text)
        if (
            check is None and batch is None and replacement is None and announcement is None and notice is None and removal is None
            and lookup is None
        ) or event.id in self._handled:
            return  # something else it says, or the same notice again
        self._handled[event.id] = None
        while len(self._handled) > KEEP_NOTICES:
            self._handled.popitem(last=False)
        if check is not None:
            await self._check(event, check)
            return
        if batch is not None:
            await self._batches(event, batch)
            return
        if replacement is not None:
            await self._replace(event, replacement)
            return
        if announcement is not None:
            await self._announce(event, announcement)
            return
        if removal is not None:
            await self._remove(event, removal)
            return
        if lookup is not None:
            await self._lookup(event, lookup)
            return
        await self._answer(event, received_text(notice))
        async with self.lock:
            try:
                done = await self.publish(notice)
                text = published_text(done, notice)
            except Failure as f:
                log.info("automatic publishing: %s", f)
                text = failed_text(str(f), notice)
            except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
                log.exception("automatic publishing failed")
                text = failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", notice)
        await self._answer(event, text)

    async def _batches(self, event: Any, notice: BatchNotice) -> None:
        """A request to post a series in batches: "received", then "published" or why not."""
        await self._answer(event, batch_received_text(notice))
        total = len(notice.batches)
        async with self.lock:
            try:
                text = batch_published_text(*await self.publish_batches(notice), notice)
            except BatchFailure as f:
                log.info("publishing batches: %s", f)
                text = batch_failed_text(str(f), f.posted, total, notice)
            except Failure as f:
                log.info("publishing batches: %s", f)
                text = batch_failed_text(str(f), 0, total, notice)
            except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
                log.exception("publishing batches failed")
                text = batch_failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", 0, total, notice)
        await self._answer(event, text)

    async def publish_batches(self, notice: BatchNotice) -> tuple:
        """One post per batch in the channel of the message, in order. Returns (posts there now, asked for, link of the first,
        notes). What was posted for this Ref is kept, so asking again posts only what is missing."""
        if not notice.batches:
            raise Failure("The message holds no “Batch:” line I can read.")
        if notice.unreadable:
            raise Failure(f"I cannot read {notice.unreadable} of the “Batch:” lines.")
        ch = await self._target_channel(notice)
        templates = await load_templates(self.ctx.db)
        key = f"batch:{ch.id}:{notice.ref}"
        posted = dict((await self.ctx.db.get_setting(key) or {}).get("posted") or {}) if notice.ref else {}
        new = 0
        total = len(notice.batches)
        for batch in notice.batches:
            if batch.link in posted:
                continue
            if new:
                await self._sleep(BATCH_GAP)
            try:
                mid = await self._post_batch(ch, templates, batch)
            except errors.RPCError as e:
                raise BatchFailure(f"Telegram would not let the bot post in “{ch.title}”: {explain_rpc(e)}", self._count(notice, posted))
            except Failure as f:
                raise BatchFailure(str(f), self._count(notice, posted))
            new += 1
            posted[batch.link] = mid
            if notice.ref:
                if new == 1:
                    await self._keep_record(key)
                await self.ctx.db.set_setting(key, {"posted": posted})
        notes = await self._old_notice_notes(ch) if new else []
        if new < total:
            notes = [f"{total - new} of the posts were there already.", *notes]
        first = post_link(ch, posted[notice.batches[0].link])
        return self._count(notice, posted), total, first, notes

    @staticmethod
    def _count(notice: BatchNotice, posted: dict) -> int:
        return sum(1 for b in notice.batches if b.link in posted)

    async def _keep_record(self, key: str) -> None:
        """Remember the settings key of a record of posted batches; the oldest records are dropped."""
        keys = list((await self.ctx.db.get_setting(BATCH_RECORDS) or {}).get("keys") or [])
        if key in keys:
            return
        keys.append(key)
        while len(keys) > KEEP_BATCH_RECORDS:
            await self.ctx.db.delete_setting(keys.pop(0))
        await self.ctx.db.set_setting(BATCH_RECORDS, {"keys": keys})

    async def _post_batch(self, ch: Any, templates: Templates, batch: EpisodeBatch) -> int:
        """The post of one batch: a single episode from the /autopublish templates, several as "Episodes 01 to 20". Returns its
        message id."""
        db = self.ctx.db
        link = norm_url(batch.link)
        if not link:
            raise Failure(f"The link of episode {pad(batch.first)} is not one I can use: {batch.link[:150]}")
        if batch.first == batch.last and batch.season is None:
            text, entities, label = render_post(templates, {"episode": pad(batch.first), "channel": ch.title or ""})
            if not text.strip() or not label:
                raise Failure("The message text or the button name of the post comes out empty - check /autopublish.")
        else:
            title = title_of(batch.first, batch.last)
            if batch.season is not None:
                title = f"Season {batch.season} {title}"
            text, entities, label = f"{title}\n\nClick the button below to download 👇", [], f"Download {title}"[:BUTTON_SHOWN]
        post = await db.create_post(
            channel_id=ch.id, created_by=0, status="draft", source="bot", text=text, entities=entities,
            buttons=[[{"t": label, "u": link}]], media_kind=None, media_file_id=None, link_preview=False,
        )
        try:
            sent = await flood_retry(lambda: send_post(self.ctx.client, peer_of(ch), post))
        except BaseException:
            await db.delete_post(post.id)
            raise
        await db.release_slot(ch.id, sent.id, keep_pid=post.id)
        await db.update_post(post.id, status="sent", message_id=sent.id, sent_at=utcnow())
        return sent.id

    async def _check(self, event: Any, notice: CheckNotice) -> None:
        """"Is this episode already posted?": "received" at once, then what the channel shows. It only reads, so it does not
        wait for the lock a publication holds."""
        await self._answer(event, check_received_text(notice))
        try:
            text = checked_text(await self.check_episode(notice), notice)
        except Failure as f:
            log.info("episode check: %s", f)
            text = check_failed_text(str(f), notice)
        except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
            log.exception("episode check failed")
            text = check_failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", notice)
        await self._answer(event, text)

    async def _replace(self, event: Any, notice: ReplaceNotice) -> None:
        """A request to give a published post the link of a new file: "received", then "updated" or why not."""
        await self._answer(event, replace_received_text(notice))
        async with self.lock:
            try:
                text = replaced_text(await self.replace_link(notice), notice)
            except Failure as f:
                log.info("replacing a link: %s", f)
                text = replace_failed_text(str(f), notice)
            except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
                log.exception("replacing a link failed")
                text = replace_failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", notice)
        await self._answer(event, text)

    async def _announce(self, event: Any, notice: AnnounceNotice) -> None:
        """A request to tell the subscribers an episode was replaced: "received", then "sent" / "cleared" or why not."""
        await self._answer(event, announce_received_text(notice))
        async with self.lock:
            try:
                text = announced_text(await self.announce(notice), notice)
            except Failure as f:
                log.info("announcing a replaced episode: %s", f)
                text = announce_failed_text(str(f), notice)
            except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
                log.exception("announcing a replaced episode failed")
                text = announce_failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", notice)
        await self._answer(event, text)

    async def _remove(self, event: Any, notice: DeleteNotice) -> None:
        """A request to delete a published post: "received", then "deleted" or why not."""
        await self._answer(event, delete_received_text(notice))
        async with self.lock:
            try:
                text = deleted_text(await self.delete(notice), notice)
            except Failure as f:
                log.info("automatic deletion: %s", f)
                text = delete_failed_text(str(f), notice)
            except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
                log.exception("automatic deletion failed")
                text = delete_failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", notice)
        await self._answer(event, text)

    async def _lookup(self, event: Any, notice: LinkNotice) -> None:
        """A request for the Share URL of a file in the Database Channel: "received", then the link or why not."""
        await self._answer(event, link_received_text(notice))
        async with self.lock:
            try:
                text = link_ready_text(*await self.share_link(notice), notice)
            except Failure as f:
                text = link_failed_text(str(f), notice)
            except Exception as e:  # noqa: BLE001 - the autorename bot must always get an answer
                log.exception("looking for the share url failed")
                text = link_failed_text(f"something went wrong inside the bot ({type(e).__name__}: {str(e)[:150]})", notice)
        await self._answer(event, text)

    async def share_link(self, notice: LinkNotice) -> tuple:
        """(file link, notes) of the 🔁 Share URL button of that Database Channel post - waited for like when publishing, the
        userbot looking too when the bot cannot see it. Nothing is posted anywhere."""
        if not notice.post_id:
            raise Failure("The message does not say which post of the Database Channel: it has no “Post:” line.")
        seen = await self._wait_for_share(await self._database_channel(), Notice(post_id=notice.post_id))
        link = norm_url(file_link(seen.found[1]))
        if not link:
            raise Failure(f"The 🔁 Share URL button of that post has a link I cannot use: {seen.found[1][:150]}")
        return link, (["The Share URL button was read through the userbot."] if seen.via == "userbot" else [])

    async def _answer(self, event: Any, text: str) -> None:
        try:
            await flood_retry(lambda: event.reply(text, parse_mode=None, link_preview=False))
        except Exception as e:  # noqa: BLE001
            log.warning("could not answer in the communication chat: %s", e)

    async def check(self) -> None:
        """At start-up: say in the log what the bot cannot reach."""
        if not self.enabled:
            return
        for name, ref in (("COMMUNICATION_CHAT", self.ctx.cfg.comm_chat), ("DB_CHANNEL", self.ctx.cfg.db_channel)):
            try:
                await self.ctx.client.get_input_entity(ref)
            except Exception as e:  # noqa: BLE001
                log.warning("cannot reach %s %s: %s (add the bot there as an admin)", name, ref, e)

    # --------------------------------------------------------------------------------------------------- steps
    async def publish(self, notice: Notice) -> Published:
        ch = await self._target_channel(notice)  # first: no use waiting for a button when there is nowhere to post
        templates = await load_templates(self.ctx.db)
        if not notice.episode and (uses(templates.text, "episode") or uses(templates.button, "episode")):
            raise Failure(
                "The message has no “Episode:” line, and the text or the button name of the post uses {episode} (see /autopublish)."
            )
        dbch = await self._database_channel()
        seen = await self._wait_for_share(dbch, notice)
        name = name_of(seen.msg) or notice.file
        if notice.post_id is None and notice.file and name_of(seen.msg) and norm(strip_ext(name)) != norm(strip_ext(notice.file)):
            raise Failure(
                f"The latest post of the Database Channel is the file “{name}”, not “{notice.file}” that was reported - "
                "nothing was published."
            )
        link = norm_url(file_link(seen.found[1]))
        if not link:
            raise Failure(f"The 🔁 Share URL button of that post has a link I cannot use: {seen.found[1][:150]}")
        done = await self._post(ch, templates, notice, link, name)
        if seen.via == "userbot":
            done.notes.append("The Share URL button was read through the userbot.")
        return done

    async def check_episode(self, notice: CheckNotice) -> Checked:
        """Is that episode of that season posted in the channel of the series?  The season comes from the banner posts of the
        channel (see episodes.py); the channel is read live, nothing is changed."""
        ch = await self._target_channel(notice, action="check")
        if notice.episode is None:
            shown = f" (it says “{notice.episode_raw}”)" if notice.episode_raw else ""
            raise Failure(f"The message has no usable “Episode:” line{shown}: it has to be a number.")
        if notice.season_raw and notice.season is None:
            raise Failure(f"The “Season:” line of the message (“{notice.season_raw}”) is not a number.")
        own = parse_title(notice.title).season  # "Black Clover Season 2" says it itself
        season = notice.season if notice.season is not None else own if own is not None else 1
        try:
            out = await find_episode(self.ctx, ch, asked=notice.title, season=season, episode=notice.episode, clock=self._clock)
        except Problem as p:
            raise Failure(str(p))
        found = out.found
        return Checked(ch, season, notice.episode_raw, found, found.notes if found is not None else out.notes, notice.file)

    async def replace_link(self, notice: ReplaceNotice) -> Replaced:
        """Give the episode button of a published post the link of a new file. The post is read live and must still show that
        episode; only the link of that one button changes (never a new post, never another button)."""
        ctx = self.ctx
        ch = await self._target_channel(notice, action="replace")
        mid = notice.message_id
        if not mid:
            raise Failure("The message does not say which post to change: it has no “Message:” line.")
        if notice.episode is None:
            raise Failure("The message does not say which episode the post is for: it has no usable “Episode:” line.")
        if not notice.post_id:
            raise Failure("The message does not say which post of the Database Channel holds the new file: it has no “Post:” line.")
        ep = notice.episode_raw
        seen = await self._wait_for_share(await self._database_channel(), Notice(post_id=notice.post_id))
        link = norm_url(file_link(seen.found[1]))
        if not link:
            raise Failure(f"The 🔁 Share URL button of that post has a link I cannot use: {seen.found[1][:150]}")
        peer = peer_of(ch)
        try:
            (m,) = await fetch_messages(ctx.client, peer, [mid])
        except errors.RPCError as e:
            raise Failure(f"I could not look at the post in “{ch.title}”: {explain_rpc(e)}")
        except TelegramStuck as e:
            raise Failure(str(e))
        if is_skippable(m):
            raise Failure(f"Message {mid} of “{ch.title}” is not in the channel any more, so there is nothing to change.")
        post = read_post(m)
        if not post.buttons or notice.episode not in post.episodes:
            raise Failure(f"Message {mid} of “{ch.title}” does not show episode {ep} (any more), so I did not change it.")
        button = pick_button(post, notice.episode)
        if button is None:
            raise Failure(f"Message {mid} of “{ch.title}” has no link button that is clearly the one of episode {ep}, so I did not change it.")
        markup = relinked(m.reply_markup, button[0], button[1], link)
        try:
            how = await ensure_markup(ctx.client, peer, mid, markup)
        except LookupError:
            raise Failure(f"Message {mid} of “{ch.title}” is not in the channel any more, so there is nothing to change.")
        except ButtonsNotShown:
            raise Failure(f"Telegram accepted the change, but the post in “{ch.title}” still shows its old link.")
        except errors.RPCError as e:
            raise Failure(f"Telegram refused to change the post in “{ch.title}”: {explain_rpc(e)}")
        except TelegramStuck as e:
            raise Failure(str(e))
        done = Replaced(ch, mid, post_link(ch, mid), button[2], link, ep, notice.file)
        if how == "fine":
            done.notes.append("The post already had this link.")
        if seen.via == "userbot":
            done.notes.append("The Share URL button was read through the userbot.")
        try:
            await ctx.db.update_post_by_message(ch.id, mid, buttons=ser_markup(markup))
        except Exception:  # noqa: BLE001 - the channel is right; the next sync corrects the saved copy
            log.warning("could not save the new link of %s/%s", ch.id, mid, exc_info=True)
        if how != "fine":  # an episode was replaced: the channel's notice about an earlier one is out of date
            done.notes += await self._old_notice_notes(ch)
        return done

    async def announce(self, notice: AnnounceNotice) -> Announced:
        """An episode of the channel was replaced.  The channel's earlier notice goes - whatever is asked now, another episode was
        replaced - and, for ``Notify: yes``, the post that has the episode (found like the check finds it) gets a new one as a reply.
        A message that cannot be used changes nothing: it is read through before anything is deleted."""
        ctx = self.ctx
        ch = await self._target_channel(notice, action="announce")
        if notice.notify is None:
            shown = f" (it says “{notice.notify_raw}”)" if notice.notify_raw else ""
            raise Failure(f"The message has no usable “Notify:” line{shown}: it has to be yes or no.")
        if notice.notify:
            if notice.episode is None:
                shown = f" (it says “{notice.episode_raw}”)" if notice.episode_raw else ""
                raise Failure(f"The message has no usable “Episode:” line{shown}: it has to be a number.")
            if notice.season_raw and notice.season is None:
                raise Failure(f"The “Season:” line of the message (“{notice.season_raw}”) is not a number.")
        notes, problem = await self._old_notice(ch)
        if not notice.notify:
            if problem:  # deleting the earlier notice is all that was asked: when it stays, that is a failure
                raise Failure(notes[0])
            return Announced(ch, notice.episode_raw, False, notes=notes, file=notice.file)

        def refused(reason: str) -> Failure:  # what was done on the way (the old notice is gone) is part of the answer
            return Failure(" ".join([reason, *notes]))

        own = parse_title(notice.title).season  # "Black Clover Season 2" says it itself
        season = notice.season if notice.season is not None else own if own is not None else 1
        try:
            out = await find_episode(ctx, ch, asked=notice.title, season=season, episode=notice.episode, clock=self._clock)
        except Problem as p:
            raise refused(str(p))
        if out.found is None:
            why = " ".join(" ".join(out.notes).split())
            raise refused(
                f"I could not find episode {notice.episode_raw} of season {season} in “{ch.title}”, so there is no post to reply to."
                + (f" {why}" if why else "")
            )
        post = out.found.post
        try:
            mid = await send_notice(ctx, ch, post.id, notice.episode_raw)
        except errors.RPCError as e:
            raise refused(f"Telegram refused the notice in “{ch.title}”: {explain_rpc(e)}")
        return Announced(ch, notice.episode_raw, True, mid, post.id, notes + out.found.notes, notice.file)

    async def delete(self, notice: DeleteNotice) -> Deleted:
        """Delete a post this bot made by itself: in its channel (the userbot takes over where Telegram refuses the bot, as in
        My posts) and in My posts. A post that is gone from the channel and from My posts counts as deleted."""
        ctx, db = self.ctx, self.ctx.db
        ch = await self._target_channel(notice, action="delete")
        mid = notice.message_id
        if not mid:
            raise Failure("The message does not say which post to delete: it has no “Message:” line.")
        peer = peer_of(ch)
        post = await db.find_by_message(ch.id, mid)
        done = Deleted(channel=ch, message_id=mid, file=notice.file)
        if post is None:  # not in My posts: only a message that is gone from the channel as well counts as deleted
            try:
                gone = await gone_ids(ctx.client, peer, [mid])
            except errors.RPCError as e:
                raise Failure(f"I could not look at the post in “{ch.title}”: {explain_rpc(e)}")
            if mid not in gone:
                raise Failure(
                    f"Message {mid} of “{ch.title}” is not one of the posts this bot published (My posts does not have it), "
                    "so I did not delete it."
                )
            done.notes.append("The post was already gone from the channel and from My posts.")
            return done
        if post.source != "bot" or post.created_by:
            raise Failure(
                f"Message {mid} of “{ch.title}” was not published automatically, so I did not delete it. "
                "Delete it from My posts if you want it gone."
            )
        fallback, deleter = await ctx.userbot.fallback_for(ch) if ctx.userbot is not None else (None, None)
        try:
            out = await delete_batch(ctx.client, peer, [mid], fallback)
        except errors.RPCError as e:
            raise Failure(f"Telegram refused to look at the post in “{ch.title}”: {explain_rpc(e)}")
        finally:
            if deleter is not None:
                await deleter.close()
        if mid not in out.gone:
            why = delete_problem_text(ctx.userbot, bot_error=out.bot_error, fallback_error=out.fallback_error, tried=out.tried_userbot)
            raise Failure(f"Telegram did not delete the post in “{ch.title}”. {why} It is still in My posts.")
        await db.forget_posts(post.channel_id, [mid])  # gone from the channel: from My posts too, with what hangs on it
        if out.by_userbot:
            done.notes.append("The bot was not allowed to delete it, so the userbot did.")
        return done

    async def _target_channel(self, notice: Any, *, action: str = "post") -> Any:
        """The channel the message names: connected to this bot, switched on, and not the Database Channel itself.
        `action` (post, delete, check, replace or announce) only decides how a refusal is worded."""
        deleting = action == "delete"
        if notice.channel is None:
            if notice.channel_raw:
                raise Failure(f"The message names “{notice.channel_raw}” as the channel, which is not a channel id (like -1001234567890).")
            if deleting:
                raise Failure("The message does not say which channel the post is in: it has no “Channel:” line.")
            if action in ("check", "replace", "announce"):
                raise Failure("The message does not say which channel the episode is in: it has no “Channel:” line.")
            raise Failure(
                "The message does not say which channel to post in: it has no “Channel:” line "
                "(the Channel option of the format the episode was renamed with)."
            )
        cid = channel_id_of(notice.channel)
        if cid == channel_id_of(self.ctx.cfg.db_channel):
            raise Failure(
                "The channel in the message is the Database Channel itself - this bot only deletes the posts it made in the channel of the series."
                if deleting
                else "The channel in the message is the Database Channel itself - the episode is posted in the channel of the series, look there."
                if action in ("check", "replace", "announce")
                else "The channel in the message is the Database Channel itself - the post has to go to the channel of the series."
            )
        ch = await self.ctx.db.get_channel(cid)
        if ch is None or not ch.active:
            raise Failure(
                f"The channel {notice.channel} is not connected to this bot (/channels lists the connected ones, /addchannel adds one), "
                f"so I cannot {({'delete': 'delete', 'check': 'look', 'replace': 'change the post', 'announce': 'write'}).get(action, 'post')} there."
            )
        return ch

    async def _database_channel(self) -> Any:
        cid = channel_id_of(self.ctx.cfg.db_channel)
        ch = await self.ctx.db.get_channel(cid)
        if ch is not None:
            return ch
        try:  # not one of the registered channels: ask Telegram
            ent = await self.ctx.client.get_entity(types.PeerChannel(cid))
        except Exception as e:  # noqa: BLE001
            raise Failure(f"I cannot open the Database Channel ({type(e).__name__}). Is the bot an admin there?")
        if not isinstance(ent, types.Channel):
            raise Failure("DB_CHANNEL is not a channel.")
        return ent

    # ------------------------------------------------------------------------------------ waiting for the button
    async def _wait_for_share(self, ch: Any, notice: Notice) -> Seen:
        """The file link of a Database Channel post: its Share URL button, looked for once, else the File Share Bot is asked.
        When that bot does not answer, the button is waited for (an older file-store bot adds it a few seconds after the post
        appears, so "no button" is only an answer once the whole wait is over)."""
        wait = max(MIN_SHARE_URL_WAIT, self.ctx.cfg.share_url_wait)
        started = self._clock()
        look = Look()
        seen: Optional[Seen] = None
        asked = False
        try:
            while True:
                seen = await self._look(ch, notice.post_id, look, userbot_too=self._clock() - started >= BOT_ONLY_SECONDS)
                if seen is not None and seen.found:
                    return seen
                if seen is not None and not is_file(seen.msg):
                    raise Failure(f"The post of the Database Channel is not a file ({self._kind(seen.msg)}), so there is nothing to publish.")
                if seen is not None and not asked:
                    asked = True
                    url = await self._ask_file_store(notice.post_id or seen.msg.id)
                    if url:
                        return Seen(seen.msg, ("Share URL", url), "store")
                    continue  # no answer: the button may be there by now
                if self._clock() - started >= wait:
                    break
                await self._sleep(POLL_SECONDS)
        finally:
            if look.reader is not None:
                await look.reader.close()
        raise Failure(self._no_button(seen, look, wait))

    async def _ask_file_store(self, post_id: int) -> str:
        """The File Share Bot's link for a post of the Database Channel; "" when it does not answer (the button is waited for
        then). Failure when it says it cannot make the link."""
        if self.file_store_wait <= 0:  # not to be asked
            return ""
        ref = secrets.token_hex(4)
        answer: asyncio.Future = asyncio.get_running_loop().create_future()
        self._asked[ref] = answer
        try:
            request = f"Get the file link\nChannel: {marked_chat_id(self.ctx.cfg.db_channel)}\nPost: {post_id}\nRef: {ref}"
            try:
                await flood_retry(lambda: self.ctx.client.send_message(
                    marked_chat_id(self.ctx.cfg.comm_chat), request, parse_mode=None, link_preview=False))
            except Exception as e:  # noqa: BLE001 - the button may still come
                log.warning("could not ask the File Share Bot: %s", e)
                return ""
            try:
                ready, detail = await asyncio.wait_for(answer, self.file_store_wait)
            except asyncio.TimeoutError:
                log.info("the File Share Bot did not answer about post %s: looking for the Share URL button instead", post_id)
                return ""
        finally:
            self._asked.pop(ref, None)
        if not ready:
            raise Failure(f"The File Share Bot could not make the link: {detail or 'no reason given'}")
        return detail

    def file_store_answer(self, event: Any) -> None:
        """"File link ready" / "File link failed" in the communication chat, for a question of :meth:`_ask_file_store`."""
        text = getattr(event, "raw_text", None) or ""
        waiting = self._asked.get(_field(text, "ref"))
        found = _FILE_LINK_RX.search(text)
        if waiting is None or waiting.done() or found is None:
            return
        sender = getattr(event, "sender_id", None)
        store = self.ctx.cfg.file_share_bot_id
        if (store and sender != store) or sender == self.ctx.cfg.autorename_bot_id:
            return
        if found.group(1).lower() == "ready":
            url = _field(text, "url")
            if url:
                waiting.set_result((True, url))
        else:
            waiting.set_result((False, found.group(2).strip()))

    @staticmethod
    def _kind(msg: Any) -> str:
        if getattr(msg, "photo", None) is not None:
            return "a photo"
        return "text" if (getattr(msg, "message", "") or "").strip() else "an unsupported message"

    def _no_button(self, seen: Optional[Seen], look: Look, wait: float) -> str:
        secs = int(wait)
        if seen is None:
            why = "; ".join(look.notes.values()) or "it is not there"
            return f"I could not read the post of the Database Channel ({why})."
        ub = self.ctx.userbot
        if look.reader is not None or (ub is not None and ub.enabled and not look.reader_failed):
            where = "through the bot and through the userbot"
        else:
            where = "through the bot (no userbot is set up or reachable)"
        extra = f" {'; '.join(look.notes.values())}." if look.notes else ""
        return (
            f"No 🔁 Share URL button was found on that post of the Database Channel after waiting {secs} seconds (looked {where}), "
            f"and the File Share Bot did not answer.{extra}"
        )

    async def _look(self, ch: Any, post_id: Optional[int], look: Look, *, userbot_too: bool) -> Optional[Seen]:
        """One look: through the bot; when the bot cannot read the post, or sees no button once the file-store bot has had
        its time, through the userbot as well."""
        msg = await self._bot_read(ch, post_id, look)
        found = share_button(msg.reply_markup) if msg is not None and is_file(msg) else None
        if found:
            return Seen(msg, found, "bot")
        if msg is None or (userbot_too and is_file(msg)):
            other = await self._userbot_read(ch, post_id, look)
            if other is not None:
                return Seen(other, share_button(other.reply_markup) if is_file(other) else None, "userbot")
        return Seen(msg, None, "bot") if msg is not None else None

    async def _bot_read(self, ch: Any, post_id: Optional[int], look: Look) -> Any:
        try:
            if post_id:
                msgs = [m for m in await fetch_messages(self.ctx.client, peer_of(ch), [post_id]) if not is_skippable(m)]
                return msgs[0] if msgs else None
            return await self._bot_latest(ch)
        except errors.RPCError as e:
            look.notes["bot"] = f"Telegram refused the bot ({type(e).__name__})"
            return None

    async def _bot_latest(self, ch: Any) -> Any:
        """The newest post of a channel, as far as a bot can tell: look upwards from the newest post My posts knows."""
        client, peer = self.ctx.client, peer_of(ch)
        first = await self.ctx.db.max_saved_id(ch.id)
        if not first:
            top = await get_top_id(client, peer) or 1
            first = max(1, top - 200)
        newest = None
        for _ in range(8):
            msgs = [m for m in await fetch_messages(client, peer, list(range(first, first + 100))) if not is_skippable(m)]
            if not msgs:
                break
            newest = max(msgs, key=lambda m: m.id)
            first = newest.id + 1
        return newest

    async def _userbot_read(self, ch: Any, post_id: Optional[int], look: Look) -> Any:
        ub = self.ctx.userbot
        if look.reader is None and not look.reader_failed:
            reader = await ub.reader_for(ch) if ub is not None else None
            if reader is None:
                look.reader_failed = True
                if ub is not None and ub.enabled:
                    look.notes["userbot"] = f"the userbot is not connected: {ub.last_error or 'unknown reason'}"
            else:
                look.reader = reader
        if look.reader is None:
            return None
        try:
            msgs = [m for m in await look.reader.read(post_id) if not is_skippable(m)]
        except (UserbotError, errors.RPCError) as e:
            look.reader_failed = True
            look.notes["userbot"] = f"the userbot could not read it: {e}"
            await look.reader.close()
            look.reader = None
            return None
        return msgs[0] if msgs else None

    # ---------------------------------------------------------------------------------------------- the new post
    async def _post(self, ch: Any, templates: Templates, notice: Notice, link: str, name: str) -> Published:
        db = self.ctx.db
        text, entities, label = render_post(templates, {"episode": notice.episode, "channel": ch.title or ""})
        if not text.strip() or not label:
            raise Failure("The message text or the button name of the post comes out empty - check /autopublish.")
        post = await db.create_post(
            channel_id=ch.id, created_by=0, status="draft", source="bot", text=text, entities=entities,
            buttons=[[{"t": label, "u": link}]], media_kind=None, media_file_id=None, link_preview=False,
        )
        try:
            sent = await send_post(self.ctx.client, peer_of(ch), post)
        except errors.RPCError as e:
            await db.delete_post(post.id)
            raise Failure(f"Telegram would not let the bot post in “{ch.title}”: {explain_rpc(e)}")
        except Exception:
            await db.delete_post(post.id)
            raise
        await db.release_slot(ch.id, sent.id, keep_pid=post.id)  # the sync may have picked the message up a moment ago
        await db.update_post(post.id, status="sent", message_id=sent.id, sent_at=utcnow())
        return Published(
            channel=ch, link=post_link(ch, sent.id), label=label, url=link, file=name or notice.file, episode=notice.episode,
            message_id=sent.id, notes=await self._old_notice_notes(ch),  # something new is posted: the notice about a replacement goes
        )

    async def _old_notice(self, ch: Any) -> Tuple[list, str]:
        """Delete the channel's notice about a replaced episode (something else was posted or replaced since): ``(what to tell about it, why it
        could not be deleted - empty when it could, or there was none)``."""
        removed, problem = await clear_notice(self.ctx, ch)
        if problem:
            return [f"The earlier notice of this channel could not be deleted: {problem}"], problem
        return (["The earlier notice of this channel was deleted."] if removed else []), ""

    async def _old_notice_notes(self, ch: Any) -> list:
        return (await self._old_notice(ch))[0]
