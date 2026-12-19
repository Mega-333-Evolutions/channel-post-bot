"""An episode that is only in a post of a RANGE of episodes ("Episodes 361 to 380", with a "Download Episodes 361 to 380" button): the check
finds that post and says the range it holds; its link is the link of the range, so it is never replaced."""
import pytest

from app import episodes
from app.episodes import PostInfo, Found, range_button, ranges_in, read_post, span_of

from .fakes import make_msg, markup, url_btn
from .test_dbannounce import DEFAULT, say, world
from .test_dbannounce import announcement as announcement_of
from .test_dbcheck import NAME, RECEIVED, check
from .test_dbpublish import file_post, handle, run
from .test_dbreplace import failed_text, links, replacement
from .test_episodes import banner, episode, look, make_series

BATCH = "https://t.me/FileStoreBot?start=batch"


def batch(first):
    return f"{BATCH}{first}"


def ranged(black, first, last, *, text=None, label=None, link=None, extra=(), buttons=True):
    """A post of a range of episodes as /autopost makes it: "Episodes 361 to 380" and the button "Download Episodes 361 to 380"."""
    text = f"Episodes {first} to {last}\n\nClick the button below to download 👇" if text is None else text
    label = f"Download Episodes {first} to {last}" if label is None else label
    rows = [[url_btn(label, link or batch(first))], *[[b] for b in extra]] if buttons else []
    return black._new(text, None, markup(*rows) if rows else None).id


def a_series_by_ranges(black):
    """The channel the way the owner keeps One Piece English Dub: a banner, then a post for every 20 episodes."""
    ids = {"b": banner(black, "One Piece Season 1")}
    for first in range(341, 421, 20):
        ids[first] = ranged(black, first, first + 19)
    return ids


async def one_piece(tmp_path):
    app, black = await make_series(tmp_path)
    return app, black, a_series_by_ranges(black)


def _post(text="", buttons=()):
    msg = make_msg(7, text, markup=markup(*[[url_btn(name, batch(i))] for i, name in enumerate(buttons)]) if buttons else None)
    return read_post(msg)


# ---------------------------------------------------------------------------------------------------- the ranges of a text
@pytest.mark.parametrize(
    "text,want",
    [
        ("Episodes 01 to 20", [(1, 20)]),
        ("Download Episodes 341 to 360", [(341, 360)]),
        ("Episodes 361-380", [(361, 380)]),
        ("Episodes 361 - 380", [(361, 380)]),
        ("Eps 21-40", [(21, 40)]),
        ("Episodes 5 – 10", [(5, 10)]),  # an en dash
        ("Episodes 5 — 10", [(5, 10)]),  # an em dash
        ("Episodes 5 ~ 10", [(5, 10)]),
        ("Episodes 5 till 10", [(5, 10)]),
        ("Episodes 5 until 10", [(5, 10)]),
        ("Ep 5 to 10", [(5, 10)]),
        ("Ep. 05 till 10", [(5, 10)]),
        ("Episode 5 to 10", [(5, 10)]),
        ("EPISODES 1 TO 20", [(1, 20)]),
        ("episodes: 1 to 20", [(1, 20)]),
        ("Episodes #1 to 20", [(1, 20)]),
        ("Episodes 1 to Episode 20", [(1, 20)]),
        ("Episodes 1 to Ep. 20", [(1, 20)]),
        ("Episodes 1 to E20", [(1, 20)]),
        ("Episodes 0 to 5", [(0, 5)]),
        ("Episodes 00005 to 00010", [(5, 10)]),  # (zeros in front are nothing)
        ("Episodes 5 to 5", [(5, 5)]),
        ("Episodes 1000 to 1100", [(1000, 1100)]),
        ("Episodes 01 to 20 and Episodes 21 to 40", [(1, 20), (21, 40)]),
        ("Episodes 1 to 20 / Episodes 1 to 20", [(1, 20)]),  # the same one twice is one
        ("Episodes 20 to 1", []),  # a range runs upwards
        ("Episode 5 - 10", []),  # a dash after a singular word is no range ("Episode 5 - 10 minutes")
        ("Ep 5-10", []),
        ("EPISODE 5 - 10", []),
        ("EP 5-10", []),
        ("Episodes 12345 to 12350", []),  # no episode has five digits
        ("Episodes 5 to 12345", []),
        ("Episodes 5 to 1080p", []),
        ("Episodes 1 to", []),
        ("Episode 08", []),
        ("Seasons 1 to 5", []),  # no episodes in it
        ("Download", []),
        ("", []),
        (None, []),
    ],
)
def test_the_ranges_a_text_names(text, want):
    assert ranges_in(text) == tuple(want)


