from __future__ import annotations


class PricingModelError(ValueError):
    """Base class for every validation error of the price-history configuration and results.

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


class InvalidPricingValueError(PricingModelError):
    """Raised when a value of the price-history configuration is malformed.

    Attributes:
        kind (str): What the value is, e.g. `year`.
        value (str): The rejected value.
        expected (str): The expected format.
    """

    def __init__(self, kind: str, value: str, expected: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What the value is.
            value (str): The rejected value.
            expected (str): The expected format.
        """
        self.kind, self.value, self.expected = kind, value[:120], expected
        super().__init__(f"The {kind} {self.value!r} is malformed: {expected} is expected.")


class DuplicatePricingEntryError(PricingModelError):
    """Raised when the price-history configuration or its help names an entry twice.

    Attributes:
        kind (str): What is duplicated, e.g. `pair`.
        key (str): The duplicated key.
    """

    def __init__(self, kind: str, key: str) -> None:
        """Initialize the error.

        Args:
            kind (str): What is duplicated.
            key (str): The duplicated key.
        """
        self.kind, self.key = kind, key
        super().__init__(f"The {kind} {key!r} is listed twice.")


class InvalidPricingFieldError(PricingModelError):
    """Base class of the errors raised when a field of a price model is not what is expected.

    Attributes:
        model (str): The model, e.g. `region location`.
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


class InvalidCountryLocationError(InvalidPricingFieldError):
    """Raised when a field of a country of the region catalogue is not what is expected.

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
        super().__init__("country location", field, value, expected)


class InvalidRegionLocationError(InvalidPricingFieldError):
    """Raised when a field of a region of the region catalogue is not what is expected.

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
        super().__init__("region location", field, value, expected)


class InvalidRegionGuessError(InvalidPricingFieldError):
    """Raised when a field of a guess of the region catalogue is not what is expected.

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
        super().__init__("region guess", field, value, expected)


class InvalidProviderRegionsError(InvalidPricingFieldError):
    """Raised when a field of the regions of a provider in the region catalogue is not what is expected.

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
        super().__init__("provider regions", field, value, expected)


class InvalidRegionCatalogError(InvalidPricingFieldError):
    """Raised when a field of the region catalogue is not what is expected.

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
        super().__init__("region catalogue", field, value, expected)


class InvalidRegionChoiceError(InvalidPricingFieldError):
    """Raised when a field of the regions chosen for a company at a provider is not what is expected.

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
        super().__init__("region choice", field, value, expected)


class InvalidGrowthStageError(InvalidPricingFieldError):
    """Raised when a field of a stage of a growth scenario is not what is expected.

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
        super().__init__("growth stage", field, value, expected)


class InvalidGrowthScenarioError(InvalidPricingFieldError):
    """Raised when a field of a growth scenario is not what is expected.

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
        super().__init__("growth scenario", field, value, expected)


class InvalidGrowthCatalogError(InvalidPricingFieldError):
    """Raised when a field of the growth scenarios catalogue is not what is expected.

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
        super().__init__("growth catalogue", field, value, expected)


class InvalidGrowthLineError(InvalidPricingFieldError):
    """Raised when a field of the cost of a growth scenario at a provider is not what is expected.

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
        super().__init__("growth line", field, value, expected)


class InvalidCompareQueryError(InvalidPricingFieldError):
    """Raised when a field of what the providers are compared on is not what is expected.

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
        super().__init__("comparison query", field, value, expected)


class InvalidCompareLineError(InvalidPricingFieldError):
    """Raised when a field of a line of a comparison is not what is expected.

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
        super().__init__("comparison line", field, value, expected)


class InvalidScaleBandError(InvalidPricingFieldError):
    """Raised when a field of a band of an indicator's interpretation scale is not what is expected.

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
        super().__init__("scale band", field, value, expected)


class InvalidFormulaTermError(InvalidPricingFieldError):
    """Raised when a field of a term of an indicator's formula is not what is expected.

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
        super().__init__("formula term", field, value, expected)


class InvalidIndicatorDefinitionError(InvalidPricingFieldError):
    """Raised when a field of the definition of an indicator is not what is expected.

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
        super().__init__("indicator definition", field, value, expected)


class InvalidBillingRuleError(InvalidPricingFieldError):
    """Raised when a field of a billing rule is not what is expected.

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
        super().__init__("billing rule", field, value, expected)


class InvalidAssumptionSetError(InvalidPricingFieldError):
    """Raised when a field of the usage assumptions is not what is expected.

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
        super().__init__("assumption set", field, value, expected)


class InvalidItemPriceSeriesError(InvalidPricingFieldError):
    """Raised when a field of the monthly prices of an item is not what is expected.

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
        super().__init__("item price series", field, value, expected)


class InvalidFreeOfferError(InvalidPricingFieldError):
    """Raised when a field of a free tier or credit applied to a workload is not what is expected.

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
        super().__init__("free offer", field, value, expected)


class InvalidStagePricesError(InvalidPricingFieldError):
    """Raised when a field of the prices of a growth stage at a provider is not what is expected.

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
        super().__init__("stage prices", field, value, expected)


class InvalidReferenceItemError(InvalidPricingFieldError):
    """Raised when a field of an item of a reference cost is not what is expected.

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
        super().__init__("reference item", field, value, expected)


class InvalidCostReferenceError(InvalidPricingFieldError):
    """Raised when a field of a reference cost of a use case is not what is expected.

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
        super().__init__("cost reference", field, value, expected)


class InvalidCredibilityCheckError(InvalidPricingFieldError):
    """Raised when a field of the check of a simulated cost against a reference is not what is expected.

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
        super().__init__("credibility check", field, value, expected)


class InvalidOfferCandidateError(InvalidPricingFieldError):
    """Raised when a field of an offer a use case's item may use is not what is expected.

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
        super().__init__("offer candidate", field, value, expected)


class InvalidConfigurationItemError(InvalidPricingFieldError):
    """Raised when a field of an item of a configuration is not what is expected.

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
        super().__init__("configuration item", field, value, expected)


class InvalidConfigurationError(InvalidPricingFieldError):
    """Raised when a field of a configuration of a use case's services is not what is expected.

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
        super().__init__("configuration", field, value, expected)


class InvalidItemDemandError(InvalidPricingFieldError):
    """Raised when a field of what an item of a use case needs at a provider is not what is expected.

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
        super().__init__("item demand", field, value, expected)


class InvalidProviderDiscountError(InvalidPricingFieldError):
    """Raised when a field of a negotiated discount is not what is expected.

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
        super().__init__("negotiated discount", field, value, expected)


class InvalidSustainedUseRuleError(InvalidPricingFieldError):
    """Raised when a field of a sustained-use discount rule is not what is expected.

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
        super().__init__("sustained-use rule", field, value, expected)


class InvalidLeverCoverageError(InvalidPricingFieldError):
    """Raised when a field of what a FinOps lever did at a provider is not what is expected.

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
        super().__init__("lever coverage", field, value, expected)


class InvalidOfferScopeError(InvalidPricingFieldError):
    """Raised when a field of the scope of an item's offers is not what is expected.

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
        super().__init__("offer scope", field, value, expected)
