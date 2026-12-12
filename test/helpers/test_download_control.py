"""Tests for cancellation lifetime, signal ownership, and orchestration pacing."""

import os
import signal
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from contextvars import copy_context
from unittest.mock import patch

import pytest

from src.helpers.download_control import (
    check_cancelled,
    download_session,
    random_delay,
)
from src.helpers.exceptions import DownloadCancelled
from test.helpers.fixtures import delay_clock, waiting_session


def test_random_delay_should_use_integer_delay_and_sleep(delay_clock):
    random_delay(1, 10)

    delay_clock.randint.assert_called_once_with(1, 10)
    delay_clock.sleep.assert_called_once_with(3)


def test_random_delay_should_not_sleep_when_disabled(delay_clock):
    random_delay(0, 0)

    delay_clock.sleep.assert_not_called()
    delay_clock.randint.assert_not_called()


@pytest.mark.parametrize("minimum, maximum", [(1.0, 2), (True, 2), (1, 2.5), (-1, 2), (3, 2)])
def test_random_delay_should_reject_invalid_bounds(minimum, maximum):
    with pytest.raises(ValueError, match="non-negative integers"):
        random_delay(minimum, maximum)


@pytest.mark.parametrize("minimum, maximum", [(0, 0), (2, 4)])
def test_random_delay_should_not_start_a_wait_after_cancellation(minimum, maximum, delay_clock):
    with download_session() as session:
        session.cancel()
        with pytest.raises(DownloadCancelled):
            random_delay(minimum, maximum)

    delay_clock.sleep.assert_not_called()
    delay_clock.randint.assert_not_called()


def test_random_delay_should_use_the_current_session(delay_clock):
    with download_session() as session, patch.object(session, "wait") as wait:
        random_delay(2, 4)

    wait.assert_called_once_with(3)
    delay_clock.sleep.assert_not_called()


def test_wait_should_wake_on_cancellation(waiting_session):
    waiting_session.session.cancel()

    with pytest.raises(DownloadCancelled):
        waiting_session.future.result(timeout=5)


def test_poll_should_broadcast_recorded_signals_to_waiting_workers(waiting_session):
    waiting_session.session.request_stop(signal.SIGINT)
    waiting_session.session.poll()

    with pytest.raises(DownloadCancelled):
        waiting_session.future.result(timeout=5)


@pytest.mark.parametrize("repetitions", [1, 3])
def test_request_stop_should_remain_graceful_on_repeated_interrupts(repetitions, caplog):
    with download_session() as session:
        for _ in range(repetitions):
            session.request_stop(signal.SIGINT)
            session.poll()
        with pytest.raises(DownloadCancelled) as cancelled:
            check_cancelled()

    assert cancelled.value.exit_code == 130
    assert caplog.text.count("Stopping downloads;") == 1


def test_request_stop_should_preserve_the_first_signal():
    with download_session() as session:
        session.request_stop(signal.SIGTERM)
        session.request_stop(signal.SIGINT)
        with pytest.raises(DownloadCancelled) as cancelled:
            check_cancelled()

    assert cancelled.value.exit_code == 143


@pytest.mark.parametrize("fails", [False, True])
def test_download_session_should_restore_context_after_exit(fails):
    with pytest.raises(RuntimeError) if fails else nullcontext():
        with download_session() as session:
            session.cancel()
            if fails:
                raise RuntimeError("session failed")

    check_cancelled()


@pytest.mark.parametrize("fails", [False, True])
def test_download_session_should_restore_signal_handlers_after_exit(fails):
    signals = [signal.SIGINT] if os.name == "nt" else [signal.SIGINT, signal.SIGTERM]
    handlers = {signal_number: signal.getsignal(signal_number) for signal_number in signals}

    with pytest.raises(RuntimeError) if fails else nullcontext():
        with download_session():
            if fails:
                raise RuntimeError("session failed")

    assert {signal_number: signal.getsignal(signal_number) for signal_number in signals} == handlers


@pytest.mark.parametrize(
    "os_name, signals",
    [("nt", [signal.SIGINT]), ("posix", [signal.SIGINT, signal.SIGTERM])],
)
def test_download_session_should_install_only_supported_signal_handlers(os_name, signals):
    with (
        patch("src.helpers.download_control.os.name", os_name),
        patch("src.helpers.download_control.signal.signal", return_value=signal.SIG_DFL) as install,
    ):
        with download_session() as session:
            installed = [call.args for call in install.call_args_list]

    assert installed == [(signal_number, session.request_stop) for signal_number in signals]


def test_download_session_should_isolate_nested_cancellation():
    with download_session() as outer:
        outer.cancel()
        with download_session():
            check_cancelled()
        with pytest.raises(DownloadCancelled):
            check_cancelled()


def test_download_session_should_not_install_handlers_in_worker_threads():
    def run():
        with download_session() as session:
            session.cancel()
            check_cancelled()

    with patch("src.helpers.download_control.signal.signal") as install, ThreadPoolExecutor(max_workers=1) as executor:
        with pytest.raises(DownloadCancelled):
            executor.submit(run).result(timeout=5)

    install.assert_not_called()


def test_check_cancelled_should_observe_the_session_in_a_copied_worker_context():
    with download_session() as session, ThreadPoolExecutor(max_workers=1) as executor:
        session.cancel()
        future = executor.submit(copy_context().run, check_cancelled)
        with pytest.raises(DownloadCancelled):
            future.result(timeout=5)