def test_a_range_is_not_an_episode():
    assert episodes.episodes_in("Episodes 01 to 20") == frozenset()
    assert episodes.episodes_in("Download Episodes 361 to 380") == frozenset()


# ---------------------------------------------------------------------------------------------------- what a post names
def test_a_post_names_the_ranges_of_its_text_and_of_its_buttons():
    post = _post("Episodes 361 to 380\n\nClick the button below to download 👇", ["Download Episodes 341 to 360", "Download Episodes 361 to 380"])
    assert post.ranges == ((361, 380), (341, 360))  # (the text first; the same range twice is one)
    assert post.episodes == frozenset()


def test_the_name_of_a_button_alone_gives_the_range():
    assert _post("Click the button below 👇", ["Download Episodes 21 to 40"]).ranges == ((21, 40),)


def test_a_post_of_one_episode_has_no_range():
    post = _post("Episode 08\n\nClick the button below to download 👇", ["Download Episode 08"])
    assert post.ranges == () and post.episodes == frozenset({8})


def test_a_post_without_any_number_has_no_range():
    assert _post("Hello").ranges == () and PostInfo(1, frozenset(), ()).ranges == ()


# ---------------------------------------------------------------------------------------------------- the range that holds an episode
@pytest.mark.parametrize("episode_,want", [(341, (341, 360)), (360, (341, 360)), (361, (361, 380)), (380, (361, 380)), (365, (361, 380)), (340, None), (381, None), (0, None)])
def test_the_range_of_a_post_that_holds_the_episode(episode_, want):
    post = _post("", ["Download Episodes 341 to 360", "Download Episodes 361 to 380"])
    assert span_of(post, episode_) == want


def test_the_narrowest_range_wins():
    post = _post("Episodes 1 to 100", ["Download Episodes 21 to 40"])
    assert span_of(post, 30) == (21, 40) and span_of(post, 50) == (1, 100) and span_of(post, 101) is None


def test_of_two_equally_narrow_ranges_the_one_that_starts_first_wins():
    post = _post("Episodes 10 to 29", ["Download Episodes 1 to 20"])
    assert post.ranges == ((10, 29), (1, 20)) and span_of(post, 15) == (1, 20)


def test_the_button_of_the_range_is_the_one_whose_name_holds_the_episode():
    post = _post("", ["Download Episodes 341 to 360", "Download Episodes 361 to 380", "Download Episodes 381 to 400", "Download Episodes 401 to 420"])
    assert range_button(post, 365)[2] == "Download Episodes 361 to 380"
    assert range_button(post, 360)[2] == "Download Episodes 341 to 360"  # (the first and the last episode of a range belong to it)
    assert range_button(post, 361)[2] == "Download Episodes 361 to 380"
    assert range_button(post, 400)[2] == "Download Episodes 381 to 400"
    assert range_button(post, 500) is None


def test_two_buttons_that_hold_the_episode_are_none_of_them():
    assert range_button(_post("", ["Download Episodes 1 to 20", "Download Episodes 10 to 30"]), 15) is None


def test_the_only_button_of_a_post_is_the_button_when_its_name_gives_no_range():
    post = _post("Episodes 1 to 20", ["Download"])
    assert range_button(post, 5)[2] == "Download"
    assert range_button(_post("Episodes 1 to 20", ["Download Episodes 21 to 40"]), 5) is None  # (its name says it is another range)
    assert range_button(_post("Episodes 1 to 20", ["Download", "Watch"]), 5) is None  # (two buttons, neither says)
    assert range_button(_post("Episodes 1 to 20", []), 5) is None


