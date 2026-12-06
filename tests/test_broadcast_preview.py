"""/broadcast and the link preview: a text message shows the preview of its link (like any Telegram message), the owner can turn it off."""
import asyncio
from types import SimpleNamespace

from telethon import errors, functions, types

from .fakes import photo_media, rpc
from .harness import norm
from .test_broadcast import make_app, posted
from .test_markup_flows import msg

LINK = "Watch this https://example.com/trailer"


def run(coro):
    return asyncio.run(coro)


def to_person(app):
    """What the bot sent to a person (the preview of the broadcast)."""
    return [e for e in app.tg.sent if not isinstance(e[1], types.InputPeerChannel)]


def preview_edits(app):
    """The messages.editMessage requests the link preview button made."""
    return [e[2] for e in app.tg.edits if e[0] == "raw" and isinstance(e[2], functions.messages.EditMessageRequest)]


async def to_confirm(app, text=LINK, message=None, command="/broadcast 1h"):
    await app.text(command)
    await app.text(text, message=message)
    await app.press(app.out.callback_data("No buttons"))


def has_toggle(app):
    return any("Link preview" in (b or "") for row in app.out.last_buttons() for b in row)


def test_a_text_broadcast_has_the_link_preview_on_in_the_preview_and_in_every_channel(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await to_confirm(app)
        assert "Link preview: on" in str(app.out.last_buttons())
        (shown,) = to_person(app)
        assert shown[2] == LINK and shown[3]["link_preview"] is True  # the owner sees it as it will be
        await app.press(app.out.callback_data("Send to all channels"))
        sent = posted(app)
        assert len(sent) == 2 and all(e[3]["link_preview"] is True for e in sent)
        for cid in (1, 2):  # My posts knows it too, so a later edit of the post keeps the preview
            (p,) = await app.db.sent_posts(cid)
            assert p.link_preview is True and p.text == LINK
        await app.db.close()

    run(go())


def test_the_button_turns_it_off_and_on_again_and_the_preview_message_changes_with_it(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await to_confirm(app)
        toggle = app.out.callback_data("Link preview")
        await app.press(toggle)
        assert "Link preview: off" in str(app.out.last_buttons())
        (off,) = preview_edits(app)
        assert off.no_webpage is True and off.message == LINK  # the same text, without its preview
        assert isinstance(off.peer, types.InputPeerUser)
        await app.press(app.out.callback_data("Link preview"))
        assert "Link preview: on" in str(app.out.last_buttons())
        on = preview_edits(app)[-1]
        assert on.no_webpage is False and on.id == off.id  # always the message the owner is looking at
        # the other buttons are still there, and still work
        assert [b for row in app.out.last_buttons() for b in row if b] == ["📣 Send to all channels", "🔗 Link preview: on", "✖️ Cancel"]
        await app.db.close()

    run(go())


def test_switched_off_it_goes_out_without_a_preview_and_is_saved_that_way(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await to_confirm(app)
        await app.press(app.out.callback_data("Link preview"))
        await app.press(app.out.callback_data("Send to all channels"))
        sent = posted(app)
        assert len(sent) == 2 and all(e[3]["link_preview"] is False for e in sent)
        for cid in (1, 2):
            (p,) = await app.db.sent_posts(cid)
            assert p.link_preview is False
        assert "Broadcast sent to 2 of 2" in norm(app.out.last_text)
        await app.db.close()

    run(go())


def test_the_buttons_of_the_message_stay_on_the_preview_when_the_link_preview_changes(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await app.text("/broadcast")
        await app.text(LINK)
        await app.text("Join - https://t.me/animech")
        await app.press(app.out.callback_data("Link preview"))
        (edit,) = preview_edits(app)
        assert [b.text for b in edit.reply_markup.rows[0].buttons] == ["Join"]  # otherwise Telegram would take the keyboard away
        await app.db.close()

    run(go())


def test_a_photo_and_a_rich_message_have_no_link_preview_to_choose(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        photo = SimpleNamespace(raw_text="New poster https://example.com", entities=[], media=photo_media(5), grouped_id=None, forward=None)
        await to_confirm(app, "New poster https://example.com", message=photo)
        assert not has_toggle(app)
        await app.press(app.out.callback_data("Send to all channels"))
        assert all(e[0] == "file" and "link_preview" not in e[3] for e in posted(app))
        (p,) = await app.db.sent_posts(1)
        assert p.link_preview is False

        text = "# Maintenance\n\n- tonight 22:00\n- [ ] backups"
        await to_confirm(app, text, message=msg(text))
        assert not has_toggle(app)
        assert "Cancel" in str(app.out.last_buttons())
        await app.db.close()

    run(go())


def test_a_press_that_is_not_the_owners_or_is_too_late_is_refused_and_changes_nothing(tmp_path):
    async def go():
        app = await make_app(tmp_path, admins=frozenset({7}))
        await to_confirm(app)
        toggle = app.out.callback_data("Link preview")
        app.uid = 7
        await app.press(toggle)
        assert "Only the bot owner" in app.out.last_text and preview_edits(app) == []
        app.uid = 1
        await app.press(toggle.replace("brl:", "brc:"))  # sent: the draft is gone
        assert len(posted(app)) == 2
        await app.press(toggle)
        assert "expired" in app.out.last_text and preview_edits(app) == []
        await app.press("brl:nosuchtoken")
        assert "expired" in app.out.last_text
        await app.db.close()

    run(go())


def test_the_button_of_a_message_that_has_no_link_preview_does_nothing(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        photo = SimpleNamespace(raw_text="New poster", entities=[], media=photo_media(5), grouped_id=None, forward=None)
        await to_confirm(app, "New poster", message=photo)
        send = app.out.callback_data("Send to all channels")
        await app.press(send.replace("brc:", "brl:"))  # a button that was never shown, pressed by hand
        assert "expired" in app.out.last_text and preview_edits(app) == []
        await app.press(send)  # the draft itself is still there
        assert len(posted(app)) == 2
        await app.db.close()

    run(go())


def test_a_preview_message_that_cannot_be_changed_is_explained_and_the_state_is_kept(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await to_confirm(app)
        app.tg.fail["EditMessageRequest"] = rpc("MessageIdInvalidError")
        toggle = app.out.callback_data("Link preview")
        await app.press(toggle)
        assert app.out.last_text.startswith("❌")
        app.tg.fail.pop("EditMessageRequest")
        await app.press(toggle.replace("brl:", "brc:"))
        assert all(e[3]["link_preview"] is True for e in posted(app))  # nothing was switched: it goes out as previewed
        await app.db.close()

    run(go())


def test_an_edit_telegram_calls_not_modified_is_no_error(tmp_path):
    async def go():
        app = await make_app(tmp_path)
        await to_confirm(app)
        app.tg.fail["EditMessageRequest"] = errors.MessageNotModifiedError(request=None)
        await app.press(app.out.callback_data("Link preview"))
        assert "Link preview: off" in str(app.out.last_buttons())  # the preview already was how it should be
        await app.db.close()

    run(go())
