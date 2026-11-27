from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from pathlib import Path
from typing import ClassVar, Final, Tuple, Type

# Third Party Imports.
import anthropic
import openai
from langchain_core.exceptions import LangChainException
from pydantic import ValidationError


class LLMError(Exception):
    """Base class for every error of the language model layer.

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


class LLMConfigurationFileError(LLMError):
    """Raised when the language model settings file cannot be loaded.

    Attributes:
        path (Path): The settings file.
        reason (str): Why it cannot be loaded.
    """

    def __init__(self, path: Path, reason: str) -> None:
        """Initialize the error.

        Args:
            path (Path): The settings file.
            reason (str): Why it cannot be loaded.
        """
        self.path = path
        self.reason = reason
        super().__init__(f"The language model settings {path} cannot be loaded: {reason}.")


class UnsupportedLLMProviderError(LLMError):
    """Raised when a model names a provider no client is built for.

    Attributes:
        provider (str): The provider.
    """

    def __init__(self, provider: str) -> None:
        """Initialize the error.

        Args:
            provider (str): The provider.
        """
        self.provider = provider
        super().__init__(f"No language model client for the provider {provider!r}.")


class LLMBudgetExceededError(LLMError):
    """Raised when the language model calls already spent their budget.

    Attributes:
        spent (Decimal): What the recorded calls cost.
        ceiling (Decimal): The budget ceiling.
        currency (str): The currency of both.
    """

    def __init__(self, spent: Decimal, ceiling: Decimal, currency: str) -> None:
        """Initialize the error.

        Args:
            spent (Decimal): What the recorded calls cost.
            ceiling (Decimal): The budget ceiling.
            currency (str): The currency of both.
        """
        self.spent = spent
        self.ceiling = ceiling
        self.currency = currency
        super().__init__(f"The language model budget is spent: {spent:.4f} of {ceiling:.2f} {currency}.")


class LLMResponseError(LLMError):
    """Raised when a language model answer cannot be used (refused, truncated or not of the expected shape).

    Attributes:
        task (str): The task of the call.
        reason (str): Why the answer cannot be used.
    """

    def __init__(self, task: str, reason: str) -> None:
        """Initialize the error.

        Args:
            task (str): The task of the call.
            reason (str): Why the answer cannot be used.
        """
        self.task = task
        self.reason = reason
        super().__init__(f"The {task} answer cannot be used: {reason}.")


class LLMAccountError(LLMError):
    """Raised when the provider refuses the account itself (key refused, credit or quota spent): every call would fail.

    Attributes:
        REFUSED (ClassVar[Tuple[Type[Exception], ...]]): The errors refusing the key or its access.
        SPENT (ClassVar[Tuple[str, ...]]): The words of the provider's answer telling the account has no credit left
            (Anthropic answers 400, OpenAI 429).
        task (str): The task of the call.
        reason (str): The provider's answer.

    Notes:
        The tasks stop at the first such answer instead of recording each batch as failed: a batch is tried three
        times at most, and an account refused would otherwise spend the attempts of every batch for nothing.
    """

    REFUSED: ClassVar[Tuple[Type[Exception], ...]] = (
        anthropic.AuthenticationError,
        anthropic.PermissionDeniedError,
        openai.AuthenticationError,
        openai.PermissionDeniedError,
    )
    SPENT: ClassVar[Tuple[str, ...]] = ("credit balance is too low", "insufficient_quota")

    def __init__(self, task: str, reason: str) -> None:
        """Initialize the error.

        Args:
            task (str): The task of the call.
            reason (str): The provider's answer.
        """
        self.task = task
        self.reason = reason
        super().__init__(f"The provider refuses the account of the {task} model, the task stops: {reason}")

    ############################
    # Publicly Exposed Methods #
    ############################

    @classmethod
    def refuses(cls, error: Exception) -> bool:
        """Tell whether a call failed because of the account (key, credit or quota), not of the call.

        Args:
            error (Exception): The error of the call.

        Returns:
            bool: Whether every next call would fail the same way.
        """
        if isinstance(error, cls.REFUSED):
            return True
        spent = isinstance(error, (anthropic.BadRequestError, openai.RateLimitError))
        return spent and any(words in str(error) for words in cls.SPENT)


# The errors of a call which only skip its batch (logged, the batch is tried again later), unless
# `LLMAccountError.refuses` them: then the task stops.
CALL_ERRORS: Final[Tuple[Type[Exception], ...]] = (
    anthropic.APIError,
    openai.APIError,
    LangChainException,
    ValidationError,
    LLMResponseError,
)
