"""The autorename bot uploaded the episode again and asks to replace the link of the post that is already in the channel: only the
link of that post's episode button changes (never a new post, never another button); My posts is kept in step."""
import asyncio

import pytest

from app import buttons_sync, dbpublish, replace_engine
from app.dbpublish import ReplaceNotice, parse_check_notice, parse_delete_notice, parse_link_notice, parse_notice, parse_replace_notice
from app.tgutil import button_url

from .fakes import cb_btn, markup, rpc, url_btn
from .test_dbdelete import removal
from .test_dbpublish import BLACKM, DBM, FILE_LINK, FakeReader, FakeUserbot, file_post, handle, notice, run
from .test_episodes import black_clover, banner, episode, link_of, make_series

NAME = "[S02E08] Black Clover [1080p].mkv"
SAME_TITLE = "Episode 08\n\nClick the button below to download 👇"


def replacement(*, channel=BLACKM, message=None, episode="08", post=None, file=NAME, ref="r1"):
    """What the autorename bot writes after "yes, replace it" - once the new file is in the Database Channel."""
    lines = ["Replace the link of the published post"]
    for label, value in (("Channel", channel), ("Message", message), ("Episode", episode), ("File", file), ("Post", post), ("Ref", ref)):
        if value is not None:
            lines.append(f"{label}: {value}")
    return "\n".join(lines)


RECEIVED = "📥 Message received - replacing the link…\nRef: r1"


@pytest.fixture(autouse=True)
def no_settling_pause(monkeypatch):
    """Checking that the buttons show takes a short pause after each edit: not in the tests."""
    real = buttons_sync.ensure_markup

    async def quick(client, peer, message_id, markup_, *, pause=0.0):
        return await real(client, peer, message_id, markup_, pause=0)

    monkeypatch.setattr(dbpublish, "ensure_markup", quick)


def links(msg):
    return [button_url(b) for r in msg.reply_markup.rows for b in r.buttons]


def updated_text(mid, *, label="Download Episode 08", ep="08", notes=(), file=NAME):
    lines = [
        "🔄 Post updated successfully",
        "Channel: Black Clover English",
        f"Post: https://t.me/blackclover/{mid}",
        f"Message: {mid}",
        f"Button: {label} → {FILE_LINK}",
        f"Episode: {ep}",
        *[f"ℹ️ {n}" for n in notes],
        f"File: {file}",
        "Ref: r1",
    ]
    return "\n".join(lines)


def failed_text(reason, file=NAME):
    return f"❌ Replacement failed: {reason}\nFile: {file}\nRef: r1"


# ------------------------------------------------------------------------------------------------ the message
def test_the_replacement_is_read_line_by_line():
    n = parse_replace_notice(replacement(message=567, post=1234))
    assert n == ReplaceNotice(channel=BLACKM, channel_raw=str(BLACKM), message_id=567, episode=8, episode_raw="08", post_id=1234, file=NAME, ref="r1")
    again = parse_replace_notice("  REPLACE   the link of the Published post\nchannel :-100123\nmessage:5\nepisode:7\npost: 9\nREF: x")
    assert (again.channel, again.message_id, again.episode, again.post_id, again.file, again.ref) == (-100123, 5, 7, 9, "", "x")
    assert parse_replace_notice("Replace the link of the published post") == ReplaceNotice()


def test_it_must_begin_with_the_words_and_is_nothing_else():
    for text in ("Please replace the link of the published post\nMessage: 5", "Message received\nReplace the link of the published post", "", None):
        assert parse_replace_notice(text) is None
    r = replacement(message=5, post=6)
    assert parse_notice(r) is None and parse_delete_notice(r) is None and parse_link_notice(r) is None and parse_check_notice(r) is None
    for other in (notice(post=3), removal(message=3), "Get the share URL\nPost: 3", "Check if the episode is already uploaded\nEpisode: 8"):
        assert parse_replace_notice(other) is None


@pytest.mark.parametrize("line,value", [("Message: 567", 567), ("Message: abc", None), ("Message: 12 34", None), ("Message: -5", None), ("Message: " + "1" * 13, None), ("", None)])
def test_a_message_id_that_is_no_number_is_none(line, value):
    assert parse_replace_notice("Replace the link of the published post\n" + line).message_id == value


@pytest.mark.parametrize("line,value", [("Post: 1234", 1234), ("Post: abc", None), ("Post: 12 34", None), ("Post: -5", None), ("Post: " + "1" * 13, None), ("", None)])
def test_a_post_id_that_is_no_number_is_none(line, value):
    assert parse_replace_notice("Replace the link of the published post\n" + line).post_id == value


