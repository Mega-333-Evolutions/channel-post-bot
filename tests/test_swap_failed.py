"""/swap and /handleswap say WHICH posts failed: the channel, a link that opens the post, and Telegram's reason."""
import asyncio
import re
from types import SimpleNamespace

import pytest

from app.handlers.replace import SHOWN_FAILED, failed_lines

from .fakes import FakeChannelClient, make_msg, markup, url_btn
from .harness import App, norm

BAD = "MessageIdInvalidError"


def run(coro):
    return asyncio.run(coro)


def chan(cid=1, title="Anime Channel", username="animech"):
    return SimpleNamespace(id=cid, title=title, username=username)


def link(username, mid):
    return f'<a href="https://t.me/{username}/{mid}">#{mid}</a>'


# ------------------------------------------------------------------------------------ the lines
def test_a_failed_post_is_named_with_its_channel_and_a_link():
    assert failed_lines([(chan(), 27, BAD)]) == [f"  – <b>Anime Channel</b>: {link('animech', 27)} ({BAD})"]


def test_a_private_channel_gets_a_t_me_c_link():
    private = chan(5, "Private Club", None)
    assert failed_lines([(private, 9, BAD)]) == [f'  – <b>Private Club</b>: <a href="https://t.me/c/5/9">#9</a> ({BAD})']


def test_posts_are_grouped_by_channel_and_reason_in_the_order_they_failed():
    a, b = chan(1, "Anime Channel", "animech"), chan(2, "Movie Channel", "moviech")
    failed = [
        (a, 27, BAD),
        (b, 4, BAD),  # another channel in between: the posts of one channel still stay together
        (a, 30, "ChatAdminRequiredError"),
        (a, 31, BAD),
    ]
    assert failed_lines(failed) == [
        f"  – <b>Anime Channel</b>: {link('animech', 27)}, {link('animech', 31)} ({BAD})",
        f"  – <b>Movie Channel</b>: {link('moviech', 4)} ({BAD})",
        f"  – <b>Anime Channel</b>: {link('animech', 30)} (ChatAdminRequiredError)",
    ]


def test_two_channels_with_the_same_title_stay_apart():
    a, b = chan(1, "Anime", "one"), chan(2, "Anime", "two")
    assert failed_lines([(a, 1, BAD), (b, 1, BAD)]) == [
        f"  – <b>Anime</b>: {link('one', 1)} ({BAD})",
        f"  – <b>Anime</b>: {link('two', 1)} ({BAD})",
    ]


def test_a_channel_that_stopped_is_named_without_a_post_number():
    lines = failed_lines([(chan(2, "Movie Channel", "moviech"), 0, "RuntimeError")])
    assert lines == ["  – <b>Movie Channel</b>: stopped by an error (RuntimeError)"]
    assert "#0" not in lines[0] and "href" not in lines[0]


def test_a_channel_that_stopped_and_a_post_that_failed_are_two_lines():
    a, b = chan(1, "Anime Channel", "animech"), chan(2, "Movie Channel", "moviech")
    assert failed_lines([(a, 8, BAD), (b, 0, "TimedOutError")]) == [
        f"  – <b>Anime Channel</b>: {link('animech', 8)} ({BAD})",
        "  – <b>Movie Channel</b>: stopped by an error (TimedOutError)",
    ]


def test_nothing_failed_nothing_to_say():
    assert failed_lines([]) == []


def test_titles_and_reasons_are_escaped_and_a_long_title_is_cut():
    odd = chan(1, "Tom & <Jerry>", "animech")
    assert failed_lines([(odd, 1, "Odd<Error>")]) == [
        f'  – <b>Tom &amp; &lt;Jerry&gt;</b>: {link("animech", 1)} (Odd&lt;Error&gt;)'
    ]
    assert failed_lines([(odd, 0, "Odd<Error>")]) == ["  – <b>Tom &amp; &lt;Jerry&gt;</b>: stopped by an error (Odd&lt;Error&gt;)"]
    assert f"<b>{'X' * 59}…</b>" in failed_lines([(chan(1, "X" * 200), 1, BAD)])[0]
    assert "<b>Two words</b>" in failed_lines([(chan(1, "Two\n  words"), 1, BAD)])[0]


