"""Is this episode already posted?  The season of a post comes from the BANNER above it (🎬Title : <series> Season N); the title is
matched loosely, the episode is looked for only in the section of the right banner."""
import pytest
from telethon import types

from app import episodes, replace_engine
from app.episodes import (
    Problem,
    banner_season,
    banner_title,
    episodes_in,
    find_episode,
    parse_title,
    pick_button,
    read_post,
    relinked,
    title_tier,
)
from app.tgutil import button_url

from .fakes import FakeChannelClient, cb_btn, markup, photo_media, rpc, url_btn
from .test_dbpublish import BLACK, make_app, run


# ---------------------------------------------------------------------------------------------- a channel to look in
async def make_series(tmp_path, **cfg):
    """The app, and the channel of the series as a simulated channel of its own."""
    app = await make_app(tmp_path, **cfg)
    black = FakeChannelClient(cid=BLACK, title="Black Clover English", username="blackclover")
    app.tg.add_channel(black)
    return app, black


def link_of(season, n):
    return f"https://t.me/FileStoreBot?start=s{season}e{n}"


def banner(black, title, *, summary="📆 Year : (2017 - Ongoing)\n📟 Episodes : 24\n🎧 Language : Dual Audio (English & Japanese)\n📀 Quality : 1080p"):
    """A banner: a picture whose caption has the 🎬Title line."""
    return black._new(f"🎬Title : {title}\n{summary}", None, None, media=photo_media(black._top + 100)).id


def episode(black, n, *, season=0, label=None, text=None, link=None, extra=()):
    """An episode post as /autopublish makes it: "Episode 08 ..." and one button "Download Episode 08"."""
    text = f"Episode {n:02d}\n\nClick the button below to download 👇" if text is None else text
    label = f"Download Episode {n:02d}" if label is None else label
    buttons = [url_btn(label, link or link_of(season, n)), *extra]
    return black._new(text, None, markup(buttons)).id


def black_clover(black):
    """The channel the way the owner keeps it: a banner, then its episodes, then the next banner ... (the season is nowhere else)."""
    ids = {}
    ids["b1"] = banner(black, "Black Clover Season 1")
    for n in range(1, 6):
        ids[1, n] = episode(black, n, season=1)
    ids["b2"] = banner(black, "Black Clover Season 2")
    for n in range(1, 11):
        ids[2, n] = episode(black, n, season=2)
    ids["b3"] = banner(black, "Black Clover Season 3")
    for n in range(20, 25):
        ids[3, n] = episode(black, n, season=3)
    return ids


def count_reads(app):
    """The sizes of the get_messages requests made from now on."""
    asked = []
    read = app.tg.get_messages

    async def counting(peer, ids=None):
        asked.append(len(ids))
        return await read(peer, ids=ids)

    app.tg.get_messages = counting
    return asked


async def look(app, title, season, ep, **kw):
    ch = await app.db.get_channel(BLACK)
    return await find_episode(app.ctx, ch, asked=title, season=season, episode=ep, **kw)


# ============================================================================================ the pieces
@pytest.mark.parametrize(
    "raw,name,season,vague",
    [
        ("Black Clover Season 2", "Black Clover", 2, False),
        ("Black Clover", "Black Clover", None, False),
        ("Naruto Shippuden Season 2", "Naruto Shippuden", 2, False),
        ("Attack on Titan (Season 3)", "Attack on Titan", 3, False),
        ("Attack on Titan 2nd Season", "Attack on Titan", 2, False),
        ("Attack on Titan 3rd Season", "Attack on Titan", 3, False),
        ("Attack on Titan S3", "Attack on Titan", 3, False),
        ("Attack on Titan (S3)", "Attack on Titan", 3, False),
        ("Attack on Titan S03", "Attack on Titan", 3, False),
        ("Black Clover Season 02", "Black Clover", 2, False),
        ("Black Clover Season2", "Black Clover", 2, False),
        ("Black Clover season: 4", "Black Clover", 4, False),
        ("Dragon Ball Super [1080p] (2015)", "Dragon Ball Super", None, False),
        ("Mob Psycho 100 Season 2", "Mob Psycho 100", 2, False),  # a number of the name stays
        ("Re:Zero S2 [Dual Audio]", "Re:Zero", 2, False),
        ("Naruto (Dub [English])", "Naruto", None, False),
        ("Black Clover (Dub (English)) Season 2", "Black Clover", 2, False),  # brackets of the same kind inside each other
        ("Naruto [1080p [HEVC]] {x {y}}", "Naruto", None, False),
        ("Bob's 2 Burgers", "Bob's 2 Burgers", None, False),  # an "s 2" inside a name is no season
        ("  Black   Clover \t Season 2 ", "Black Clover", 2, False),
        ("Black Clover Final Season", "Black Clover Final", None, True),
        ("Black Clover Season Two", "Black Clover Two", None, True),
        ("Naruto Seasons 1-5", "Naruto 1-5", None, True),
        ("Black Clover Season 2 (S3)", "Black Clover", None, True),  # two different seasons: unknown
        ("Black Clover Season 2 (S2)", "Black Clover", 2, False),  # the same one twice: fine
        ("Season 2", "", 2, False),
        ("", "", None, False),
    ],
)
def test_a_title_is_a_name_and_a_season(raw, name, season, vague):
    info = parse_title(raw)
    assert (info.name, info.season, info.vague) == (name, season, vague)
    assert info.words == episodes.words_of(name)


