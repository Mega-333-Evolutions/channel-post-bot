"""app/login.py: a login that Telegram does not answer, throttles or refuses - cut off, waited out, retried, and said in the log."""
import asyncio
import logging
import struct

import pytest
from telethon import errors

from app import login
from app.login import log_in

TOKEN = "123456:ABCdefGHIjklMNOpqrSTUvwxYZ"


class Client:
    """What log_in() uses of the connection: start(), disconnect() and the flood wait limit. The script is what each start() does:
    "ok" works, "hang" is never answered, an exception is raised."""

    def __init__(self, *script, disconnect_error=None, disconnect_hangs=False):
        self.script = list(script)
        self.flood_sleep_threshold = 60
        self.started = []  # (the token, the flood wait limit during that attempt)
        self.closed = 0
        self.disconnect_error = disconnect_error
        self.disconnect_hangs = disconnect_hangs

    async def start(self, bot_token=None):
        self.started.append((bot_token, getattr(self, "flood_sleep_threshold", None)))
        step = self.script.pop(0)
        if step == "hang":
            await asyncio.Event().wait()
        if isinstance(step, BaseException):
            raise step

    async def disconnect(self):
        self.closed += 1
        if self.disconnect_hangs:
            await asyncio.Event().wait()
        if self.disconnect_error:
            raise self.disconnect_error


def flood(seconds):
    return errors.FloodWaitError(request=None, capture=seconds)


def attempt(client, **kw):
    """Logs in and returns the pauses it made (they are not really slept)."""
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    kw.setdefault("attempt_seconds", 0.05)
    asyncio.run(log_in(client, TOKEN, sleep=sleep, **kw))
    return slept


def warnings_of(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_login_that_works_is_one_call():
    c = Client("ok")
    assert attempt(c) == []
    assert c.started == [(TOKEN, 0)] and c.closed == 0
    assert c.flood_sleep_threshold == 60  # Telethon's own limit is back once the bot is in


def test_a_login_nobody_answers_is_cut_off_and_tried_again(caplog):
    c = Client("hang", "ok")
    with caplog.at_level(logging.INFO):
        slept = attempt(c)
    assert len(c.started) == 2 and c.closed == 1 and slept == [login.FIRST_PAUSE]
    assert warnings_of(caplog) == ["Telegram did not answer within 0.05 seconds (attempt 1): closing the connection and trying again"]


def test_every_attempt_is_in_the_log(caplog):
    c = Client("hang", "hang", "ok")
    with caplog.at_level(logging.INFO):
        attempt(c)
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.INFO] == [
        "logging in to Telegram (attempt 1)", "logging in to Telegram (attempt 2)", "logging in to Telegram (attempt 3)",
    ]


def test_the_time_for_an_attempt_is_a_minute():
    assert login.ATTEMPT_SECONDS == 60.0  # (a login takes a second or two; Telethon's own flood sleeps are 60 seconds at most each)


def test_a_flood_wait_is_waited_out_once_and_the_time_is_in_the_log(caplog):
    c = Client(flood(30), "ok")
    with caplog.at_level(logging.INFO):
        slept = attempt(c)
    assert slept == [31] and len(c.started) == 2 and c.closed == 0  # (the connection is fine: it is not closed)
    assert warnings_of(caplog) == [
        "Telegram asks the bot to wait 31 seconds before it logs in again (it logged in too often lately): waiting"
    ]


def test_a_flood_wait_of_nothing_still_waits_a_moment():
    assert attempt(Client(flood(0), "ok")) == [2]


def test_the_flood_wait_for_premium_accounts_is_waited_out_too():
    c = Client(errors.FloodPremiumWaitError(request=None, capture=9), "ok")
    assert attempt(c) == [10] and len(c.started) == 2


def test_a_failing_connection_is_retried_after_pauses_that_grow(caplog):
    broken = errors.InvalidBufferError(struct.pack("<i", -429))
    c = Client(ConnectionError("down"), OSError("reset"), EOFError("eof"), broken, "ok")
    with caplog.at_level(logging.INFO):
        slept = attempt(c)
    assert slept == [2, 4, 8, 16] and c.closed == 4 and len(c.started) == 5
    texts = warnings_of(caplog)
    assert len(texts) == 4 and "(ConnectionError: down)" in texts[0] and "trying again in 2 seconds" in texts[0]
    assert "(InvalidBufferError:" in texts[3] and "trying again in 16 seconds" in texts[3]


def test_the_pauses_stop_growing_at_a_minute():
    c = Client(*[ConnectionError("down")] * 8, "ok")
    assert attempt(c) == [2, 4, 8, 16, 32, 60, 60, 60]


def test_the_pause_starts_over_after_a_flood_wait():
    c = Client(ConnectionError("a"), ConnectionError("b"), flood(5), ConnectionError("c"), "ok")
    assert attempt(c) == [2, 4, 6, 2]


def test_a_refused_token_is_raised_at_once_not_retried():
    c = Client(errors.AccessTokenInvalidError(request=None), "ok")
    with pytest.raises(errors.AccessTokenInvalidError):
        attempt(c)
    assert len(c.started) == 1 and c.closed == 0 and c.flood_sleep_threshold == 60


def test_anything_else_is_raised_as_it_is():
    c = Client(RuntimeError("boom"), "ok")
    with pytest.raises(RuntimeError, match="boom"):
        attempt(c)
    assert len(c.started) == 1 and c.flood_sleep_threshold == 60


def test_stopping_the_bot_while_it_waits_for_telegram_ends_it():
    c = Client("hang")

    async def go():
        task = asyncio.ensure_future(log_in(c, TOKEN, attempt_seconds=30))
        await asyncio.sleep(0.05)
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(go())
    assert len(c.started) == 1 and c.flood_sleep_threshold == 60


def test_a_connection_that_cannot_be_closed_does_not_matter():
    c = Client("hang", "ok", disconnect_error=RuntimeError("already gone"))
    attempt(c)
    assert len(c.started) == 2


def test_a_connection_that_never_closes_does_not_matter_either(monkeypatch):
    monkeypatch.setattr(login, "CLOSE_SECONDS", 0.05)
    c = Client("hang", "ok", disconnect_hangs=True)
    attempt(c)
    assert len(c.started) == 2 and c.closed == 1


def test_a_connection_without_a_flood_limit_is_logged_in_too():
    c = Client("ok")
    del c.flood_sleep_threshold
    assert attempt(c) == [] and len(c.started) == 1 and not hasattr(c, "flood_sleep_threshold")