# ------------------------------------------------------------------------------------------------ the replacement
def test_the_link_of_the_episode_button_becomes_the_link_of_the_new_file(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        mid = ids[2, 8]
        new_file = file_post(app)
        ev = await handle(app, replacement(message=mid, post=new_file.id))
        assert ev.replies == [RECEIVED, updated_text(mid)]
        assert ev.kw == {"parse_mode": None, "link_preview": False}
        live = black.msgs[mid]
        assert links(live) == [FILE_LINK] and live.message == SAME_TITLE  # only the link: the text and the name of the button stay
        assert live.reply_markup.rows[0].buttons[0].text == "Download Episode 08"
        assert len(black.edits) == 1 and len(black.msgs) == len(ids) and app.tg.sent == []  # one edit, no new post anywhere
        for key, other in ids.items():  # no other post was touched
            if key != (2, 8) and isinstance(key, tuple):
                assert links(black.msgs[other]) == [link_of(*key)]
        await app.db.close()

    run(go())


def test_my_posts_keeps_the_new_link(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        mid = ids[2, 8]
        await app.db.create_post(
            channel_id=2, message_id=mid, status="sent", source="bot", text=SAME_TITLE, entities=[],
            buttons=[[{"t": "Download Episode 08", "u": link_of(2, 8)}]],
        )
        await handle(app, replacement(message=mid, post=file_post(app).id))
        saved = await app.db.find_by_message(2, mid)
        assert saved.buttons == [[{"t": "Download Episode 08", "u": FILE_LINK}]] and saved.text == SAME_TITLE
        await app.db.close()

    run(go())


def test_a_post_that_my_posts_does_not_know_is_changed_all_the_same(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1].startswith("🔄 Post updated successfully")
        assert await app.db.find_by_message(2, ids[2, 8]) is None
        await app.db.close()

    run(go())


def test_only_the_button_of_the_episode_changes(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        mid = black._new(
            SAME_TITLE, None,
            markup([url_btn("Join channel", "https://t.me/join"), url_btn("Download Episode 08", "https://t.me/old")], [url_btn("Help", "https://t.me/help"), cb_btn("Menu", "m")]),
        ).id
        ev = await handle(app, replacement(message=mid, post=file_post(app).id))
        assert ev.replies[1] == updated_text(mid)
        rows = black.msgs[mid].reply_markup.rows
        assert [[(b.text, button_url(b)) for b in r.buttons] for r in rows] == [
            [("Join channel", "https://t.me/join"), ("Download Episode 08", FILE_LINK)],
            [("Help", "https://t.me/help"), ("Menu", None)],
        ]
        await app.db.close()

    run(go())


def test_a_post_that_already_has_the_link_is_left_alone_and_says_so(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        mid = episode(black, 8, link=FILE_LINK)
        ev = await handle(app, replacement(message=mid, post=file_post(app).id))
        assert ev.replies[1] == updated_text(mid, notes=["The post already had this link."])
        assert black.edits == []
        await app.db.close()

    run(go())


def test_the_new_link_is_waited_for_like_when_publishing_and_the_userbot_may_read_it(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        hidden = file_post(app, buttons=False)  # the bot does not see the button of this post ...
        seen = file_post(app)  # ... but the userbot does
        app.ctx.userbot = FakeUserbot(FakeReader(app.clock, {hidden.id: seen}))
        ev = await handle(app, replacement(message=ids[2, 8], post=hidden.id))
        assert ev.replies[1] == updated_text(ids[2, 8], notes=["The Share URL button was read through the userbot."])
        assert links(black.msgs[ids[2, 8]]) == [FILE_LINK]
        await app.db.close()

    run(go())


def test_the_file_line_is_echoed_only_when_the_message_has_one(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id, file=None))
        assert ev.replies[1] == updated_text(ids[2, 8]).replace(f"File: {NAME}\n", "")
        bad = await handle(app, replacement(message=None, post=1, file=None), mid=2)
        assert bad.replies[1] == "❌ Replacement failed: The message does not say which post to change: it has no “Message:” line.\nRef: r1"
        await app.db.close()

    run(go())


def test_the_name_of_the_button_is_one_line_in_the_answer(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        mid = black._new(SAME_TITLE, None, markup([url_btn("Download\n  Episode   08", "https://t.me/old")])).id
        ev = await handle(app, replacement(message=mid, post=file_post(app).id))
        assert ev.replies[1] == updated_text(mid)
        await app.db.close()

    run(go())


def test_the_answer_of_the_check_is_what_the_replacement_needs(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        checked = await handle(app, "\n".join(["Check if the episode is already uploaded", f"Channel: {BLACKM}", "Title: Black Clover", "Season: 2", "Episode: 08", "Ref: c1"]), mid=1)
        answer = checked.replies[1]
        message = int(next(line for line in answer.splitlines() if line.startswith("Message: ")).split(": ")[1])
        assert message == ids[2, 8]
        done = await handle(app, replacement(message=message, post=file_post(app).id), mid=2)
        assert done.replies[1] == updated_text(message)
        again = await handle(app, "\n".join(["Check if the episode is already uploaded", f"Channel: {BLACKM}", "Title: Black Clover", "Season: 2", "Episode: 08", "Ref: c2"]), mid=3)
        assert f"Button: Download Episode 08 → {FILE_LINK}" in again.replies[1]  # the next check sees the new link
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------------------------------ why not
def test_a_post_that_shows_another_episode_is_not_changed(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        ev = await handle(app, replacement(message=ids[2, 8], episode="09", post=file_post(app).id))
        assert ev.replies[1] == failed_text(f"Message {ids[2, 8]} of “Black Clover English” does not show episode 09 (any more), so I did not change it.")
        assert black.edits == [] and links(black.msgs[ids[2, 8]]) == [link_of(2, 8)]
        await app.db.close()

    run(go())


def test_a_post_without_any_link_button_is_not_changed(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        plain = black._new("Episode 08 is out", None, None).id
        ev = await handle(app, replacement(message=plain, post=file_post(app).id))
        assert ev.replies[1] == failed_text(f"Message {plain} of “Black Clover English” does not show episode 08 (any more), so I did not change it.")
        await app.db.close()

    run(go())


def test_a_post_whose_button_is_not_clear_is_not_changed(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        mid = black._new("Episode 08", None, markup([url_btn("720p", "https://a"), url_btn("1080p", "https://b")])).id
        ev = await handle(app, replacement(message=mid, post=file_post(app).id))
        assert ev.replies[1] == failed_text(f"Message {mid} of “Black Clover English” has no link button that is clearly the one of episode 08, so I did not change it.")
        assert black.edits == []
        await app.db.close()

    run(go())


def test_a_post_that_is_gone_is_reported(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black.msgs.pop(ids[2, 8])
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text(f"Message {ids[2, 8]} of “Black Clover English” is not in the channel any more, so there is nothing to change.")
        await app.db.close()

    run(go())


def test_a_post_that_disappears_between_reading_and_editing_is_reported(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)

        async def gone(*a, **k):
            raise LookupError("gone")

        monkeypatch.setattr(dbpublish, "ensure_markup", gone)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text(f"Message {ids[2, 8]} of “Black Clover English” is not in the channel any more, so there is nothing to change.")
        await app.db.close()

    run(go())


def test_a_telegram_that_keeps_failing_is_reported_as_it_says(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)

        async def stuck(*a, **k):
            raise replace_engine.TelegramStuck("Telegram is not answering")

        monkeypatch.setattr(dbpublish, "ensure_markup", stuck)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text("Telegram is not answering")
        await app.db.close()

    run(go())


def test_a_channel_the_bot_cannot_read_any_more_is_reported_with_the_reason(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black.fail["GetMessagesRequest"] = rpc("ChannelPrivateError")
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text(
            "I could not look at the post in “Black Clover English”: Telegram refused (ChannelPrivateError). The bot can't access that channel any more (removed or banned?)."
        )
        await app.db.close()

    run(go())


def test_a_telegram_that_will_not_show_the_post_is_reported_as_it_says(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        real = dbpublish.fetch_messages

        async def stuck(client, peer, ids_):
            if getattr(peer, "channel_id", None) == black.cid:  # (the Database Channel is read the usual way)
                raise replace_engine.TelegramStuck("Telegram is not answering")
            return await real(client, peer, ids_)

        monkeypatch.setattr(dbpublish, "fetch_messages", stuck)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text("Telegram is not answering")
        await app.db.close()

    run(go())


def test_my_posts_failing_to_save_does_not_spoil_the_replacement(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)

        async def broken(*a, **k):
            raise RuntimeError("database is down")

        monkeypatch.setattr(app.db, "update_post_by_message", broken)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == updated_text(ids[2, 8]) and links(black.msgs[ids[2, 8]]) == [FILE_LINK]
        await app.db.close()

    run(go())


def test_a_post_that_telegram_will_not_let_the_bot_change_says_why(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black.msgs[ids[2, 8]].via_other_bot = True  # its buttons were added by another bot
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1].startswith(failed_text("Telegram refused to change the post in “Black Clover English”: Telegram refused (MessageIdInvalidError). ")[:-len(f"\nFile: {NAME}\nRef: r1")])
        assert "only that bot may change them" in ev.replies[1] and links(black.msgs[ids[2, 8]]) == [link_of(2, 8)]
        black.msgs[ids[2, 8]].via_other_bot = False
        black.msgs[ids[2, 8]].out = False  # somebody else's post, and the bot may not edit those
        black.rights["edit"] = False
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id), mid=2)
        assert "Telegram refused (MessageAuthorRequiredError)" in ev.replies[1] and "Edit messages of others" in ev.replies[1]
        await app.db.close()

    run(go())


def test_buttons_that_do_not_show_after_the_edit_are_reported(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black.drop_all_markup = True  # Telegram accepts the edit but the keyboard never appears
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text("Telegram accepted the change, but the post in “Black Clover English” still shows its old link.")
        await app.db.close()

    run(go())


@pytest.mark.parametrize(
    "kw,reason",
    [
        ({"message": None}, "The message does not say which post to change: it has no “Message:” line."),
        ({"episode": None}, "The message does not say which episode the post is for: it has no usable “Episode:” line."),
        ({"episode": "8.5"}, "The message does not say which episode the post is for: it has no usable “Episode:” line."),
        ({"post": None}, "The message does not say which post of the Database Channel holds the new file: it has no “Post:” line."),
        ({"channel": None}, "The message does not say which channel the episode is in: it has no “Channel:” line."),
        ({"channel": "Black Clover"}, "The message names “Black Clover” as the channel, which is not a channel id (like -1001234567890)."),
        ({"channel": -1009999999999}, "The channel -1009999999999 is not connected to this bot (/channels lists the connected ones, /addchannel adds one), so I cannot change the post there."),
        ({"channel": DBM}, "The channel in the message is the Database Channel itself - the episode is posted in the channel of the series, look there."),
    ],
)
def test_a_replacement_that_cannot_be_made_says_why(tmp_path, kw, reason):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        args = {"message": ids[2, 8], "post": file_post(app).id, **kw}
        ev = await handle(app, replacement(**args))
        assert ev.replies == [RECEIVED, failed_text(reason)]
        assert black.edits == [] and links(black.msgs[ids[2, 8]]) == [link_of(2, 8)]
        await app.db.close()

    run(go())


def test_no_new_link_no_change(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        bare = file_post(app, buttons=False)  # the file store bot never added its Share URL button
        ev = await handle(app, replacement(message=ids[2, 8], post=bare.id))
        assert ev.replies[1].startswith("❌ Replacement failed: No 🔁 Share URL button") and ev.replies[1].endswith(f"File: {NAME}\nRef: r1")
        assert black.edits == [] and links(black.msgs[ids[2, 8]]) == [link_of(2, 8)]
        weird = file_post(app, link="https://t.me/share/url?url=notalink")
        ev = await handle(app, replacement(message=ids[2, 8], post=weird.id), mid=2)
        assert ev.replies[1].startswith("❌ Replacement failed: The 🔁 Share URL button of that post has a link I cannot use: ")
        assert black.edits == []
        await app.db.close()

    run(go())


def test_something_unexpected_is_an_answer_not_a_traceback(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)

        def boom(*a, **k):
            raise RuntimeError("boom")

        monkeypatch.setattr(dbpublish, "relinked", boom)
        ev = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert ev.replies[1] == failed_text("something went wrong inside the bot (RuntimeError: boom)")
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------------------------------ how it is handled
def test_a_replacement_waits_for_the_post_that_is_being_published_like_any_other_post(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        new_file = file_post(app)
        lock = app.ctx.publisher.lock
        async with lock:
            task = asyncio.ensure_future(handle(app, replacement(message=ids[2, 8], post=new_file.id)))
            for _ in range(20):
                await asyncio.sleep(0.01)
            assert not task.done() and black.edits == []  # it was received, and now waits its turn
        ev = await asyncio.wait_for(task, 10)
        assert ev.replies == [RECEIVED, updated_text(ids[2, 8])]
        await app.db.close()

    run(go())


def test_the_same_replacement_delivered_twice_is_done_once(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        new_file = file_post(app)
        first = await handle(app, replacement(message=ids[2, 8], post=new_file.id), mid=5)
        again = await handle(app, replacement(message=ids[2, 8], post=new_file.id), mid=5)
        assert len(first.replies) == 2 and again.replies == [] and len(black.edits) == 1
        await app.db.close()

    run(go())


def test_the_answers_use_the_words_the_autorename_bot_looks_for(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        ok = await handle(app, replacement(message=ids[2, 8], post=file_post(app).id))
        assert "message received" in ok.replies[0].lower() and "post updated successfully" in ok.replies[1].lower()
        bad = await handle(app, replacement(message=None, post=1), mid=2)
        assert "message received" in bad.replies[0].lower() and "replacement failed:" in bad.replies[1].lower()
        await app.db.close()

    run(go())