def test_every_post_up_to_the_limit_is_listed():
    lines = failed_lines([(chan(), i, BAD) for i in range(1, SHOWN_FAILED + 1)])
    assert len(lines) == 1 and lines[0].count("<a ") == SHOWN_FAILED
    assert link("animech", SHOWN_FAILED) in lines[0]


def test_only_the_first_posts_are_listed_and_the_rest_are_counted():
    lines = failed_lines([(chan(), i, BAD) for i in range(1, SHOWN_FAILED + 6)])
    assert len(lines) == 2 and lines[0].count("<a ") == SHOWN_FAILED
    assert link("animech", SHOWN_FAILED) in lines[0] and f"#{SHOWN_FAILED + 1}<" not in lines[0]
    assert lines[1] == "  … and 5 more"


def test_the_limit_is_shared_by_all_channels():
    a, b = chan(1, "A", "a"), chan(2, "B", "b")
    failed = [(a, i, BAD) for i in range(1, 21)] + [(b, i, BAD) for i in range(1, 21)]
    lines = failed_lines(failed, shown=25)
    assert [ln.count("<a ") for ln in lines[:2]] == [20, 5]
    assert lines[2] == "  … and 15 more" and len(lines) == 3


def test_a_group_after_the_limit_adds_no_empty_line():
    a, b = chan(1, "A", "a"), chan(2, "B", "b")
    lines = failed_lines([(a, 1, BAD), (a, 2, BAD), (b, 1, BAD)], shown=2)
    assert lines == [f"  – <b>A</b>: {link('a', 1)}, {link('a', 2)} ({BAD})", "  … and 1 more"]


# -------------------------------------------------------------------------------- the whole command
async def world(tmp_path, first, second, **cfg):
    """Channel 1 "Anime Channel" (@animech) and channel 2 "Movie Channel" (@moviech) with these posts."""
    app = App(tmp_path, edit_delay=0, **cfg)
    await app.start()
    await app.db.save_channel(1, 5, "Anime Channel", "animech", 1)
    await app.db.save_channel(2, 6, "Movie Channel", "moviech", 1)
    app.tg.msgs = first
    app.tg._top = app.tg._pts = max(first)
    other = app.tg.add_channel(FakeChannelClient(second, username="moviech", cid=2, title="Movie Channel"))
    return app, other


def with_links(ids):
    return {i: make_msg(i, "Episodes", markup=markup([url_btn("Download", "https://t.me/bro?start=A")]), out=True) for i in ids}


def with_handles(ids):
    return {i: make_msg(i, f"Join @bro {i}", out=True) for i in ids}


