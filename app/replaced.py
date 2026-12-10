"""The notice under an episode that was replaced: "Episode 04 has been replaced with the English dub".

The autorename bot asks for it ("Announce the replaced episode" in the communication chat, see ``dbpublish``) after it replaced an episode -
its link or its file - and the owner said the subscribers are to be told.  The notice is a message of its own, a reply to the post that has
the episode.

A channel keeps at most one.  It is deleted when this bot posts something new in the channel (an episode published by itself or by hand,
an ``/autopost`` series) and when another episode of the channel is replaced, so notices do not pile up under the posts.

Where the notice is lives in the settings, one entry per channel, so that the deletion works after a restart as well.  The sync is told to
leave the notice out of My posts: it is not a post of the owner.
"""
from __future__ import annotations

import html
import logging
from typing import List, Tuple

from .repost_engine import delete_batch
from .tgutil import peer_of
from .userbot import delete_problem_text

log = logging.getLogger(__name__)

DEFAULT_NOTICE = "🔄 <b>Episode {episode} has been replaced</b> with the English dub.\nIf you downloaded it before, please download it again."
NOTICE_MAX = 1000  # characters of REPLACED_NOTICE (Telegram HTML)


def setting_key(ch) -> str:
    return f"notice:{ch.id}"


def notice_text(template: str, episode: str) -> str:
    """The text of the notice, in Telegram's HTML: the owner's REPLACED_NOTICE or the default, with ``{episode}`` filled in."""
    return (template or DEFAULT_NOTICE).replace("{episode}", html.escape(episode or "", quote=False))


async def remembered(ctx, ch) -> List[int]:
    """The messages of the channel that are notices of this bot (normally one)."""
    saved = await ctx.db.get_setting(setting_key(ch)) or {}
    return [i for i in saved.get("ids") or [] if isinstance(i, int) and i > 0]


async def send_notice(ctx, ch, post_id: int, episode: str) -> int:
    """Post the notice as a reply to ``post_id`` of the channel and remember it; its message id.  Raises what Telegram raises when it refuses."""
    sent = await ctx.client.send_message(
        peer_of(ch), notice_text(ctx.cfg.replaced_notice, episode), reply_to=post_id, parse_mode="html", link_preview=False
    )
    mid = int(sent.id)
    ctx.sync_ignore.add((ch.id, mid))  # not a post of the owner: the sync must not bring it into My posts
    await ctx.db.ignore_post(ch.id, mid)
    await ctx.db.set_setting(setting_key(ch), {"ids": [*await remembered(ctx, ch), mid]})
    return mid


async def clear_notice(ctx, ch) -> Tuple[int, str]:
    """Delete the notice of the channel, when it has one: ``(how many were deleted, why the others were not - empty when all are gone)``.

    The userbot takes over where Telegram refuses the bot (an old message), as everywhere else.  It never raises: it is done next to
    something else (a new post, another replacement) that must not fail because of it; what could not be deleted stays remembered, so
    the next time tries again."""
    try:
        ids = await remembered(ctx, ch)
        if not ids:
            return 0, ""
        fallback, deleter = await ctx.userbot.fallback_for(ch) if ctx.userbot is not None else (None, None)
        try:
            out = await delete_batch(ctx.client, peer_of(ch), ids, fallback)
        finally:
            if deleter is not None:
                await deleter.close()
        gone = [i for i in ids if i in out.gone]
        left = [i for i in ids if i not in out.gone]
        if gone:
            await ctx.db.forget_posts(ch.id, gone)  # the "forgotten on purpose" marks go with them
            ctx.sync_ignore.difference_update({(ch.id, i) for i in gone})
        if left:
            await ctx.db.set_setting(setting_key(ch), {"ids": left})
            return len(gone), delete_problem_text(
                ctx.userbot, bot_error=out.bot_error, fallback_error=out.fallback_error, tried=out.tried_userbot
            )
        await ctx.db.delete_setting(setting_key(ch))
        return len(gone), ""
    except Exception as e:  # noqa: BLE001
        log.warning("could not delete the notice of channel %s: %s: %s", ch.id, type(e).__name__, e)
        return 0, f"{type(e).__name__}: {str(e)[:120]}"
