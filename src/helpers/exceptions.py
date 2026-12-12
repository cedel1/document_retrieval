"""Shared exception types for configuration, retrieval, and cancellation."""

import signal


class CertificateValidationError(ValueError):
    """A certificate verification failure already reported to the user."""


class ConfigError(ValueError):
    """Raised when the configuration file is missing, unreadable or invalid."""


class DownloadCancelled(Exception):
    """Orchestration stopped without treating skipped pages as download failures."""

    def __init__(self, signal_number: int = signal.SIGINT) -> None:
        super().__init__("Download processing cancelled")
        self.exit_code = 128 + signal_number