def test_the_swap_result_names_the_post_that_failed(tmp_path):
    async def go():
        app, movie = await world(tmp_path, with_links(range(1, 4)), with_links(range(25, 30)))
        movie.msgs[27].via_other_bot = True  # its buttons belong to another bot: only that bot may edit it
        await app.text("/swap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        raw = app.out.last_text
        text = norm(raw)
        assert "Done - @bro → @sis" in text and "edited: 7" in text and "failed: 1" in text
        assert f"<b>Movie Channel</b>: {link('moviech', 27)} ({BAD})" in raw
        assert "#27 MessageIdInvalidError" not in text and "Anime Channel" not in text  # nothing failed there
        assert "Telegram doesn't let this bot edit those posts. Use /repost to post them again with the new links." in text
        assert "Undo this replace" in str(app.out.last_buttons())
        await app.db.close()

    run(go())


def test_the_whole_result_reads_like_this(tmp_path):
    async def go():
        app, movie = await world(tmp_path, with_links(range(1, 4)), with_links(range(25, 30)))
        movie.msgs[27].via_other_bot = True
        await app.text("/swap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        assert norm(app.out.last_text).splitlines() == [
            "✅ Done - @bro → @sis",
            "• edited: 7",
            "• failed: 1",
            f"  – Movie Channel: #27 ({BAD})",
            "  Telegram doesn't let this bot edit those posts. Use /repost to post them again with the new links.",
        ]
        await app.db.close()

    run(go())


def test_the_handleswap_result_names_the_post_that_failed(tmp_path):
    async def go():
        app, movie = await world(tmp_path, with_handles(range(1, 4)), with_handles(range(25, 30)))
        movie.msgs[27].via_other_bot = True
        await app.text("/handleswap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        raw = app.out.last_text
        text = norm(raw)
        assert "Done - username swap @bro → @sis" in text and "edited: 7" in text and "failed: 1" in text
        assert f"<b>Movie Channel</b>: {link('moviech', 27)} ({BAD})" in raw
        assert "Telegram doesn't let this bot edit those posts." in text and "/repost" not in text
        assert "Undo this swap" in str(app.out.last_buttons())
        await app.db.close()

    run(go())


def test_failures_in_both_channels_are_each_named(tmp_path):
    async def go():
        app, movie = await world(tmp_path, with_links(range(1, 4)), with_links(range(25, 30)))
        app.tg.msgs[2].via_other_bot = True
        movie.msgs[27].via_other_bot = True
        movie.msgs[28].via_other_bot = True
        await app.text("/swap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        raw = app.out.last_text
        assert "failed: 3" in norm(raw)
        assert f"<b>Anime Channel</b>: {link('animech', 2)} ({BAD})" in raw
        assert f"<b>Movie Channel</b>: {link('moviech', 27)}, {link('moviech', 28)} ({BAD})" in raw
        assert raw.index("Anime Channel") < raw.index("Movie Channel")  # the order the channels were done in
        await app.db.close()

    run(go())


def test_a_channel_that_crashes_is_named_and_the_others_are_still_done(tmp_path):
    async def go():
        app, movie = await world(tmp_path, with_links(range(1, 4)), with_links(range(25, 30)))
        movie.fail["EditMessageRequest"] = RuntimeError("boom")
        await app.text("/swap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        raw = app.out.last_text
        text = norm(raw)
        assert "edited: 3" in text and "failed: 1" in text
        assert "<b>Movie Channel</b>: stopped by an error (RuntimeError)" in raw
        assert "#0" not in text and "Anime Channel" not in text
        assert "Telegram doesn't let this bot" not in text  # that is not what went wrong
        await app.db.close()

    run(go())


def test_a_clean_run_has_nothing_about_failures(tmp_path):
    async def go():
        app, _ = await world(tmp_path, with_links(range(1, 4)), with_links(range(25, 30)))
        await app.text("/swap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        text = norm(app.out.last_text)
        assert "edited: 8" in text and "failed" not in text and "–" not in text and "Telegram doesn't let" not in text
        await app.db.close()

    run(go())


def test_many_failures_stay_in_one_short_message(tmp_path):
    async def go():
        posts = with_handles(range(1, 81))
        app, movie = await world(tmp_path, with_handles(range(1, 4)), posts)
        for i in range(2, 81, 2):  # every second post is another bot's: 40 failures between 40 good edits
            movie.msgs[i].via_other_bot = True
        await app.text("/handleswap @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        raw = app.out.last_text
        text = norm(raw)
        assert "edited: 43" in text and "failed: 40" in text
        assert raw.count('<a href="https://t.me/moviech/') == SHOWN_FAILED
        assert link("moviech", 2 * SHOWN_FAILED) in raw and f"#{2 * SHOWN_FAILED + 2}<" not in raw
        assert "… and 10 more" in text
        assert len(text) < 1500 and len(re.findall(r"<(?:a|b|code)\b", raw)) < 60  # far below Telegram's limits
        await app.db.close()

    run(go())


@pytest.mark.parametrize("mode", ["/swap", "/handleswap"])
def test_the_failure_is_named_for_a_private_channel_too(tmp_path, mode):
    async def go():
        make = with_links if mode == "/swap" else with_handles
        app, movie = await world(tmp_path, make(range(1, 4)), make(range(25, 30)))
        await app.db.save_channel(2, 6, "Movie Channel", None, 1)  # no public username
        movie.msgs[27].via_other_bot = True
        await app.text(f"{mode} @bro @sis")
        await app.press(app.out.callback_data("Apply to"))
        assert '<a href="https://t.me/c/2/27">#27</a>' in app.out.last_text
        await app.db.close()

    run(go())
