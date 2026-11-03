from __future__ import annotations


class PricingError(Exception):
    """Base class for every error of the price-history analysis.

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


class PricingFileError(PricingError):
    """Raised when the price-history configuration or its help file cannot be read or is invalid.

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
        super().__init__(f"The price-history file {path} is unusable: {reason}")


class BenchmarkSourceError(PricingError):
    """Raised when an outside price source of the benchmark cannot be read or understood.

    Attributes:
        source (str): The source.
        reason (str): What went wrong.
    """

    def __init__(self, source: str, reason: str) -> None:
        """Initialize the error.

        Args:
            source (str): The source.
            reason (str): What went wrong.
        """
        self.source, self.reason = source, reason
        super().__init__(f"The price source {source} cannot be benchmarked: {reason}")
