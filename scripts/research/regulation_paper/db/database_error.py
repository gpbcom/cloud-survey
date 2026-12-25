from __future__ import annotations


class DatabaseError(Exception):
    """Raised when the cloud-survey database cannot be reached or a query fails.

    Attributes:
        message (str): What went wrong.
    """

    def __init__(self, message: str) -> None:
        """Initialize the error.

        Args:
            message (str): What went wrong.
        """
        self.message = message
        super().__init__(message)
