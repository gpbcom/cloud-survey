from __future__ import annotations


class EcosystemError(Exception):
    """Base class for every error of the ecosystem-cooperation analysis.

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


class EcosystemFileError(EcosystemError):
    """Raised when the ecosystem-cooperation configuration or its help file cannot be read or is invalid.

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
        super().__init__(f"The ecosystem-cooperation file {path} is unusable: {reason}")