# ---------------------------------------------------------------------------------------------------- looking in the channel
def test_an_episode_in_a_post_of_a_range_is_found_with_its_range_and_button(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        out = await look(app, "One Piece", 1, 365)
        found = out.found
        assert found.post.id == ids[361] and found.span == (361, 380) and found.notes == []
        assert found.button[2:4] == ("Download Episodes 361 to 380", batch(361))
        await app.db.close()

    run(go())


@pytest.mark.parametrize("ep,key", [(341, 341), (360, 341), (361, 361), (380, 361), (381, 381), (419, 401), (420, 401)])
def test_every_episode_of_every_range_is_in_its_own_post(tmp_path, ep, key):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        out = await look(app, "One Piece", 1, ep)
        assert out.found.post.id == ids[key] and out.found.span == (key, key + 19)
        await app.db.close()

    run(go())


@pytest.mark.parametrize("ep", [1, 340, 421, 5000])
def test_an_episode_outside_every_range_is_not_found(tmp_path, ep):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        out = await look(app, "One Piece", 1, ep)
        assert out.found is None and out.notes == []
        await app.db.close()

    run(go())


def test_a_post_of_the_episode_itself_wins_over_a_post_of_a_range(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        own = episode(black, 365, season=1)  # (newer than the range posts, and it is the episode alone)
        out = await look(app, "One Piece", 1, 365)
        assert out.found.post.id == own and out.found.span is None and out.found.button[2] == "Download Episode 365"
        await app.db.close()

    run(go())


def test_an_older_post_of_the_episode_itself_still_wins(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        own = episode(black, 365, season=1)
        ranged(black, 361, 380)  # (newer)
        out = await look(app, "One Piece", 1, 365)
        assert out.found.post.id == own and out.found.span is None
        await app.db.close()

    run(go())


def test_a_post_of_the_episode_that_cannot_be_used_gives_way_to_the_range(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        unclear = episode(black, 365, season=1, label="Download", extra=[url_btn("Watch", "https://example.com/w")])  # (two buttons, neither says the episode)
        post = ranged(black, 361, 380)
        out = await look(app, "One Piece", 1, 365)
        assert out.found.post.id == post and out.found.span == (361, 380) and unclear != post
        await app.db.close()

    run(go())


def test_the_note_about_a_post_that_cannot_be_used_stays_when_there_is_no_range(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        unclear = episode(black, 365, season=1, label="Download", extra=[url_btn("Watch", "https://example.com/w")])
        out = await look(app, "One Piece", 1, 365)
        assert out.found is None and out.notes == [f"Episode 365 is already posted (message {unclear}) but its post has 2 link buttons and none is clearly the episode, so I cannot replace its link automatically."]
        await app.db.close()

    run(go())


def test_the_newest_of_several_posts_of_ranges_is_used_and_the_note_says_so(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        ranged(black, 361, 380)
        again = ranged(black, 361, 380)  # (posted twice)
        out = await look(app, "One Piece", 1, 365)
        assert out.found.post.id == again
        assert out.found.notes == [f"Episode 365 is in 2 ranged posts of that season; the newest one (message {again}) is used."]
        await app.db.close()

    run(go())


def test_the_range_of_the_season_asked_for_is_the_one_used(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        first = ranged(black, 1, 20)
        banner(black, "One Piece Season 2")
        second = ranged(black, 1, 20)
        assert (await look(app, "One Piece", 1, 5)).found.post.id == first
        assert (await look(app, "One Piece", 2, 5)).found.post.id == second
        assert (await look(app, "One Piece", 3, 5)).found is None
        await app.db.close()

    run(go())


def test_a_range_of_another_series_is_not_used(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Bleach Season 1")
        ranged(black, 1, 20)
        assert (await look(app, "One Piece", 1, 5)).found is None
        await app.db.close()

    run(go())


def test_a_post_of_a_range_without_a_link_button_is_no_post_to_use(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        ranged(black, 1, 20, buttons=False)
        assert (await look(app, "One Piece", 1, 5)).found is None
        await app.db.close()

    run(go())


def test_a_range_that_is_only_in_the_name_of_the_button_is_found(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        post = ranged(black, 1, 20, text="Click the button below to download 👇")
        out = await look(app, "One Piece", 1, 5)
        assert out.found.post.id == post and out.found.span == (1, 20)
        await app.db.close()

    run(go())


def test_a_range_that_is_only_in_the_text_is_found_with_the_only_button(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        post = ranged(black, 1, 20, label="Download")
        out = await look(app, "One Piece", 1, 5)
        assert out.found.post.id == post and out.found.span == (1, 20) and out.found.button[2] == "Download"
        await app.db.close()

    run(go())


def test_a_post_of_a_range_with_no_clear_button_is_found_without_one(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        post = ranged(black, 1, 20, label="Download", extra=[url_btn("Watch", "https://example.com/w")])
        out = await look(app, "One Piece", 1, 5)
        assert out.found.post.id == post and out.found.span == (1, 20) and out.found.button is None
        await app.db.close()

    run(go())


def test_the_found_range_is_none_for_a_post_of_one_episode(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        post = episode(black, 5, season=1)
        out = await look(app, "One Piece", 1, 5)
        assert out.found.post.id == post and out.found.span is None
        await app.db.close()

    run(go())


def test_decide_uses_a_range_only_when_no_post_of_the_episode_can_be_used():
    ranged_post = _post("Episodes 1 to 20", ["Download Episodes 1 to 20"])
    only = episodes.Banner(1, "One Piece", "One Piece", ("one", "piece"), 0, [ranged_post])
    out = episodes.decide([only], "One Piece", 1, 5)
    assert isinstance(out.found, Found) and out.found.span == (1, 20) and out.found.post is ranged_post
    assert episodes.decide([only], "One Piece", 1, 25).found is None


# ---------------------------------------------------------------------------------------------------- the answer
def ranged_answer(mid, *, ep="365", span="361 to 380", label="Download Episodes 361 to 380", url=None, note=None, season=1, banner_name="One Piece Season 1"):
    lines = [
        "🔎 Episode check finished",
        "Found: yes",
        "Channel: Black Clover English",
        f"Season: {season}",
        f"Banner: {banner_name}",
        f"Episode: {ep}",
        f"Message: {mid}",
        f"Post: https://t.me/blackclover/{mid}",
        f"Range: {span}",
    ]
    if label is not None:
        lines.append(f"Button: {label} → {url or batch(int(span.split()[0]))}")
    if note:
        lines.append(f"Note: {note}")
    return "\n".join([*lines, f"File: {NAME}", "Ref: c1"])


def test_the_answer_for_a_post_of_a_range_has_a_range_line(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        ev = await handle(app, check(title="One Piece", season="1", episode="365"))
        assert ev.replies == [RECEIVED, ranged_answer(ids[361])]
        assert app.tg.sent == [] and black.edits == []  # a check only reads
        await app.db.close()

    run(go())


def test_the_range_line_comes_after_the_post_and_before_the_button(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        ev = await handle(app, check(title="One Piece", season="1", episode="365"))
        lines = ev.replies[1].splitlines()
        assert lines.index("Range: 361 to 380") == lines.index(f"Post: https://t.me/blackclover/{ids[361]}") + 1
        assert lines[lines.index("Range: 361 to 380") + 1].startswith("Button: ")
        await app.db.close()

    run(go())


def test_the_answer_for_a_range_with_no_clear_button_has_no_button_line(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        mid = ranged(black, 361, 380, label="Download", extra=[url_btn("Watch", "https://example.com/w")])
        ev = await handle(app, check(title="One Piece", season="1", episode="365"))
        assert ev.replies[1] == ranged_answer(mid, label=None)
        assert "Button:" not in ev.replies[1]
        await app.db.close()

    run(go())


def test_the_answer_for_several_ranged_posts_has_the_note(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        ranged(black, 361, 380)
        again = ranged(black, 361, 380)
        ev = await handle(app, check(title="One Piece", season="1", episode="365"))
        assert ev.replies[1] == ranged_answer(again, note=f"Episode 365 is in 2 ranged posts of that season; the newest one (message {again}) is used.")
        await app.db.close()

    run(go())


def test_the_answer_for_a_post_of_one_episode_has_no_range_line(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 1")
        mid = episode(black, 5, season=1)
        ev = await handle(app, check(title="One Piece", season="1", episode="05"))
        assert "Range:" not in ev.replies[1] and f"Message: {mid}" in ev.replies[1] and "Button: Download Episode 05 → " in ev.replies[1]
        await app.db.close()

    run(go())


def test_the_answer_for_an_episode_outside_every_range_is_a_plain_no(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        ev = await handle(app, check(title="One Piece", season="1", episode="500"))
        assert "Found: no" in ev.replies[1] and "Range:" not in ev.replies[1]
        await app.db.close()

    run(go())


# ---------------------------------------------------------------------------------------------------- what is done with such a post
def test_the_link_of_a_post_of_a_range_is_never_replaced(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        ev = await handle(app, replacement(message=ids[361], episode="365", post=file_post(app).id))
        assert ev.replies[1] == failed_text(f"Message {ids[361]} of “Black Clover English” does not show episode 365 (any more), so I did not change it.")
        assert black.edits == [] and links(black.msgs[ids[361]]) == [batch(361)]
        await app.db.close()

    run(go())


def test_the_notice_of_a_replaced_episode_replies_to_the_post_of_its_range(tmp_path):
    async def go():
        app, black, ids = await world(tmp_path)
        top = max(ids.values())
        banner(black, "Black Clover Season 4")
        post = ranged(black, 1, 20)
        before = set(black.msgs)
        ev = await say(app, announcement_of(title="Black Clover Season 4", season=4, episode="05"))
        (mid,) = set(black.msgs) - before
        assert mid > post > top and ev.replies[1].startswith("📣 Notice sent successfully") and f"Post: https://t.me/blackclover/{post}" in ev.replies[1]
        kind, peer, text, kw = app.tg.sent[-1]
        assert text == DEFAULT.replace("04", "05") and kw["reply_to"] == post
        assert black.msgs[mid].reply_to.reply_to_msg_id == post and black.edits == []
        await app.db.close()

    run(go())


def test_the_check_of_a_range_changes_nothing_in_the_channel(tmp_path):
    async def go():
        app, black, ids = await one_piece(tmp_path)
        before = {i: (m.message, m.reply_markup) for i, m in black.msgs.items()}
        await handle(app, check(title="One Piece", season="1", episode="365"))
        assert {i: (m.message, m.reply_markup) for i, m in black.msgs.items()} == before and black.edits == [] and black.delete_requests == []
        await app.db.close()

    run(go())
