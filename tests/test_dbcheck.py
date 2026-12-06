"""The autorename bot asks "is this episode already uploaded?" in the communication chat: this bot answers from what the channel
shows (banners give the season), without publishing or changing anything."""
import asyncio

import pytest

from app import dbpublish, episodes
from app.dbpublish import (
    CheckNotice,
    parse_check_notice,
    parse_delete_notice,
    parse_link_notice,
    parse_notice,
    parse_replace_notice,
)

from .fakes import markup, rpc, url_btn
from .test_dbdelete import removal
from .test_dbpublish import BLACK, BLACKM, DBM, file_post, handle, notice, run
from .test_dbreplace import replacement
from .test_episodes import banner, black_clover, episode, link_of, make_series

NAME = "[S02E08] Black Clover [1080p].mkv"


def check(*, channel=BLACKM, title="Black Clover", season="2", episode="08", file=NAME, ref="c1"):
    """What the autorename bot writes before it offers to upload an episode again."""
    lines = ["Check if the episode is already uploaded"]
    for label, value in (("Channel", channel), ("Title", title), ("Season", season), ("Episode", episode), ("File", file), ("Ref", ref)):
        if value is not None:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


RECEIVED = "📥 Message received - looking for the episode in the channel…\nRef: c1"


def found_text(mid, *, season=2, ep="08", banner_name="Black Clover Season 2", label=None, url=None, note=None, file=NAME):
    label = label or f"Download Episode {ep}"
    lines = [
        "🔎 Episode check finished",
        "Found: yes",
        "Channel: Black Clover English",
        f"Season: {season}",
        f"Banner: {banner_name}",
        f"Episode: {ep}",
        f"Message: {mid}",
        f"Post: https://t.me/blackclover/{mid}",
        f"Button: {label} → {url or link_of(season, int(ep))}",
    ]
    if note:
        lines.append(f"Note: {note}")
    return "\n".join([*lines, f"File: {file}", "Ref: c1"])


def missing_text(*, season=2, ep="08", note=None, file=NAME):
    lines = ["🔎 Episode check finished", "Found: no", "Channel: Black Clover English", f"Season: {season}", f"Episode: {ep}"]
    if note:
        lines.append(f"Note: {note}")
    return "\n".join([*lines, f"File: {file}", "Ref: c1"])


# ------------------------------------------------------------------------------------------------ the message
def test_the_check_is_read_line_by_line():
    n = parse_check_notice(check())
    assert n == CheckNotice(
        channel=BLACKM, channel_raw=str(BLACKM), title="Black Clover", season=2, season_raw="2", episode=8, episode_raw="08", file=NAME, ref="c1"
    )
    again = parse_check_notice("  CHECK   if the Episode is ALREADY uploaded\nchannel :-100123\ntitle:  Naruto   Shippuden \nseason:02\nepisode:5\nREF: x")
    assert (again.channel, again.title, again.season, again.episode, again.file, again.ref) == (-100123, "Naruto Shippuden", 2, 5, "", "x")
    bare = parse_check_notice("Check if the episode is already uploaded")
    assert bare == CheckNotice()  # a message with nothing but its first words is still a check - it is answered with why not


def test_it_must_begin_with_the_words():
    for text in (
        "Please check if the episode is already uploaded\nChannel: -100123",
        "Message received\nCheck if the episode is already uploaded",
        "Check if the episode is uploaded",
        "",
        None,
    ):
        assert parse_check_notice(text) is None


@pytest.mark.parametrize(
    "line,season,season_raw",
    [("Season: 2", 2, "2"), ("Season: 02", 2, "02"), ("Season: 0", 0, "0"), ("Season: Final", None, "Final"), ("Season: 2.5", None, "2.5"), ("Season: 1234", None, "1234"), ("", None, "")],
)
def test_the_season_is_a_number_or_none(line, season, season_raw):
    n = parse_check_notice("Check if the episode is already uploaded\n" + line)
    assert (n.season, n.season_raw) == (season, season_raw)


