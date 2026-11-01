from __future__ import annotations


class ArchiveError(Exception):
    """Base class for every error of the price-archive survey and backfill.

    Attributes:
        message (str): Human-readable description of the error.
    """

    def __init__(self, message: str) -> None:
        """Initialize the error.

        Args:
            message (str): Human-readable description of the error.
        """
        self.message = message
        super().__init__(message)


class ArchiveFileError(ArchiveError):
    """Raised when the price-archive configuration or survey file cannot be read, written or is invalid.

    Attributes:
        path (str): The file.
        reason (str): What is wrong with it.
    """

    def __init__(self, path: str, reason: str) -> None:
        """Initialize the error.

        Args:
            path (str): The file.
            reason (str): What is wrong with it.
        """
        self.path, self.reason = path, reason
        super().__init__(f"The price-archive file {path} is unusable: {reason}")
