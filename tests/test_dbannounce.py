"""Telling the subscribers an episode was replaced: the autorename bot's "Announce the replaced episode" message -> a notice that replies
to the post of the episode.  A channel keeps one at most; it goes when something new is posted in the channel or another episode of it
is replaced."""
import asyncio
import itertools
from types import SimpleNamespace

import pytest

from app import buttons_sync, dbpublish
from app.dbpublish import (
    AnnounceNotice,
    parse_announce_notice,
    parse_check_notice,
    parse_delete_notice,
    parse_link_notice,
    parse_notice,
    parse_replace_notice,
)
from app.replaced import DEFAULT_NOTICE, clear_notice, notice_text, remembered, setting_key

from .fakes import rpc
from .harness import App
from .test_dbdelete import FakeDeleter, FakeUserbot, removal
from .test_dbpublish import BLACK, BLACKM, DBM, file_post, handle, notice, run
from .test_dbreplace import replacement
from .test_episodes import black_clover, make_series
from .test_sync import OLD, foreign
from .test_userbot import FULL, make_userbot

NAME = "Black Clover - S02E04.mkv"
KEY = setting_key(SimpleNamespace(id=BLACK))
DEFAULT = "🔄 <b>Episode 04 has been replaced</b> with the English dub."
GONE = "The earlier notice of this channel was deleted."
OLD_GONE = "ℹ️ " + GONE  # (as a note of a result)
_event_ids = itertools.count(1000)


@pytest.fixture(autouse=True)
def no_settling_pause(monkeypatch):
    """Checking that the buttons show takes a short pause after each edit: not in the tests."""
    real = buttons_sync.ensure_markup

    async def quick(client, peer, message_id, markup_, *, pause=0.0):
        return await real(client, peer, message_id, markup_, pause=0)

    monkeypatch.setattr(dbpublish, "ensure_markup", quick)


def announcement(*, channel=BLACKM, title="Black Clover Season 2", season=2, episode="04", notify="yes", file=NAME, ref="a1"):
    """What the autorename bot writes after "yes, tell the subscribers" (or "no": then the earlier notice goes, nothing new is posted)."""
    lines = ["Announce the replaced episode"]
    for label, value in (
        ("Channel", channel), ("Title", title), ("Season", season), ("Episode", episode), ("Notify", notify), ("File", file), ("Ref", ref)
    ):
        if value is not None:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


def received(ref="a1", *, notify=True):
    what = "posting the notice…" if notify else "clearing the channel's earlier notice…"
    return f"📥 Message received - {what}\nRef: {ref}"


def sent_text(post, mid, *, ep="04", notes=(), file=NAME, ref="a1"):
    return "\n".join(
        [
            "📣 Notice sent successfully",
            "Channel: Black Clover English",
            f"Post: https://t.me/blackclover/{post}",
            f"Message: {post}",
            f"Notice: https://t.me/blackclover/{mid}",
            f"Episode: {ep}",
            *notes,
            f"File: {file}",
            f"Ref: {ref}",
        ]
    )


def failed_text(reason, file=NAME, ref="a1"):
    return f"❌ Notice failed: {reason}\nFile: {file}\nRef: {ref}"


async def world(tmp_path, **cfg):
    """The app, the channel of the series (a banner, then the episodes, then the next banner ...) and where the bot's own posts and
    notices go: into that channel, as replies where it says so."""
    app, black = await make_series(tmp_path, **cfg)
    ids = black_clover(black)

    async def send(peer, message="", **kw):
        app.tg.sent.append(("text", peer, message, kw))
        return SimpleNamespace(id=black._new(message, None, None, reply_to=kw.get("reply_to")).id)

    app.tg.send_message = send
    return app, black, ids


async def say(app, text):
    """A message of the autorename bot (each one is a new message)."""
    return await handle(app, text, mid=next(_event_ids))


def newer(black, ids):
    """The messages of the channel that are not the series: what the bot added."""
    top = max(i for i in ids.values())
    return [i for i in sorted(black.msgs) if i > top]


