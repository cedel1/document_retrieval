"""Session-scoped cooperative cancellation and pacing for page orchestration."""

from __future__ import annotations

import logging
import os
import random
import signal
import time
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Event, current_thread, main_thread
from types import FrameType
from typing import Iterator

from src.helpers.validators import is_non_negative_int

logger = logging.getLogger(__name__)

_current_session: ContextVar[DownloadSession | None] = ContextVar("download_session", default=None)


class DownloadCancelled(Exception):
    """Orchestration stopped without treating skipped pages as download failures."""

    def __init__(self, signum: int = signal.SIGINT) -> None:
        super().__init__("Download processing cancelled")
        self.exit_code = 128 + signum


class DownloadSession:
    """Share cancellation between the coordinator and its library contexts."""

    def __init__(self) -> None:
        self._cancelled = Event()
        self._signal_number: int | None = None

    @property
    def cancelled(self) -> bool:
        """Include signal requests that the coordinator has not broadcast yet."""
        return self._signal_number is not None or self._cancelled.is_set()

    def request_stop(self, signum: int, _frame: FrameType | None = None) -> None:
        """Record a signal without taking locks or interrupting an active page."""
        if self._signal_number is None:
            self._signal_number = signum

    def cancel(self) -> None:
        """Wake delayed workers; further requests leave graceful shutdown unchanged."""
        if not self._cancelled.is_set():
            self._cancelled.set()
            logger.warning(
                "Stopping downloads; waiting for active pages to finish. Further interrupts will not force exit."
            )

    def poll(self) -> None:
        """Broadcast signal requests outside the signal handler."""
        if self._signal_number is not None:
            self.cancel()

    def check_cancelled(self) -> None:
        """Stop orchestration at a safe boundary, preserving the interruption status."""
        if self.cancelled:
            raise DownloadCancelled(self._signal_number or signal.SIGINT)

    def wait(self, seconds: int) -> None:
        """Wait before an attempt, or skip it when the session is cancelled."""
        self.check_cancelled()
        self._cancelled.wait(seconds)
        self.check_cancelled()


@contextmanager
def download_session() -> Iterator[DownloadSession]:
    """Bind cancellation to this run and restore context and main-thread handlers."""
    session = DownloadSession()
    token = _current_session.set(session)
    previous_handlers = {}
    try:
        if current_thread() is main_thread():
            signals = (signal.SIGINT,) if os.name == "nt" else (signal.SIGINT, signal.SIGTERM)
            for signum in signals:
                previous_handlers[signum] = signal.signal(signum, session.request_stop)
        yield session
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)
        _current_session.reset(token)


def check_cancelled() -> None:
    """Check the current session without adding cancellation arguments to models."""
    session = _current_session.get()
    if session is not None:
        session.check_cancelled()


def random_delay(min_seconds: int = 1, max_seconds: int = 10) -> None:
    """Apply one cancellable random delay before a page attempt."""
    check_cancelled()
    if not is_non_negative_int(min_seconds) or not is_non_negative_int(max_seconds) or min_seconds > max_seconds:
        raise ValueError("Download delays must be non-negative integers with minimum <= maximum")
    delay = random.randint(min_seconds, max_seconds) if max_seconds else 0
    if max_seconds:
        logger.info("Waiting %d seconds before next download...", delay)
    session = _current_session.get()
    if session is not None:
        session.wait(delay)
    elif max_seconds:
        time.sleep(delay)
