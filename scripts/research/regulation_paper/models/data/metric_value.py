from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider, ProviderMetric
from scripts.research.regulation_paper.models.exception import InvalidMetricValueError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class MetricValue(BaseModel):
    """One measure of a provider (`provider_metrics`).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        provider (str): The provider's identifier.
        period (str): The quarter measured, e.g. `2024Q3`.
        metric (ProviderMetric): What is measured.
        value (float): The measure.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    provider: str = Field(description="The provider.", examples=["amazon-web-services"])
    period: str = Field(description="The quarter measured.", examples=["2024Q3"])
    metric: ProviderMetric = Field(description="What is measured.", examples=[ProviderMetric.PRODUCTS])
    value: float = Field(description="The measure.", examples=[333])

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidMetricValueError: If it is not a CloudProvider value.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider))
        except StudyModelError as e:
            raise InvalidMetricValueError("provider", str(value), "a CloudProvider value") from e

    @field_validator("period", mode="before")
    def validate_period(cls, value: RawValue) -> Optional[str]:
        """Validate the raw period: a text of 1 to 20 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidMetricValueError: If it is not a text of 1 to 20 characters.
        """
        try:
            return cls.CHECK.text(value, "period", 20)
        except StudyModelError as e:
            raise InvalidMetricValueError("period", str(value), "a text of 1 to 20 characters") from e

    @field_validator("metric", mode="before")
    def validate_metric(cls, value: RawValue) -> Optional[str]:
        """Validate the raw metric: a ProviderMetric value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidMetricValueError: If it is not a ProviderMetric value.
        """
        try:
            return cls.CHECK.choice(value, "metric", list(ProviderMetric))
        except StudyModelError as e:
            raise InvalidMetricValueError("metric", str(value), "a ProviderMetric value") from e

    @field_validator("value", mode="before")
    def validate_value(cls, value: RawValue) -> Optional[float]:
        """Validate the raw value: a finite a number.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidMetricValueError: If it is not a finite a number.
        """
        try:
            return cls.CHECK.number(value, "value")
        except StudyModelError as e:
            raise InvalidMetricValueError("value", str(value), "a finite a number") from e
