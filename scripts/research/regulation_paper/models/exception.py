from __future__ import annotations

# Standard Library Imports.
from typing import List


class StudyModelError(ValueError):
    """Base class for every validation error of the study's models (its YAML, the database rows and its results).

    Attributes:
        message (str): Human-readable description of the error.

    Notes:
        It is a `ValueError`, so pydantic reports it as a `ValidationError` when raised by a validator.
    """

    def __init__(self, message: str) -> None:
        """Initialize the error.

        Args:
            message (str): Human-readable description of the error.
        """
        self.message = message
        super().__init__(message)


class InvalidStudyTextError(StudyModelError):
    """Raised when a value is not a text of the expected length.

    Attributes:
        kind (str): What the text is.
        value (str): The rejected value (shortened).
        expected (str): What is expected.
    """

    def __init__(self, kind: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What the text is.
            value (str): The rejected value.
            expected (str): What is expected.
        """
        self.kind, self.value, self.expected = kind, value[:120], expected
        super().__init__(f"The {kind} {self.value!r} is invalid: {expected} expected.")


class InvalidStudyNumberError(StudyModelError):
    """Raised when a value is not a finite number in the expected range.

    Attributes:
        kind (str): What the number is.
        value (str): The rejected value.
        expected (str): What is expected.
    """

    def __init__(self, kind: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What the number is.
            value (str): The rejected value.
            expected (str): What is expected.
        """
        self.kind, self.value, self.expected = kind, value[:120], expected
        super().__init__(f"The {kind} {self.value!r} is invalid: {expected} expected.")


class InvalidStudyChoiceError(StudyModelError):
    """Raised when a value is not one of the allowed ones (an enum value).

    Attributes:
        kind (str): What the value is.
        value (str): The rejected value.
        choices (List[str]): The allowed values.
    """

    def __init__(self, kind: str, value: str, choices: List[str]) -> None:
        """Initialize the error.

        Args:
            kind (str): What the value is.
            value (str): The rejected value.
            choices (List[str]): The allowed values.
        """
        self.kind, self.value, self.choices = kind, value[:120], choices
        super().__init__(f"The {kind} {self.value!r} is unknown: one of {', '.join(choices)} expected.")


class InvalidStudyDateError(StudyModelError):
    """Raised when a value is not a date or a date-time.

    Attributes:
        kind (str): What the date is.
        value (str): The rejected value.
    """

    def __init__(self, kind: str, value: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What the date is.
            value (str): The rejected value.
        """
        self.kind, self.value = kind, value[:120]
        super().__init__(f"The {kind} {self.value!r} is not a date: an ISO 8601 date expected.")


class InvalidStudyFlagError(StudyModelError):
    """Raised when a value is not a boolean.

    Attributes:
        kind (str): What the flag is.
        value (str): The rejected value.
    """

    def __init__(self, kind: str, value: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What the flag is.
            value (str): The rejected value.
        """
        self.kind, self.value = kind, value[:120]
        super().__init__(f"The {kind} {self.value!r} is not a boolean.")


class InvalidStudyListError(StudyModelError):
    """Raised when a value is not a list, or a mapping, of the expected items.

    Attributes:
        kind (str): What the collection is.
        expected (str): What is expected.
    """

    def __init__(self, kind: str, expected: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What the collection is.
            expected (str): What is expected.
        """
        self.kind, self.expected = kind, expected
        super().__init__(f"The {kind} are invalid: {expected} expected.")


class InvalidStudyFieldError(StudyModelError):
    """Base class of the errors raised when a field of a study model is not what is expected.

    Attributes:
        model (str): The model, e.g. `price row`.
        field (str): The field.
        value (str): The rejected value (shortened).
        expected (str): What the field expects.
    """

    def __init__(self, model: str, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            model (str): The model.
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        self.model, self.field, self.value, self.expected = model, field, value[:120], expected
        super().__init__(f"The {model} {field} must be {expected} (got {self.value!r}).")


class InvalidProfileCostError(InvalidStudyFieldError):
    """Raised when a field of the monthly cost of a use case at a provider is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("use case cost", field, value, expected)


class InvalidProfileCostSetError(InvalidStudyFieldError):
    """Raised when a field of the use case costs of a day is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("use case cost set", field, value, expected)


class InvalidMetricValueError(InvalidStudyFieldError):
    """Raised when a field of a provider metric read from the database is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("provider metric", field, value, expected)


class InvalidPriceRowError(InvalidStudyFieldError):
    """Raised when a field of a stored price read from the database is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("price row", field, value, expected)


class InvalidShareValueError(InvalidStudyFieldError):
    """Raised when a field of a market share read from the database is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("market share", field, value, expected)


class InvalidUsageItemError(InvalidStudyFieldError):
    """Raised when a field of an item of a use case is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("usage item", field, value, expected)


class InvalidUsageProfileError(InvalidStudyFieldError):
    """Raised when a field of a use case read from the database is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("use case", field, value, expected)


class InvalidFreeAllowanceError(InvalidStudyFieldError):
    """Raised when a field of a free monthly volume of an offer (`conf/offers.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("free allowance", field, value, expected)


class InvalidOfferCatalogError(InvalidStudyFieldError):
    """Raised when a field of the offer catalogue (`conf/offers.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("offer catalogue", field, value, expected)


class InvalidOfferSpecError(InvalidStudyFieldError):
    """Raised when a field of an offer of the offer catalogue (`conf/offers.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("offer", field, value, expected)


class InvalidClaimSpecError(InvalidStudyFieldError):
    """Raised when a field of a claim of the paper (`conf/claims.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("claim", field, value, expected)


class InvalidEventMarkerError(InvalidStudyFieldError):
    """Raised when a field of a dated policy event (`conf/claims.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("policy event", field, value, expected)


class InvalidPaperSpecError(InvalidStudyFieldError):
    """Raised when a field of the paper (`conf/claims.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("paper", field, value, expected)


class InvalidItemPriceError(InvalidStudyFieldError):
    """Raised when a field of the cheapest price of a use case item at a provider is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("item price", field, value, expected)


class InvalidUsdRateError(InvalidStudyFieldError):
    """Raised when a field of an exchange rate to the US dollar is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("exchange rate", field, value, expected)


class InvalidClaimResultError(InvalidStudyFieldError):
    """Raised when a field of the result of a claim's check is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("claim result", field, value, expected)


class InvalidEvidenceBarError(InvalidStudyFieldError):
    """Raised when a field of a bar of a claim's chart is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("evidence bar", field, value, expected)


class InvalidEvidenceSeriesError(InvalidStudyFieldError):
    """Raised when a field of a dated series of a claim's chart is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("evidence series", field, value, expected)


class InvalidVerdictCountError(InvalidStudyFieldError):
    """Raised when a field of the count of the claims with a verdict is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("verdict count", field, value, expected)


class InvalidProviderInfoError(InvalidStudyFieldError):
    """Raised when a field of how a provider is shown (`conf/providers.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("provider", field, value, expected)


class InvalidProviderDirectoryError(InvalidStudyFieldError):
    """Raised when a field of the provider directory (`conf/providers.yaml`) is not what is expected.

    Attributes:
        field (str): The field.
        value (str): The rejected value.
        expected (str): What the field expects.
    """

    def __init__(self, field: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            field (str): The field.
            value (str): The rejected value.
            expected (str): What the field expects.
        """
        super().__init__("provider directory", field, value, expected)
