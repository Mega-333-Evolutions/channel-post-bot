"""Posting a series in batches, and asking the File Share Bot for the link of a post of the Database Channel."""
import asyncio
import re

from telethon import errors

from app.dbpublish import parse_batch_notice

from .test_dbpublish import (
    BLACKM, COMM, DBM, FILE_LINK, SHARE, Comm, file_post, handle, make_app, notice, run, share_markup,
)

FSB = 8111111111
LINK = "https://t.me/filestore_bot?start={}".format


def batch_request(*rows, channel=BLACKM, ref="9-abc.1", part="1/1"):
    return "\n".join(["Publish the batches", f"Channel: {channel}", f"Ref: {ref}", f"Part: {part}", *rows])


def posts(app):
    """(text, button name, link) of the posts the bot sent to channels."""
    found = []
    for _kind, peer, text, kw in app.tg.sent:
        if isinstance(peer, int):  # a message of the communication chat
            continue
        button = kw["buttons"].rows[0].buttons[0]
        found.append((text, button.text, button.type.url))
    return found


def asked(app):
    """The "Get the file link" questions written in the communication chat."""
    return [text for _kind, peer, text, _kw in app.tg.sent if peer == COMM and text.startswith("Get the file link")]


def ref_of(text):
    return re.search(r"(?m)^Ref: (\S+)$", text).group(1)


def test_a_batch_request_is_read_and_other_messages_are_not():
    text = batch_request("Batch: 01-20 https://t.me/x?start=a", "Batch: S2 05 https://t.me/x?start=b", "Batch: oops")
    n = parse_batch_notice(text)
    assert n.channel == BLACKM and n.ref == "9-abc.1" and n.unreadable == 1
    assert [(b.season, b.first, b.last, b.link) for b in n.batches] == [
        (None, 1, 20, "https://t.me/x?start=a"), (2, 5, 5, "https://t.me/x?start=b")]
    assert parse_batch_notice("Make batch links\nRef: x\n1: 10-20") is None
    assert parse_batch_notice("File uploaded to the Database Channel") is None