@pytest.mark.parametrize("line,episode", [("Episode: 08", 8), ("Episode: 1147", 1147), ("Episode: 0", 0), ("Episode: 8.5", None), ("Episode: E08", None), ("Episode: 12345", None), ("", None)])
def test_the_episode_is_a_number_or_none(line, episode):
    assert parse_check_notice("Check if the episode is already uploaded\n" + line).episode == episode


def test_a_channel_that_is_no_id_is_kept_as_written():
    n = parse_check_notice(check(channel="Black Clover"))
    assert n.channel is None and n.channel_raw == "Black Clover"


def test_a_check_is_no_other_message_and_no_other_message_is_a_check():
    c = check()
    assert parse_delete_notice(c) is None and parse_link_notice(c) is None and parse_replace_notice(c) is None
    assert parse_notice(c) is None  # (nothing about an upload in it)
    for other in (notice(post=3), removal(message=3), "Get the share URL\nPost: 3", replacement(), "hello", "Message received"):
        assert parse_check_notice(other) is None


# ------------------------------------------------------------------------------------------------ the answers
def test_the_episode_is_found_in_the_section_of_its_season(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        ev = await handle(app, check())
        assert ev.replies == [RECEIVED, found_text(ids[2, 8])]
        assert ev.kw == {"parse_mode": None, "link_preview": False}
        assert app.tg.sent == [] and black.edits == []  # a check only reads
        await app.db.close()

    run(go())


def test_not_posted_yet_is_a_plain_found_no(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        ev = await handle(app, check(episode="11"))
        assert ev.replies == [RECEIVED, missing_text(ep="11")]
        await app.db.close()

    run(go())


def test_season_2_episode_22_is_not_taken_from_season_3(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        black._new("Episode 22\n\nClick the button below to download 👇", None, markup([url_btn("Download Episode 22", link_of(3, 22))]))
        ev = await handle(app, check(episode="22"))
        assert ev.replies[1] == missing_text(ep="22")
        three = await handle(app, check(season="3", episode="22"), mid=2)
        assert "Found: yes" in three.replies[1] and f"→ {link_of(3, 22)}" in three.replies[1] and "Banner: Black Clover Season 3" in three.replies[1]
        await app.db.close()

    run(go())


def test_the_season_is_the_season_line_or_the_titles_own_or_one(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        own = await handle(app, check(title="Black Clover Season 2", season=None), mid=1)
        assert own.replies[1] == found_text(ids[2, 8])
        line_wins = await handle(app, check(title="Black Clover Season 3", season="2"), mid=2)
        assert line_wins.replies[1] == found_text(ids[2, 8])
        none = await handle(app, check(season=None, episode="03"), mid=3)  # no season anywhere: season 1
        assert none.replies[1] == found_text(ids[1, 3], season=1, ep="03", banner_name="Black Clover Season 1")
        await app.db.close()

    run(go())


def test_a_longer_banner_title_still_fits_the_title_of_the_format(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Naruto Shippuden Season 2")
        mid = episode(black, 8, season=2)
        ev = await handle(app, check(title="Naruto", episode="8"))
        assert ev.replies[1] == found_text(mid, ep="8", banner_name="Naruto Shippuden Season 2", label="Download Episode 08")
        await app.db.close()

    run(go())


def test_a_note_is_one_line_after_the_result(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Naruto Classic Season 2")
        banner(black, "Naruto Shippuden Season 2")
        ev = await handle(app, check(title="Naruto"))
        assert ev.replies[1] == missing_text(
            note="Several banners match “Naruto” season 2: Naruto Classic, Naruto Shippuden - I cannot tell which series it is."
        )
        banner(black, "Black Clover Season 2")
        newest = episode(black, 8, season=2, link="https://t.me/x?start=new")
        episode(black, 8, season=2, link="https://t.me/x?start=newer")
        ev = await handle(app, check(), mid=2)
        again = ev.replies[1]
        assert f"Message: {newest + 1}" in again and "→ https://t.me/x?start=newer" in again
        assert f"Note: Episode 08 is in 2 posts of that season; the newest one I can change (message {newest + 1}) is used.\nFile:" in again
        await app.db.close()

    run(go())


def test_a_long_reason_is_cut_short(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)

        async def long(*a, **k):
            raise episodes.Problem("x" * 700)

        monkeypatch.setattr(dbpublish, "find_episode", long)
        ev = await handle(app, check())
        assert ev.replies[1] == f"❌ Check failed: {'x' * 600}\nFile: {NAME}\nRef: c1"
        await app.db.close()

    run(go())


def test_two_notes_are_one_line(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        for n in range(1, 251):  # old posts: below the part of the channel that is read
            episode(black, n % 90 + 1, season=1)
        banner(black, "Naruto Classic Season 2")
        episode(black, 1, season=2)
        banner(black, "Naruto Shippuden Season 2")
        episode(black, 5, season=2)
        monkeypatch.setattr(episodes, "SCAN_IDS", 150)
        ev = await handle(app, check(title="Naruto"))
        both = "Several banners match “Naruto” season 2: Naruto Classic, Naruto Shippuden - I cannot tell which series it is. I only looked at the newest 200 posts of the channel."
        assert ev.replies[1] == missing_text(note=both)
        await app.db.close()

    run(go())


def test_the_file_line_is_echoed_only_when_the_message_has_one(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        ev = await handle(app, check(file=None))
        assert ev.replies[1] == found_text(ids[2, 8]).replace(f"File: {NAME}\n", "")
        miss = await handle(app, check(file=None, episode="11"), mid=2)
        assert miss.replies[1] == missing_text(ep="11").replace(f"File: {NAME}\n", "")
        bad = await handle(app, check(file=None, channel=None), mid=3)
        assert bad.replies[1] == "❌ Check failed: The message does not say which channel the episode is in: it has no “Channel:” line.\nRef: c1"
        await app.db.close()

    run(go())


def test_the_name_of_the_button_is_one_line_in_the_answer(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        mid = black._new("Episode 08", None, markup([url_btn("Download\n  Episode   08", "https://t.me/x?start=1")])).id
        ev = await handle(app, check())
        assert ev.replies[1] == found_text(mid, label="Download Episode 08", url="https://t.me/x?start=1")
        await app.db.close()

    run(go())


def test_the_answers_use_the_words_the_autorename_bot_looks_for(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        ev = await handle(app, check())
        assert "message received" in ev.replies[0].lower() and "episode check finished" in ev.replies[1].lower()
        bad = await handle(app, check(channel=None), mid=2)
        assert "message received" in bad.replies[0].lower() and "check failed:" in bad.replies[1].lower()
        for r in (*ev.replies, *bad.replies):
            assert r.endswith("Ref: c1")
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------------------------------ why not
@pytest.mark.parametrize(
    "kw,reason",
    [
        ({"channel": None}, "The message does not say which channel the episode is in: it has no “Channel:” line."),
        ({"channel": "Black Clover"}, "The message names “Black Clover” as the channel, which is not a channel id (like -1001234567890)."),
        ({"channel": -1009999999999}, "The channel -1009999999999 is not connected to this bot (/channels lists the connected ones, /addchannel adds one), so I cannot look there."),
        ({"channel": DBM}, "The channel in the message is the Database Channel itself - the episode is posted in the channel of the series, look there."),
        ({"episode": None}, "The message has no usable “Episode:” line: it has to be a number."),
        ({"episode": "8.5"}, "The message has no usable “Episode:” line (it says “8.5”): it has to be a number."),
        ({"season": "Final"}, "The “Season:” line of the message (“Final”) is not a number."),
    ],
)
def test_a_check_that_cannot_be_made_says_why(tmp_path, kw, reason):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        ev = await handle(app, check(**kw))
        assert ev.replies == [RECEIVED, f"❌ Check failed: {reason}\nFile: {NAME}\nRef: c1"]
        assert app.tg.sent == [] and black.edits == []
        await app.db.close()

    run(go())


def test_a_check_without_a_title_has_nothing_to_look_for_but_is_no_failure(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        ev = await handle(app, check(title=None))
        assert ev.replies[1] == missing_text(note="The message has no title to look for.")
        await app.db.close()

    run(go())


def test_a_channel_the_bot_cannot_read_is_reported_with_telegrams_reason(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        black.fail["GetMessagesRequest"] = rpc("ChannelPrivateError")
        ev = await handle(app, check())
        assert ev.replies[1] == (
            "❌ Check failed: Telegram would not let the bot read the channel: Telegram refused (ChannelPrivateError). "
            f"The bot can't access that channel any more (removed or banned?).\nFile: {NAME}\nRef: c1"
        )
        await app.db.close()

    run(go())


def test_an_empty_channel_is_reported_not_guessed(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ev = await handle(app, check())
        assert ev.replies[1].startswith("❌ Check failed: I could not find out where the newest post of the channel is.")
        await app.db.close()

    run(go())


def test_something_unexpected_is_an_answer_not_a_traceback(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)

        async def boom(*a, **k):
            raise RuntimeError("boom")

        monkeypatch.setattr(dbpublish, "find_episode", boom)
        ev = await handle(app, check())
        assert ev.replies[1] == f"❌ Check failed: something went wrong inside the bot (RuntimeError: boom)\nFile: {NAME}\nRef: c1"
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------------------------------ how it is handled
def test_a_check_is_answered_even_while_a_post_is_being_published(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        async with app.ctx.publisher.lock:  # a publication (or a replacement) is under way
            ev = await asyncio.wait_for(handle(app, check()), 10)
        assert ev.replies == [RECEIVED, found_text(ids[2, 8])]
        await app.db.close()

    run(go())


def test_the_same_check_delivered_twice_is_answered_once(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        first = await handle(app, check(), mid=5)
        again = await handle(app, check(), mid=5)
        assert len(first.replies) == 2 and again.replies == []
        await app.db.close()

    run(go())


def test_a_check_is_never_also_an_upload_notice(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        tricky = check(file="File uploaded to the Database Channel.mkv")  # a file name that holds the words of the other message
        assert parse_notice(tricky) is not None  # (the words of an upload notice are looked for anywhere in a message)
        ev = await handle(app, tricky)
        assert ev.replies[0] == RECEIVED and ev.replies[1].startswith("🔎 Episode check finished")
        assert app.tg.sent == [] and len(black.msgs) == len(ids) and black.edits == []  # nothing was posted or changed
        await app.db.close()

    run(go())


def test_the_old_messages_are_answered_as_before(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        post = file_post(app)
        up = await handle(app, notice(post=post.id), mid=1)
        assert up.replies[0].startswith("📥 Message received - checking the Database Channel") and up.replies[1].startswith("✅ Post published")
        gone = await handle(app, removal(message=999), mid=2)
        assert gone.replies[0].startswith("📥 Message received - deleting the post") and gone.replies[1].startswith("🗑 Post deleted successfully")
        link = await handle(app, f"Get the share URL\nPost: {post.id}\nRef: l1", mid=3)
        assert link.replies[0].startswith("📥 Message received - looking for the Share URL") and link.replies[1].startswith("🔗 Share URL ready")
        await app.db.close()

    run(go())


def test_the_check_names_the_channels_by_their_ids_only(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        ev = await handle(app, check(channel=f"{BLACKM} (Black Clover English)"))
        assert ev.replies[1].startswith("🔎 Episode check finished\nFound: yes")
        ev = await handle(app, check(channel=f"https://t.me/c/{BLACK}/5"), mid=2)
        assert ev.replies[1].startswith("🔎 Episode check finished\nFound: yes")
        await app.db.close()

    run(go())


def test_a_check_of_a_channel_that_is_switched_off_is_refused(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        await app.db.set_channel_active(BLACK, False)
        ev = await handle(app, check())
        assert ev.replies[1].startswith(f"❌ Check failed: The channel {BLACKM} is not connected to this bot")
        await app.db.close()

    run(go())