def test_the_season_of_a_banner_is_the_one_its_title_says_one_when_it_says_none_and_nothing_when_it_is_vague():
    assert banner_season(parse_title("Black Clover Season 3")) == 3
    assert banner_season(parse_title("Black Clover")) == 1
    assert banner_season(parse_title("Black Clover Final Season")) is None
    assert banner_season(parse_title("Black Clover Season Two")) is None


@pytest.mark.parametrize(
    "query,banner_name,tier",
    [
        ("black clover", "black clover", 0),
        ("naruto", "naruto shippuden", 1),  # the format says Naruto, the banner Naruto Shippuden
        ("naruto shippuden", "naruto", 1),
        ("clover black", "black clover", 2),
        ("naruto", "boruto naruto next generations", 2),
        ("black clover", "one piece", None),  # a season alone never matches
        ("black clover", "black", 1),
        ("one", "one piece", 1),
        ("naruto x", "boruto naruto", None),
        ("", "naruto", None),
        ("naruto", "", None),
    ],
)
def test_how_well_a_banner_title_fits(query, banner_name, tier):
    assert title_tier(tuple(query.split()), tuple(banner_name.split())) == tier


@pytest.mark.parametrize(
    "text,title",
    [
        ("🎬Title : Black Clover Season 2\n📆 Year : (2017 - Ongoing)\n📟 Episodes : 24", "Black Clover Season 2"),
        ("🎬 Title: Naruto Shippuden Season 2", "Naruto Shippuden Season 2"),
        ("🎬Title ： Bleach", "Bleach"),  # a full-width colon
        ("🎬️Title : Bleach", "Bleach"),  # the emoji with its variation selector
        ("🎬TITLE : Bleach  ", "Bleach"),
        ("✨ NEW ✨\n🎬Title : Bleach\n📟 Seasons : 3", "Bleach"),  # not the first line
        ("▪️🎬Title : Bleach", "Bleach"),
        ("🎬Title :", ""),  # a banner without a name is still a banner: it ends the section above it
    ],
)
def test_a_banner_is_a_post_with_a_title_line(text, title):
    assert banner_title(text) == title


@pytest.mark.parametrize(
    "text",
    ["Episode 08\n\nClick the button below to download 👇", "Title : Bleach", "🎬Title Bleach", "🎬 Bleach", "Seasons : 3", "", None, "I like the 🎬Title : in a line"],
)
def test_any_other_post_is_no_banner(text):
    assert banner_title(text) is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Episode 08", {8}),
        ("Episode 8", {8}),
        ("EPISODE 008", {8}),
        ("Ep. 8", {8}),
        ("Ep08", {8}),
        ("Download Episode 12 [1080p]", {12}),
        ("Episode: 5", {5}),
        ("Episode #5", {5}),
        ("Episode 08 & Episode 09", {8, 9}),
        ("Episode 0", {0}),
        ("Episode 1147", {1147}),
        ("Episode 00008", {8}),
        ("Episodes 01 to 20", set()),
        ("Episode 1080p", set()),
        ("Step 8", set()),
        ("Deep 5", set()),
        ("Download", set()),
        ("", set()),
        (None, set()),
    ],
)
def test_the_episode_numbers_a_text_names(text, expected):
    assert episodes_in(text) == frozenset(expected)


