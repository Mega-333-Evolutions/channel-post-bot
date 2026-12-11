"""Logging the bot in to Telegram: a login that goes nowhere is cut off and tried again, and the log says why.

Telethon waits for Telegram's answer without any limit and keeps quiet while it does (a flood wait is slept off at a
log level that is switched off here), so a login that Telegram never answers or that it throttles looks like a bot that
started and then did nothing, with nothing in the log. Here every attempt is timed, every reason is logged, and a
throttled login is waited out once instead of being hammered (or ending the bot, which would start it again at once).
"""
from __future__ import annotations

import asyncio
import logging

from telethon import errors

log = logging.getLogger(__name__)

ATTEMPT_SECONDS = 60.0  # a login takes a second or two; this is for the one that never gets an answer
FIRST_PAUSE = 2.0  # between two attempts; doubles each time
LONGEST_PAUSE = 60.0
CLOSE_SECONDS = 10.0  # for closing a connection that went nowhere

# what a login that did not work out because of the connection looks like (the account and the token are fine)
_CONNECTION = (OSError, EOFError, errors.InvalidBufferError)  # (OSError is also what a timeout is)


async def _close(client) -> None:
    """Closes what an attempt that went nowhere left open. Never raises."""
    try:
        await asyncio.wait_for(client.disconnect(), CLOSE_SECONDS)
    except Exception:  # noqa: BLE001 - (a timeout too) all that matters is that the next attempt starts clean
        pass


async def log_in(client, bot_token: str, *, attempt_seconds: float = ATTEMPT_SECONDS, sleep=asyncio.sleep) -> None:
    """client.start(bot_token=...), repeated until it works.

    * An attempt that is not answered within `attempt_seconds` is cut off and the connection is closed and opened again.
    * A flood wait ("you logged in too often") is waited out here, once, with the time in the log.
    * A connection that fails is retried, after a pause that grows to a minute.
    * Everything else (a wrong token, a wrong api id...) is raised at once: waiting would not help.
    """
    threshold = getattr(client, "flood_sleep_threshold", None)
    if threshold is not None:
        client.flood_sleep_threshold = 0  # so that a flood wait comes up here, where it is logged, instead of being slept silently
    pause = FIRST_PAUSE
    attempt = 0
    try:
        while True:
            attempt += 1
            log.info("logging in to Telegram (attempt %d)", attempt)
            try:
                await asyncio.wait_for(client.start(bot_token=bot_token), attempt_seconds)
                return
            except (errors.FloodWaitError, errors.FloodPremiumWaitError) as e:
                wait = max(int(e.seconds), 1) + 1
                log.warning(
                    "Telegram asks the bot to wait %d seconds before it logs in again (it logged in too often lately): waiting",
                    wait,
                )
                await sleep(wait)
                pause = FIRST_PAUSE
                continue
            except asyncio.TimeoutError:
                log.warning(
                    "Telegram did not answer within %g seconds (attempt %d): closing the connection and trying again",
                    attempt_seconds, attempt,
                )
            except _CONNECTION as e:
                log.warning(
                    "could not log in to Telegram, the connection failed (%s: %s): trying again in %d seconds",
                    type(e).__name__, str(e)[:150], pause,
                )
            await _close(client)
            await sleep(pause)
            pause = min(pause * 2, LONGEST_PAUSE)
    finally:
        if threshold is not None:
            client.flood_sleep_threshold = threshold