async def announce(app, black, ids, **kw):
    """Announce an episode and give the id of the notice that came of it."""
    before = set(newer(black, ids))
    ev = await say(app, announcement(**kw))
    assert ev.replies[1].startswith("📣 Notice sent successfully"), ev.replies
    (mid,) = set(newer(black, ids)) - before
    return mid, ev


async def publish_next(app, *, ref="p1"):
    """The autorename bot has an episode posted in the channel (the next one of the series)."""
    return await say(app, notice(post=file_post(app).id, ref=ref))


# ------------------------------------------------------------------------------------------------ the message
def test_the_announcement_is_read_line_by_line():
    n = parse_announce_notice(announcement())
    assert n == AnnounceNotice(
        channel=BLACKM, channel_raw=str(BLACKM), title="Black Clover Season 2", season=2, season_raw="2", episode=4, episode_raw="04",
        notify=True, notify_raw="yes", file=NAME, ref="a1",
    )
    assert parse_announce_notice("Announce the replaced episode") == AnnounceNotice()


def test_the_announcement_forgives_capitals_and_spacing():
    n = parse_announce_notice("  ANNOUNCE   the Replaced  EPISODE\nchannel :-1009\nepisode:7\nNOTIFY :  Yes \nREF: x")
    assert (n.channel, n.episode, n.notify, n.ref, n.title, n.season, n.file) == (-1009, 7, True, "x", "", None, "")


@pytest.mark.parametrize(
    "word,want",
    [("yes", True), ("Y", True), ("TRUE", True), ("on", True), ("no", False), ("N", False), ("off", False), ("false", False), ("maybe", None), ("", None)],
)
def test_the_notify_line_is_yes_or_no(word, want):
    assert parse_announce_notice(f"Announce the replaced episode\nNotify: {word}").notify is want
    assert parse_announce_notice("Announce the replaced episode\nEpisode: 4").notify is None  # no line at all


@pytest.mark.parametrize(
    "lines,season,episode",
    [("Season: 2\nEpisode: 04", 2, 4), ("Season: 03\nEpisode: 1147", 3, 1147), ("Season: two\nEpisode: x", None, None), ("Season: 1000\nEpisode: 12345", None, None)],
)
def test_season_and_episode_are_numbers_or_nothing(lines, season, episode):
    n = parse_announce_notice("Announce the replaced episode\n" + lines)
    assert (n.season, n.episode) == (season, episode)
    assert n.episode_raw == lines.split("Episode: ")[1] and n.season_raw == lines.split("\n")[0].split(": ")[1]


def test_the_announcement_is_no_other_message_and_no_other_message_is_one():
    text = announcement()
    for other in (parse_notice, parse_delete_notice, parse_link_notice, parse_check_notice, parse_replace_notice):
        assert other(text) is None, other
    for other in (
        notice(post=3), removal(message=3), replacement(message=5), "Get the share URL\nPost: 3",
        "Check if the episode is already uploaded\nEpisode: 8", "Please announce the replaced episode\nNotify: yes",
        "Message received\nAnnounce the replaced episode", "📣 Notice sent successfully", "", None,
    ):
        assert parse_announce_notice(other) is None, other


def test_the_text_of_the_notice_fills_in_the_episode_and_escapes_it():
    assert notice_text("", "04") == DEFAULT == DEFAULT_NOTICE.replace("{episode}", "04")
    assert notice_text("Back: {episode} / {episode}", "7") == "Back: 7 / 7"
    assert notice_text("<i>{episode}</i>", "<b>&") == "<i>&lt;b&gt;&amp;</i>"
    assert notice_text("no variable", "7") == "no variable"