# ------------------------------------------------------------------------------------------------- which button
def post_of(text, *rows, mid=7):
    from .fakes import make_msg

    return read_post(make_msg(mid, text, markup=markup(*rows) if rows else None))


def test_the_button_that_names_the_episode_is_the_one():
    p = post_of("Episode 08", [url_btn("Download Episode 08", "https://a"), url_btn("Join channel", "https://b")])
    assert pick_button(p, 8) == (0, 0, "Download Episode 08", "https://a", frozenset({8}))
    p = post_of("Episode 08", [url_btn("Join channel", "https://b")], [url_btn("Download Episode 08", "https://a")])
    assert pick_button(p, 8)[:2] == (1, 0) and pick_button(p, 8)[3] == "https://a"  # its row and place are reported


def test_a_post_with_one_link_button_has_its_button_even_when_the_name_says_no_episode():
    p = post_of("Episode 08", [url_btn("Download", "https://a")])
    assert pick_button(p, 8)[3] == "https://a"
    p = post_of("Episode 08", [url_btn("Download", "https://a"), cb_btn("Menu", "m")])  # a button that is no link does not count
    assert pick_button(p, 8)[3] == "https://a"


def test_no_button_is_chosen_when_it_is_not_clear():
    assert pick_button(post_of("Episode 08", [url_btn("720p Episode 08", "https://a"), url_btn("1080p Episode 08", "https://b")]), 8) is None
    assert pick_button(post_of("Episode 08", [url_btn("Download", "https://a"), url_btn("Join", "https://b"), url_btn("Help", "https://c")]), 8) is None
    assert pick_button(post_of("Episode 08", [url_btn("Download Episode 09", "https://a")]), 8) is None  # its only button is for another episode
    assert pick_button(post_of("Episode 08", [cb_btn("Menu", "m")]), 8) is None


def test_a_post_knows_the_episodes_of_its_text_and_of_its_buttons():
    p = post_of("Click below", [url_btn("Episode 12", "https://a")])
    assert p.episodes == frozenset({12})
    assert post_of("Episode 08", [url_btn("Download Episode 09", "https://a")]).episodes == frozenset({8, 9})
    assert post_of("Episode 08").buttons == ()


def test_only_the_link_of_the_chosen_button_changes():
    rows = [
        [url_btn("Download Episode 08", "https://old"), url_btn("Join", "https://join")],
        [cb_btn("Menu", "m"), url_btn("Help", "https://help")],
        [url_btn("Rules", "https://rules"), url_btn("Chat", "https://chat")],
    ]
    original = markup(*rows)
    new = relinked(original, 0, 0, "https://new")
    flat = [(getattr(b, "text", None), button_url(b)) for r in new.rows for b in r.buttons]
    assert flat == [
        ("Download Episode 08", "https://new"), ("Join", "https://join"), ("Menu", None), ("Help", "https://help"),
        ("Rules", "https://rules"), ("Chat", "https://chat"),
    ]  # a button in the same column of another row is not touched
    assert [len(r.buttons) for r in new.rows] == [2, 2, 2]
    assert button_url(original.rows[0].buttons[0]) == "https://old"  # the keyboard the channel shows is not touched
    again = relinked(original, 1, 1, "https://other")
    assert [button_url(b) for r in again.rows for b in r.buttons] == ["https://old", "https://join", None, "https://other", "https://rules", "https://chat"]
    last = relinked(original, 2, 0, "https://last")
    assert [button_url(b) for r in last.rows for b in r.buttons] == ["https://old", "https://join", None, "https://help", "https://last", "https://chat"]


