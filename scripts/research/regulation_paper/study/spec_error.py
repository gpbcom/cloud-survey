from __future__ import annotations


class SpecError(Exception):
    """Raised when a study file (`claims.yaml`, `offers.yaml`) cannot be read or does not describe what it should.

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