# ------------------------------------------------------------------------------------------------ the notice
def test_the_notice_replies_to_the_post_of_the_episode(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        before = len(black.msgs)
        ev = await say(app, announcement())
        (mid,) = newer(black, ids)
        assert ev.replies == [received(), sent_text(ids[2, 4], mid)]
        assert ev.kw == {"parse_mode": None, "link_preview": False}
        kind, peer, text, kw = app.tg.sent[-1]
        assert (kind, peer.channel_id, text) == ("text", BLACK, DEFAULT)
        assert kw == {"reply_to": ids[2, 4], "parse_mode": "html", "link_preview": False}
        assert black.msgs[mid].reply_to.reply_to_msg_id == ids[2, 4] and len(black.msgs) == before + 1
        assert black.edits == [] and black.delete_requests == [] and len(app.tg.sent) == 1  # nothing else was touched or sent
        await app.db.close()

    run(go())


@pytest.mark.parametrize(
    "title,season,episode,key",
    [
        ("Black Clover Season 2", None, "04", (2, 4)),  # the season is in the title ...
        ("Black Clover", 2, "07", (2, 7)),  # ... or in a line of its own
        ("Black Clover Season 2", 3, "22", (3, 22)),  # the line wins over the title
        ("Black Clover", None, "03", (1, 3)),  # said nowhere: the first season
        ("Black Clover S3", None, "24", (3, 24)),
        ("Black Clover", 1, "5", (1, 5)),  # the number the way the file has it or not
    ],
)
def test_it_finds_the_post_by_title_season_and_episode(tmp_path, title, season, episode, key):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, ev = await announce(app, black, ids, title=title, season=season, episode=episode)
        assert black.msgs[mid].reply_to.reply_to_msg_id == ids[key], ev.replies
        assert f"\nMessage: {ids[key]}\n" in ev.replies[1] and f"\nEpisode: {episode}\n" in ev.replies[1]
        await app.db.close()

    run(go())


def test_the_notice_is_remembered_and_kept_out_of_my_posts(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        assert await app.db.get_setting(KEY) == {"ids": [mid]} and await remembered(app.ctx, SimpleNamespace(id=BLACK)) == [mid]
        assert (BLACK, mid) in app.ctx.sync_ignore and mid in await app.db.ignored_ids(BLACK)
        assert await app.db.find_by_message(BLACK, mid) is None
        await app.db.close()

    run(go())


def test_the_sync_does_not_bring_the_notice_into_my_posts(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        await app.text("/sync")  # the first look: what comes after it is recorded
        first, _ = await announce(app, black, ids)
        black.msgs[first].date = OLD  # (not too fresh to judge)
        app.ctx.sync_ignore.clear()  # a restart forgets what was only in memory: the saved mark is enough
        other = foreign(black, "a post of somebody else").id
        await app.text("/sync")
        assert await app.db.find_by_message(BLACK, other) is not None  # a post made outside the bot is recorded ...
        assert await app.db.find_by_message(BLACK, first) is None  # ... the notice of the bot is not

        second, _ = await announce(app, black, ids, episode="07")
        black.msgs[second].date = OLD
        await app.db.forget_posts(BLACK, [second])  # the saved mark gone: the one in memory is enough
        other = foreign(black, "another post of somebody else").id
        await app.text("/sync")
        assert await app.db.find_by_message(BLACK, other) is not None and await app.db.find_by_message(BLACK, second) is None
        await app.db.close()

    run(go())


def test_the_owner_can_word_the_notice_himself(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path, replaced_notice="⚠️ <b>{episode}</b> is back - get it again!")
        mid, _ = await announce(app, black, ids, episode="07")
        assert black.msgs[mid].message == "⚠️ <b>07</b> is back - get it again!"
        await app.db.close()

    run(go())


def test_a_new_notice_replaces_the_earlier_one(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        first, _ = await announce(app, black, ids)
        second, ev = await announce(app, black, ids, episode="07")
        assert ev.replies[1] == sent_text(ids[2, 7], second, ep="07", notes=[OLD_GONE])
        assert first not in black.msgs and black.msgs[second].reply_to.reply_to_msg_id == ids[2, 7]
        assert black.delete_requests == [[first]] and newer(black, ids) == [second]
        assert await app.db.get_setting(KEY) == {"ids": [second]}
        assert (BLACK, first) not in app.ctx.sync_ignore and first not in await app.db.ignored_ids(BLACK)
        assert (BLACK, second) in app.ctx.sync_ignore
        await app.db.close()

    run(go())


# ----------------------------------------------------------------------------------- "no": only the old notice goes
def test_without_notifying_only_the_earlier_notice_is_deleted(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        first, _ = await announce(app, black, ids)
        before = len(app.tg.sent)
        ev = await say(app, announcement(notify="no", episode="07"))
        assert ev.replies == [
            received(notify=False),
            f"🧹 Notice cleared\nChannel: Black Clover English\n{OLD_GONE}\nFile: {NAME}\nRef: a1",
        ]
        assert first not in black.msgs and newer(black, ids) == [] and len(app.tg.sent) == before  # nothing new was written
        assert await app.db.get_setting(KEY) is None
        assert (BLACK, first) not in app.ctx.sync_ignore and first not in await app.db.ignored_ids(BLACK)
        await app.db.close()

    run(go())


def test_a_notice_that_will_not_go_makes_the_clearing_fail(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        first, _ = await announce(app, black, ids)
        black.undeletable.add(first)
        app.ctx.userbot = FakeUserbot(None, enabled=False)  # nobody can delete it: clearing is all this message asks for
        ev = await say(app, announcement(notify="no"))
        assert ev.replies[0] == received(notify=False)
        assert ev.replies[1].startswith("❌ Notice failed: The earlier notice of this channel could not be deleted: "), ev.replies
        assert ev.replies[1].endswith(f"\nFile: {NAME}\nRef: a1") and first in black.msgs
        assert await app.db.get_setting(KEY) == {"ids": [first]}  # still remembered: the next try deletes it
        black.undeletable.clear()
        ev = await say(app, announcement(notify="no", ref="a2"))
        assert ev.replies[1] == f"🧹 Notice cleared\nChannel: Black Clover English\n{OLD_GONE}\nFile: {NAME}\nRef: a2"
        assert first not in black.msgs and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_without_notifying_and_without_an_earlier_notice_nothing_happens(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        ev = await say(app, announcement(notify="no", title=None, season=None, episode=None))  # no episode needed to clear
        assert ev.replies == [received(notify=False), f"🧹 Notice cleared\nChannel: Black Clover English\nFile: {NAME}\nRef: a1"]
        assert black.delete_requests == [] and app.tg.sent == [] and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


# ---------------------------------------------------------------------------------------------- what goes wrong
def test_an_episode_that_is_not_in_the_channel_gets_no_notice(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        ev = await say(app, announcement(title="Black Clover Season 3", season=None, episode="04"))  # season 3 has 20 to 24 only
        assert ev.replies[0] == received()
        assert ev.replies[1].startswith(
            "❌ Notice failed: I could not find episode 04 of season 3 in “Black Clover English”, so there is no post to reply to."
        ), ev.replies
        assert ev.replies[1].endswith(f"\nFile: {NAME}\nRef: a1")
        assert newer(black, ids) == [] and app.tg.sent == [] and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_the_earlier_notice_still_goes_when_the_new_one_cannot_be_placed(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        first, _ = await announce(app, black, ids)
        ev = await say(app, announcement(season=3, episode="04"))
        assert ev.replies[1].startswith("❌ Notice failed: I could not find episode 04 of season 3") and GONE in ev.replies[1], ev.replies
        assert first not in black.msgs and await app.db.get_setting(KEY) is None  # another episode was replaced: the old notice is out of date
        await app.db.close()

    run(go())


def test_a_refusal_of_telegram_is_told(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)

        async def refuse(peer, message="", **kw):
            raise rpc("ChatWriteForbiddenError")

        app.tg.send_message = refuse
        ev = await say(app, announcement())
        assert ev.replies[1].startswith("❌ Notice failed: Telegram refused the notice in “Black Clover English”: "), ev.replies
        assert newer(black, ids) == [] and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


@pytest.mark.parametrize(
    "kw,reason",
    [
        (dict(notify=None), "The message has no usable “Notify:” line: it has to be yes or no."),
        (dict(notify="maybe"), "The message has no usable “Notify:” line (it says “maybe”): it has to be yes or no."),
        (dict(episode=None), "The message has no usable “Episode:” line: it has to be a number."),
        (dict(episode="four"), "The message has no usable “Episode:” line (it says “four”): it has to be a number."),
        (dict(season="two"), "The “Season:” line of the message (“two”) is not a number."),
    ],
)
def test_a_message_that_cannot_be_used_changes_nothing(tmp_path, kw, reason):
    async def go():
        app, black, ids = await world(tmp_path)
        first, _ = await announce(app, black, ids)
        ev = await say(app, announcement(**kw))
        assert ev.replies[1] == failed_text(reason), ev.replies
        assert first in black.msgs and black.delete_requests == [] and await app.db.get_setting(KEY) == {"ids": [first]}
        await app.db.close()

    run(go())


@pytest.mark.parametrize(
    "channel,reason",
    [
        (None, "The message does not say which channel the episode is in: it has no “Channel:” line."),
        ("Black Clover", "The message names “Black Clover” as the channel, which is not a channel id (like -1001234567890)."),
        (DBM, "The channel in the message is the Database Channel itself - the episode is posted in the channel of the series, look there."),
        (-1000000000777, "The channel -1000000000777 is not connected to this bot (/channels lists the connected ones, /addchannel adds one), so I cannot write there."),
    ],
)
def test_the_channel_has_to_be_one_of_the_bots(tmp_path, channel, reason):
    async def go():
        app, black, ids = await world(tmp_path)
        ev = await say(app, announcement(channel=channel))
        assert ev.replies == [received(), failed_text(reason)]
        assert newer(black, ids) == [] and app.tg.sent == []
        await app.db.close()

    run(go())


def test_the_same_message_is_answered_once(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        first = await handle(app, announcement(), mid=5)
        again = await handle(app, announcement(), mid=5)
        assert len(first.replies) == 2 and again.replies == [] and len(newer(black, ids)) == 1
        await app.db.close()

    run(go())


def test_it_waits_for_the_post_that_is_being_made(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        async with app.ctx.publisher.lock:  # a publication is under way
            task = asyncio.create_task(say(app, announcement()))
            done, _ = await asyncio.wait({task}, timeout=0.5)  # (without the lock the answer would come at once)
            assert not done and newer(black, ids) == []
        ev = await asyncio.wait_for(task, 5)
        assert ev.replies[1].startswith("📣 Notice sent successfully")
        await app.db.close()

    run(go())


# -------------------------------------------------------------------- a new episode of the channel: the notice goes
def test_an_episode_published_by_the_bot_deletes_the_notice(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        ev = await publish_next(app)
        assert ev.replies[-1].startswith("✅ Post published successfully") and OLD_GONE in ev.replies[-1], ev.replies
        assert mid not in black.msgs and black.delete_requests == [[mid]]
        assert await app.db.get_setting(KEY) is None
        assert (BLACK, mid) not in app.ctx.sync_ignore and mid not in await app.db.ignored_ids(BLACK)
        await app.db.close()

    run(go())


def test_a_post_with_no_notice_to_delete_says_nothing_about_it(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        ev = await publish_next(app)
        assert ev.replies[-1].startswith("✅ Post published successfully") and "notice" not in ev.replies[-1]
        assert black.delete_requests == []
        await app.db.close()

    run(go())


def test_a_notice_of_another_channel_stays(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        other = app.tg._new("notice of the Database Channel", None, None).id  # a notice remembered for another channel
        await app.db.set_setting(setting_key(SimpleNamespace(id=1)), {"ids": [other]})
        await announce(app, black, ids)
        await publish_next(app)
        assert other in app.tg.msgs and await app.db.get_setting("notice:1") == {"ids": [other]}
        await app.db.close()

    run(go())


# ---------------------------------------------------------------- another episode replaced: the notice goes as well
def test_replacing_the_link_of_another_episode_deletes_the_notice(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        ev = await say(app, replacement(message=ids[2, 7], episode="07", post=file_post(app).id))
        assert ev.replies[-1].startswith("🔄 Post updated successfully") and OLD_GONE in ev.replies[-1], ev.replies
        assert mid not in black.msgs and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_a_link_that_did_not_change_leaves_the_notice_alone(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        new_file = file_post(app)
        await say(app, replacement(message=ids[2, 4], episode="04", post=new_file.id))
        mid, _ = await announce(app, black, ids)
        ev = await say(app, replacement(message=ids[2, 4], episode="04", post=new_file.id))  # the same link again: nothing was replaced
        assert "The post already had this link." in ev.replies[-1] and "notice" not in ev.replies[-1], ev.replies
        assert mid in black.msgs and await app.db.get_setting(KEY) == {"ids": [mid]}
        await app.db.close()

    run(go())


def test_a_check_changes_nothing_about_the_notice(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        ev = await say(app, "Check if the episode is already uploaded\nChannel: %d\nTitle: Black Clover Season 2\nEpisode: 07\nRef: c1" % BLACKM)
        assert len(ev.replies) == 2
        assert mid in black.msgs and await app.db.get_setting(KEY) == {"ids": [mid]}
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------------- when the old message will not go
def test_the_userbot_deletes_a_notice_that_is_too_old_for_the_bot(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        black.undeletable.add(mid)  # Telegram does not let a bot delete messages older than 48 hours
        deleter = FakeDeleter(black)
        app.ctx.userbot = FakeUserbot(deleter)
        ev = await publish_next(app)
        assert OLD_GONE in ev.replies[-1] and mid not in black.msgs
        assert black.delete_requests == [[mid]] and deleter.asked == [[mid]] and deleter.closed == 1
        assert await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_the_userbot_finds_the_channel_when_telegram_does_not_say_which_one_it_joined(tmp_path):
    """The old notice is too old for the bot; the userbot joins, but Telegram's answer to the join names no channel (a public one)."""

    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        black.undeletable.add(mid)
        black.rights = dict(FULL)  # the bot may make the one-time link and the userbot an admin
        black.join_answer_hides_channel = True
        ub, made = make_userbot(black)  # the real userbot code, against the fake account
        app.ctx.userbot = ub
        ev = await publish_next(app)
        assert ev.replies[-1].startswith("✅ Post published successfully") and OLD_GONE in ev.replies[-1] and "could not be deleted" not in ev.replies[-1]
        assert mid not in black.msgs and made["client"].deleted == [[mid]]
        assert await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_a_notice_that_stays_is_told_and_deleted_the_next_time(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        mid, _ = await announce(app, black, ids)
        black.undeletable.add(mid)
        app.ctx.userbot = FakeUserbot(None, enabled=False)  # nobody else can delete it
        ev = await publish_next(app)
        assert ev.replies[-1].startswith("✅ Post published successfully")  # the new post is not the worse for it
        assert "ℹ️ The earlier notice of this channel could not be deleted: " in ev.replies[-1] and OLD_GONE not in ev.replies[-1]
        assert "userbot" in ev.replies[-1] and mid in black.msgs
        assert await app.db.get_setting(KEY) == {"ids": [mid]} and (BLACK, mid) in app.ctx.sync_ignore  # remembered: the next try deletes it

        black.undeletable.clear()  # (the bot may delete it now)
        ev = await publish_next(app, ref="p2")
        assert OLD_GONE in ev.replies[-1] and mid not in black.msgs and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_a_notice_that_would_not_go_is_remembered_next_to_the_new_one(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        first, _ = await announce(app, black, ids)
        black.undeletable.add(first)
        app.ctx.userbot = FakeUserbot(None, enabled=False)
        second, ev = await announce(app, black, ids, episode="07")  # the first one stays (and it is told), the new one is posted
        assert "ℹ️ The earlier notice of this channel could not be deleted: " in ev.replies[1] and first in black.msgs
        assert await app.db.get_setting(KEY) == {"ids": [first, second]}

        await publish_next(app)  # the new one goes, the stubborn one is still remembered
        assert second not in black.msgs and first in black.msgs and await app.db.get_setting(KEY) == {"ids": [first]}
        assert (BLACK, second) not in app.ctx.sync_ignore and (BLACK, first) in app.ctx.sync_ignore
        black.undeletable.clear()
        ev = await publish_next(app, ref="p2")
        assert OLD_GONE in ev.replies[-1] and first not in black.msgs and await app.db.get_setting(KEY) is None
        await app.db.close()

    run(go())


def test_a_broken_notice_record_never_stops_the_post(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        real = app.db.get_setting

        async def broken(key):
            if key.startswith("notice:"):
                raise RuntimeError("the database is gone")
            return await real(key)

        app.db.get_setting = broken
        ev = await publish_next(app)
        assert ev.replies[-1].startswith("✅ Post published successfully")
        assert "could not be deleted: RuntimeError: the database is gone" in ev.replies[-1], ev.replies
        await app.db.close()

    run(go())


def test_clearing_a_notice_never_raises():
    class Broken:
        async def get_setting(self, key):
            raise RuntimeError("boom")

    ctx = SimpleNamespace(db=Broken(), userbot=None, client=None, sync_ignore=set())
    assert run(clear_notice(ctx, SimpleNamespace(id=BLACK))) == (0, "RuntimeError: boom")


def test_garbage_in_the_record_is_not_a_notice():
    class Db:
        async def get_setting(self, key):
            return {"ids": [5, "x", -3, 0, None, 7]}

    assert run(remembered(SimpleNamespace(db=Db()), SimpleNamespace(id=BLACK))) == [5, 7]


# ------------------------------------------------------------------------------ the posts the owner makes by himself
async def flows_app(tmp_path):
    app = App(tmp_path, edit_delay=0)
    await app.start()
    await app.db.save_channel(1, 5, "Anime Channel", "animech", 1)
    return app


async def put_notice(app):
    """A notice of the channel (id 1) that the bot remembers."""
    k = app.tg._new("🔄 notice", None, None).id
    await app.db.set_setting("notice:1", {"ids": [k]})
    app.ctx.sync_ignore.add((1, k))
    return k


async def new_post_by_hand(app):
    await app.text("/new")
    await app.text("Hello")
    await app.text("Get it - https://t.me/bot?start=1")
    pid = int(app.out.callback_data("Publish").split(":")[1])
    await app.press(f"pb:{pid}")
    await app.press(f"pby:{pid}")


def test_a_post_published_by_hand_deletes_the_notice(tmp_path):
    async def go():
        app = await flows_app(tmp_path)
        k = await put_notice(app)
        await new_post_by_hand(app)
        assert "Published" in app.out.last_text
        assert app.tg.delete_requests == [[k]] and k not in app.tg.msgs
        assert await app.db.get_setting("notice:1") is None and (1, k) not in app.ctx.sync_ignore
        await app.db.close()

    run(go())


def test_a_draft_that_is_not_published_leaves_the_notice(tmp_path):
    async def go():
        app = await flows_app(tmp_path)
        k = await put_notice(app)
        await app.text("/new")
        await app.text("Hello")
        await app.text("Get it - https://t.me/bot?start=1")
        assert k in app.tg.msgs and app.tg.delete_requests == [] and await app.db.get_setting("notice:1") == {"ids": [k]}
        await app.db.close()

    run(go())


def test_a_post_by_hand_is_published_even_when_the_notice_will_not_go(tmp_path):
    async def go():
        app = await flows_app(tmp_path)
        k = await put_notice(app)
        app.tg.undeletable.add(k)
        await new_post_by_hand(app)
        assert "Published" in app.out.last_text and "NOT published" not in app.out.last_text
        assert k in app.tg.msgs and await app.db.get_setting("notice:1") == {"ids": [k]}
        await app.db.close()

    run(go())


def test_an_autopost_series_deletes_the_notice(tmp_path):
    async def go():
        app = await flows_app(tmp_path)
        k = await put_notice(app)
        await app.text("/autopost 114 20")
        assert app.tg.delete_requests == []  # asking which channel is not posting yet
        await app.press(app.out.callback_data("Anime Channel"))
        assert len([e for e in app.tg.sent if e[0] == "text" and e[1].channel_id == 1]) == 6
        assert app.tg.delete_requests == [[k]] and k not in app.tg.msgs and await app.db.get_setting("notice:1") is None
        await app.db.close()

    run(go())