# ========================================================================================== looking in a channel
def test_season_2_episode_8_is_found_in_the_section_of_the_season_2_banner(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        out = await look(app, "Black Clover", 2, 8)
        f = out.found
        assert f.post.id == ids[2, 8] and f.banner.id == ids["b2"] and f.banner.shown == "Black Clover Season 2"
        assert f.button[3] == link_of(2, 8) and f.button[2] == "Download Episode 08" and f.notes == [] and out.notes == []
        await app.db.close()

    run(go())


def test_the_same_episode_number_of_another_season_is_another_post(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        assert (await look(app, "Black Clover", 1, 3)).found.post.id == ids[1, 3]
        assert (await look(app, "Black Clover", 2, 3)).found.post.id == ids[2, 3]
        await app.db.close()

    run(go())


def test_season_2_episode_22_is_not_the_episode_22_of_the_season_3_banner(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black._new("Episode 22\n\nClick the button below to download 👇", None, markup([url_btn("Download Episode 22", link_of(3, 22))]))  # season 3 has it
        out = await look(app, "Black Clover", 2, 22)
        assert out.found is None and out.notes == []  # season 2 stops at episode 10: not uploaded, and nothing worth saying
        assert (await look(app, "Black Clover", 3, 22)).found.button[3] == link_of(3, 22)
        assert ids[3, 22] and (await look(app, "Black Clover", 3, 22)).found.banner.shown == "Black Clover Season 3"
        await app.db.close()

    run(go())


def test_a_banner_without_a_season_is_season_1_and_the_title_can_be_longer_than_the_format(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        b1 = banner(black, "Naruto Shippuden (2007)", summary="📟 Seasons : 21\n🎧 Language : Hindi")  # "Seasons : 21" says nothing
        e1 = episode(black, 5, season=1)
        banner(black, "Naruto Shippuden Season 2")
        e2 = episode(black, 5, season=2)
        assert (await look(app, "Naruto", 1, 5)).found.post.id == e1
        assert (await look(app, "Naruto", 1, 5)).found.banner.id == b1
        assert (await look(app, "Naruto", 2, 5)).found.post.id == e2
        assert (await look(app, "Naruto Shippuden", 2, 5)).found.post.id == e2
        await app.db.close()

    run(go())


def test_a_season_alone_never_matches_the_title_has_to_fit(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "One Piece Season 2")
        episode(black, 8, season=2)
        out = await look(app, "Black Clover", 2, 8)
        assert out.found is None and out.notes == []
        assert (await look(app, "One Piece", 2, 8)).found is not None
        await app.db.close()

    run(go())


def test_an_exact_title_beats_a_looser_one_even_when_the_looser_banner_is_newer(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Naruto Season 2")
        exact = episode(black, 8, season=2)
        banner(black, "Naruto Shippuden Season 2")
        episode(black, 8, season=22)
        out = await look(app, "Naruto", 2, 8)
        assert out.found.post.id == exact and out.found.banner.tier == 0 and out.notes == []
        await app.db.close()

    run(go())


def test_two_different_series_that_fit_equally_well_are_not_guessed(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Naruto Classic Season 2")
        episode(black, 8, season=1)
        banner(black, "Naruto Shippuden Season 2")
        episode(black, 8, season=2)
        out = await look(app, "Naruto", 2, 8)
        assert out.found is None
        (note,) = out.notes
        assert "“Naruto” season 2" in note and "Naruto Classic, Naruto Shippuden" in note and "cannot tell which series" in note
        await app.db.close()

    run(go())


def test_the_same_banner_posted_twice_counts_once_the_newest_one(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        episode(black, 8, season=20)
        banner(black, "Black Clover Season 2")
        newest = episode(black, 8, season=21)
        out = await look(app, "Black Clover", 2, 8)
        assert out.found.post.id == newest and out.notes == []
        await app.db.close()

    run(go())


def test_a_longer_banner_posted_twice_also_counts_with_its_newest_section(tmp_path):
    """The format says "Naruto": the banner "Naruto Shippuden Season 2" is only a looser fit, so the scan goes on below the newest of them."""

    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Naruto Shippuden Season 2")
        older = episode(black, 5, season=20)
        banner(black, "Naruto Shippuden Season 2")
        newer = episode(black, 5, season=21)
        out = await look(app, "Naruto", 2, 5)
        assert out.found.post.id == newer and out.found.banner.id > older and out.notes == []
        await app.db.close()

    run(go())


def test_a_banner_that_names_no_season_number_is_never_a_season_but_it_still_ends_the_section_above_it(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        episode(black, 1, season=2)
        episode(black, 2, season=2)
        banner(black, "Black Clover Final Season")
        episode(black, 3, season=9)
        episode(black, 4, season=9)
        assert (await look(app, "Black Clover", 2, 2)).found is not None
        assert (await look(app, "Black Clover", 2, 3)).found is None  # episode 3 sits under the banner of an unknown season
        assert (await look(app, "Black Clover", 1, 3)).found is None  # ... which is not season 1 either
        await app.db.close()

    run(go())


def test_the_zeros_of_an_episode_do_not_matter_in_the_post_nor_in_the_button(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        a = episode(black, 8, season=2, text="Episode 008", label="Download Ep 8")
        b = episode(black, 9, season=2, text="Click to download", label="EP.09")
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == a
        assert (await look(app, "Black Clover", 2, 9)).found.post.id == b
        await app.db.close()

    run(go())


def test_a_post_with_the_episode_but_no_link_button_is_no_episode_post_and_neither_is_a_banner(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2", summary="📟 Episodes : Episode 08 is out")
        black._new("Episode 08 is coming tomorrow!", None, None)
        black._new("Episode 08", None, markup([cb_btn("Menu", "m")]))
        out = await look(app, "Black Clover", 2, 8)
        assert out.found is None and out.notes == []
        await app.db.close()

    run(go())


def test_an_episode_posted_twice_takes_the_newest_post_and_says_so(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        episode(black, 8, season=2, link="https://old")
        newest = episode(black, 8, season=2, link="https://new")
        out = await look(app, "Black Clover", 2, 8)
        assert out.found.post.id == newest and out.found.button[3] == "https://new"
        assert out.found.notes == [f"Episode 08 is in 2 posts of that season; the newest one I can change (message {newest}) is used."]
        await app.db.close()

    run(go())


def test_an_episode_post_that_cannot_be_changed_is_reported_not_found_with_the_reason(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        mid = black._new("Episode 08", None, markup([url_btn("720p", "https://a"), url_btn("1080p", "https://b"), url_btn("4K", "https://c")])).id
        out = await look(app, "Black Clover", 2, 8)
        assert out.found is None
        assert out.notes == [
            f"Episode 08 is already posted (message {mid}) but its post has 3 link buttons and none is clearly the episode, so I cannot replace its link automatically."
        ]
        banner(black, "Black Clover Season 3")
        black._new("Episode 08", None, markup([url_btn("Download Episode 09", "https://a")]))
        (note,) = (await look(app, "Black Clover", 3, 8)).notes
        assert "its only link button names another episode" in note
        await app.db.close()

    run(go())


def test_the_reason_names_the_newest_of_several_posts_that_cannot_be_changed(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        black._new("Episode 08", None, markup([url_btn("Download Episode 09", "https://old")]))
        newer = black._new("Episode 08", None, markup([url_btn("Download Episode 09", "https://new")])).id
        out = await look(app, "Black Clover", 2, 8)
        assert out.found is None
        assert out.notes == [f"Episode 08 is already posted (message {newer}) but its only link button names another episode, so I cannot replace its link automatically."]
        await app.db.close()

    run(go())


def test_an_older_post_that_can_be_changed_is_used_when_the_newest_cannot(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        good = episode(black, 8, season=2)
        black._new("Episode 08", None, markup([url_btn("A", "https://a"), url_btn("B", "https://b")]))
        out = await look(app, "Black Clover", 2, 8)
        assert out.found.post.id == good and "the newest one I can change" in out.found.notes[0]
        await app.db.close()

    run(go())


def test_not_posted_yet_is_a_plain_no(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        for season, ep in ((2, 11), (1, 6), (4, 1), (3, 19)):
            out = await look(app, "Black Clover", season, ep)
            assert out.found is None and out.notes == [], (season, ep)
        await app.db.close()

    run(go())


def test_a_channel_without_a_banner_for_the_series_has_nothing_to_find(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        episode(black, 8, season=2)
        episode(black, 9, season=2)  # posts without any banner above them belong to no season
        out = await look(app, "Black Clover", 1, 8)
        assert out.found is None and out.notes == []
        await app.db.close()

    run(go())


def test_the_message_without_a_title_has_nothing_to_look_for(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        for title in ("", "   ", "Season 2", "(Dual Audio)"):
            out = await look(app, title, 2, 8)
            assert out.found is None and out.notes == ["The message has no title to look for."], title
        await app.db.close()

    run(go())


def test_a_title_that_says_its_season_itself_is_looked_for_by_its_name(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        assert (await look(app, "Black Clover Season 2", 2, 8)).found.post.id == ids[2, 8]
        assert (await look(app, "BLACK-CLOVER", 2, 8)).found.post.id == ids[2, 8]
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------- a big channel, holes and Telegram's counters
def test_deleted_posts_and_service_messages_between_the_posts_are_skipped(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        for gone in (ids[2, 4], ids[2, 5], ids["b1"] + 1):
            black.msgs.pop(gone)
        black.msgs[ids[2, 6]] = types.MessageService(id=ids[2, 6], peer_id=types.PeerChannel(BLACK), date=black.msgs[ids[2, 7]].date, action=types.MessageActionPinMessage())
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == ids[2, 8]
        assert (await look(app, "Black Clover", 2, 5)).found is None
        assert (await look(app, "Black Clover", 2, 6)).found is None
        await app.db.close()

    run(go())


def test_a_long_channel_is_read_in_windows_and_the_old_banner_is_found(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 1")
        first = episode(black, 1, season=1)
        for n in range(2, 171):
            episode(black, n, season=1)
        banner(black, "Black Clover Season 2")
        for n in range(1, 25):
            episode(black, n, season=2)
        asked = count_reads(app)
        out = await look(app, "Black Clover", 1, 1)  # the banner of season 1 is 190 posts down
        assert out.found.post.id == first
        assert len(asked) >= 2 and max(asked) == episodes.WINDOW  # 100 ids per request, never one request per post
        await app.db.close()

    run(go())


def test_the_scan_stops_at_the_newest_banner_with_exactly_the_title_and_season(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 1")
        for n in range(1, 251):
            episode(black, n, season=1)
        banner(black, "Black Clover Season 2")
        newest = [episode(black, n, season=2) for n in range(1, 6)]
        asked = count_reads(app)
        assert (await look(app, "Black Clover", 2, 3)).found.post.id == newest[2]
        assert asked == [episodes.WINDOW]  # the 250 posts of season 1 below it were not read
        await app.db.close()

    run(go())


def test_the_event_counter_far_above_the_newest_post_does_not_stop_the_scan(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black._pts += 4000  # Telegram's counter counts every edit and deletion, not only posts
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == ids[2, 8]
        await app.db.close()

    run(go())


def test_a_counter_too_far_above_the_newest_post_cannot_be_searched_down_to_it(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        black._pts += 7000
        with pytest.raises(Problem, match="could not find the newest post"):
            await look(app, "Black Clover", 2, 8)
        await app.db.close()

    run(go())


def test_a_counter_above_the_newest_post_is_searched_down_through_a_limited_number_of_empty_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(episodes, "EMPTY_TOP", 5)

    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        black._pts += 500  # five windows without a post, the sixth one has the newest
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == ids[2, 8]
        black._pts += 100  # six: one too many
        with pytest.raises(Problem, match="could not find the newest post"):
            await look(app, "Black Clover", 2, 8)
        await app.db.close()

    run(go())


def test_a_long_gap_of_deleted_posts_inside_the_channel_is_not_the_top_of_it(tmp_path, monkeypatch):
    monkeypatch.setattr(episodes, "EMPTY_TOP", 2)

    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        wanted = episode(black, 8, season=2)
        black._top += 450  # the posts in between were deleted: four windows without a single post
        black._pts = black._top
        banner(black, "Black Clover Season 3")
        episode(black, 20, season=3)
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == wanted
        await app.db.close()

    run(go())


def test_the_empty_windows_above_the_newest_post_do_not_use_up_the_limit_of_the_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(episodes, "SCAN_IDS", 150)

    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        wanted = episode(black, 8, season=2)
        for n in range(100, 220):
            episode(black, n, season=2)
        black._pts += 300  # three windows without a post above the newest one
        asked = count_reads(app)
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == wanted
        assert len(asked) == 5  # three empty ones, a full one, and the last one with the banner
        await app.db.close()

    run(go())


def test_the_scan_starts_above_the_newest_post_my_posts_knows(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        saved = ids[3, 20]
        await app.db.create_post(channel_id=BLACK, message_id=saved, status="sent", source="bot", text="x", entities=[], buttons=[])
        black._pts += 7000  # far too far above to be searched down: only the newest saved post tells where the channel ends
        late = black._new("Episode 25", None, markup([url_btn("Download Episode 25", link_of(3, 25))])).id  # posted after the last sync
        assert late > saved
        asked = count_reads(app)
        assert (await look(app, "Black Clover", 3, 25)).found.post.id == late
        assert asked == [episodes.WINDOW, episodes.WINDOW, late]  # two windows to find the newest post (the second one is empty), one down to the bottom
        assert (await look(app, "Black Clover", 2, 8)).found.post.id == ids[2, 8]
        await app.db.close()

    run(go())


def test_an_empty_channel_cannot_be_looked_at(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        with pytest.raises(Problem, match="newest post of the channel"):
            await look(app, "Black Clover", 2, 8)
        await app.db.close()

    run(go())


def test_the_scan_stops_at_its_limit_and_says_so_only_when_it_found_nothing(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Black Clover Season 2")
        deep = episode(black, 1, season=2)
        for n in range(2, 301):
            episode(black, n, season=3)  # 300 posts of another banner-less stretch above
        monkeypatch.setattr(episodes, "SCAN_IDS", 150)
        out = await look(app, "Black Clover", 2, 1)
        assert out.found is None
        (note,) = out.notes
        assert note.startswith("I only looked at the newest ") and note.endswith(" posts of the channel.")
        monkeypatch.setattr(episodes, "SCAN_IDS", 6000)
        assert (await look(app, "Black Clover", 2, 1)).found.post.id == deep
        await app.db.close()

    run(go())


def test_the_scan_has_a_time_limit_too(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        for n in range(30, 400):
            episode(black, n, season=4)
        monkeypatch.setattr(episodes, "SCAN_SECONDS", 5.0)
        ticks = iter(range(0, 1000, 3))  # every look at the clock is 3 seconds later
        out = await look(app, "Black Clover", 2, 8, clock=lambda: next(ticks))
        assert out.found is None and out.notes and out.notes[0].startswith("I only looked at the newest ")
        await app.db.close()

    run(go())


def test_what_is_found_before_the_limit_needs_no_excuse(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        ids = black_clover(black)
        monkeypatch.setattr(episodes, "SCAN_IDS", 1)
        out = await look(app, "Black Clover", 3, 22)
        assert out.found.post.id == ids[3, 22] and out.notes == [] and out.found.notes == []
        await app.db.close()

    run(go())


def test_a_loose_match_keeps_the_scan_going_to_its_limit_and_is_still_an_answer(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        banner(black, "Naruto Season 1")
        for n in range(1, 301):
            episode(black, n, season=1)
        banner(black, "Naruto Shippuden Season 2")  # only a loose match: an exact one may still be further down
        mid = episode(black, 8, season=2)
        monkeypatch.setattr(episodes, "SCAN_IDS", 150)
        asked = count_reads(app)
        out = await look(app, "Naruto", 2, 8)
        assert out.found.post.id == mid and out.found.banner.tier == 1 and out.notes == [] and out.found.notes == []
        assert len(asked) == 2  # it went on to the limit (the first window found it, the second one used up the 150 ids)
        await app.db.close()

    run(go())


# ------------------------------------------------------------------------------------------------ Telegram's trouble
def test_a_channel_the_bot_cannot_read_is_a_problem_with_the_reason(tmp_path):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        black.fail["GetMessagesRequest"] = rpc("ChannelPrivateError")
        with pytest.raises(Problem, match="would not let the bot read the channel: Telegram refused \\(ChannelPrivateError\\)"):
            await look(app, "Black Clover", 2, 8)
        await app.db.close()

    run(go())


def test_a_telegram_that_keeps_failing_is_a_problem_too(tmp_path, monkeypatch):
    async def go():
        app, black = await make_series(tmp_path)
        black_clover(black)
        monkeypatch.setattr(replace_engine, "STUCK_WAITS", ())
        black.fail["GetMessagesRequest"] = ValueError("Request was unsuccessful 6 time(s)")
        with pytest.raises(Problem, match="Telegram kept failing"):
            await look(app, "Black Clover", 2, 8)
        await app.db.close()

    run(go())