def test_each_batch_gets_its_post(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        rows = [f"Batch: 01-20 {LINK('a')}", f"Batch: 21-40 {LINK('b')}", f"Batch: 41 {LINK('c')}"]
        ev = await handle(app, batch_request(*rows))
        received, done = ev.replies
        assert "Message received - publishing 3 posts" in received and "Ref: 9-abc.1" in received
        assert "Batch posts published" in done and "Posted: 3 of 3" in done and "Ref: 9-abc.1" in done
        assert "First: https://t.me/blackclover/" in done
        assert posts(app) == [
            ("Episodes 01 to 20\n\nClick the button below to download 👇", "Download Episodes 01 to 20", LINK("a")),
            ("Episodes 21 to 40\n\nClick the button below to download 👇", "Download Episodes 21 to 40", LINK("b")),
            ("Episode 41\n\nClick the button below to download 👇", "Download Episode 41", LINK("c")),
        ]
        saved = [p for p in [await app.db.find_by_message(2, mid) for mid in range(100, 120)] if p is not None]  # in My posts
        assert len(saved) == 3 and all(p.source == "bot" and not p.created_by and p.status == "sent" for p in saved)

    run(go())


def test_the_season_is_in_the_title_when_there_are_several(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await handle(app, batch_request(f"Batch: S2 01-20 {LINK('a')}"))
        assert posts(app)[0][:2] == ("Season 2 Episodes 01 to 20\n\nClick the button below to download 👇", "Download Season 2 Episodes 01 to 20")

    run(go())


def test_a_request_sent_again_posts_only_what_is_missing(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        real = app.tg.send_message
        refused = []

        async def refuse_the_second(peer, message="", **kw):
            if not isinstance(peer, int) and "21 to 40" in message and not refused:
                refused.append(1)
                raise errors.ChatWriteForbiddenError(None)
            return await real(peer, message, **kw)

        app.tg.send_message = refuse_the_second
        rows = [f"Batch: 01-20 {LINK('a')}", f"Batch: 21-40 {LINK('b')}"]
        ev = await handle(app, batch_request(*rows), mid=1)
        assert "Publication failed: Telegram would not let the bot post" in ev.replies[-1] and "Posted: 1 of 2" in ev.replies[-1]
        ev = await handle(app, batch_request(*rows), mid=2)
        assert "Posted: 2 of 2" in ev.replies[-1] and "1 of the posts were there already" in ev.replies[-1]
        assert [p[1] for p in posts(app)] == ["Download Episodes 01 to 20", "Download Episodes 21 to 40"]

    run(go())


def test_a_batch_request_that_cannot_be_used_posts_nothing(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        ev = await handle(app, batch_request("Batch: nonsense"), mid=1)
        assert "Publication failed" in ev.replies[-1]
        ev = await handle(app, batch_request(f"Batch: 01 {LINK('a')}", channel=DBM), mid=2)
        assert "Database Channel itself" in ev.replies[-1]
        ev = await handle(app, batch_request(f"Batch: 01 {LINK('a')}", channel=-1000000000555), mid=3)
        assert "not connected" in ev.replies[-1]
        assert not posts(app)

    run(go())


# ------------------------------------------------------------------ the File Share Bot's link
async def answering(app, text_of, *, sender=FSB, wait=5.0):
    """Answer the next "Get the file link" question with ``text_of(ref)``."""
    app.ctx.publisher.file_store_wait = wait
    real = app.tg.send_message

    async def send_message(peer, message="", **kw):
        sent = await real(peer, message, **kw)
        if peer == COMM and message.startswith("Get the file link"):
            reply = Comm(text_of(ref_of(message)), sender=sender)
            asyncio.get_running_loop().call_soon(app.ctx.publisher.file_store_answer, reply)
        return sent

    app.tg.send_message = send_message


def ready(url):
    return lambda ref: f"🔗 File link ready\nURL: {url}\nPost: 1\nRef: {ref}"


def test_the_file_share_bot_is_asked_when_there_is_no_button(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        post = file_post(app, buttons=False)
        await answering(app, ready(LINK("store")))
        ev = await handle(app, notice(post=post.id))
        assert "Post published successfully" in ev.replies[-1], ev.replies
        (question,) = asked(app)
        assert f"Channel: {DBM}" in question and f"Post: {post.id}" in question
        assert posts(app)[-1][2] == LINK("store")

    run(go())


def test_a_post_with_a_share_url_button_is_not_asked_about(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        post = file_post(app)
        app.ctx.publisher.file_store_wait = 5.0
        await handle(app, notice(post=post.id))
        assert not asked(app) and posts(app)[-1][2] == FILE_LINK

    run(go())


def test_the_file_share_bot_saying_no_fails_the_publication(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        post = file_post(app, buttons=False)
        await answering(app, lambda ref: f"❌ File link failed: my Database Channel is -100123\nRef: {ref}")
        ev = await handle(app, notice(post=post.id))
        assert "Publication failed: The File Share Bot could not make the link: my Database Channel is -100123" in ev.replies[-1]
        assert not posts(app)

    run(go())


def test_only_the_file_share_bot_is_believed(tmp_path):
    async def go():
        app = await make_app(tmp_path, file_share_bot_id=FSB)
        post = file_post(app, buttons=False)
        await answering(app, ready(LINK("fake")), sender=12345, wait=0.05)

        async def button_shows_up(peer, ids=None):
            if app.clock.t >= 5:
                post.reply_markup = share_markup(SHARE)
            return await read(peer, ids=ids)

        read, app.tg.get_messages = app.tg.get_messages, button_shows_up
        ev = await handle(app, notice(post=post.id))
        assert "Post published successfully" in ev.replies[-1], ev.replies
        assert posts(app)[-1][2] == FILE_LINK  # the button's, not the stranger's

    run(go())


def test_without_an_answer_the_button_is_waited_for(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        post = file_post(app, buttons=False)
        app.ctx.publisher.file_store_wait = 0.05
        ev = await handle(app, notice(post=post.id))
        assert len(asked(app)) == 1
        assert "Publication failed: No 🔁 Share URL button" in ev.replies[-1] and "the File Share Bot did not answer" in ev.replies[-1]
        assert not app.ctx.publisher._asked

    run(go())


def test_the_share_url_question_of_the_autorename_bot_is_answered_from_the_file_share_bot(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        post = file_post(app, buttons=False)
        await answering(app, ready(LINK("store")))
        ev = await handle(app, f"Get the Share URL\nPost: {post.id}\nRef: q1")
        assert "Share URL ready" in ev.replies[-1] and f"URL: {LINK('store')}" in ev.replies[-1]

    run(go())
