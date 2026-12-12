"""Fixtures for scoped download cancellation and pacing tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.helpers.download_control import DownloadSession


@pytest.fixture
def delay_clock():
    """Control random delays without spending wall-clock time in unit tests."""
    with (
        patch("src.helpers.download_control.random.randint", return_value=3) as randint,
        patch("src.helpers.download_control.time.sleep") as sleep,
    ):
        yield SimpleNamespace(randint=randint, sleep=sleep)


@pytest.fixture
def waiting_session():
    """Start a real session wait and always release its worker during teardown."""
    cancelled = Event()
    waiting = Event()
    original_wait = cancelled.wait

    def wait(seconds):
        waiting.set()
        return original_wait(seconds)

    with (
        patch("src.helpers.download_control.Event", return_value=cancelled),
        patch.object(cancelled, "wait", side_effect=wait),
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        session = DownloadSession()
        future = executor.submit(session.wait, 60)
        try:
            assert waiting.wait(timeout=5)
            yield SimpleNamespace(session=session, future=future)
        finally:
            session.cancel()
