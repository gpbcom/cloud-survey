from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import PriceUnit
from models.cloud.prices.analysis.price_point import PricePoint
from models.cloud.prices.exception import (
    InvalidCurrencyError,
    InvalidLabelError,
    InvalidPointsError,
    InvalidSkuKeyError,
    InvalidUnitError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue


class PriceSeries(BaseModel):
    """The history of a priced dimension of a product: its prices over time.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        sku_key (str): The priced dimension.
        label (str): What the dimension prices, for display.
        unit (PriceUnit): The unit of its prices.
        currency (Optional[str]): The currency of its prices.
        points (List[PricePoint]): Its prices over time.

    Notes:
        The points are ordered by `valid_from`, the oldest first. A dimension never changed has one point.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    sku_key: str = Field(description="The priced dimension.")
    label: str = Field(description="What the dimension prices, for display.")
    unit: PriceUnit = Field(description="The unit of its prices.")
    currency: Optional[str] = Field(default=None, description="The currency of its prices.")
    points: List[PricePoint] = Field(default_factory=list, description="Its prices over time.")

    @field_validator("sku_key", mode="before")
    def validate_sku_key(cls, value: RawValue) -> RawValue:
        """Validate the raw the priced dimension: a text of 1 to 900 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidSkuKeyError: If it is not a text of 1 to 900 characters.
        """
        try:
            return cls.CHECK.text(value, 900, collapse=False)
        except PriceCheckError as e:
            raise InvalidSkuKeyError(e.value, e.expected) from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw what the dimension prices, for display: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidLabelError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, 300)
        except PriceCheckError as e:
            raise InvalidLabelError(e.value, e.expected) from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw the unit of its prices: a `PriceUnit` value.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidUnitError: If it is not a `PriceUnit` value.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in PriceUnit])
        except PriceCheckError as e:
            raise InvalidUnitError(e.value, e.expected) from e

    @field_validator("currency", mode="before")
    def validate_currency(cls, value: RawValue) -> RawValue:
        """Validate the raw the currency of its prices: an ISO 4217 code or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidCurrencyError: If it is not an ISO 4217 code or nothing.
        """
        try:
            return cls.CHECK.currency(value)
        except PriceCheckError as e:
            raise InvalidCurrencyError(e.value, e.expected) from e

    @field_validator("points", mode="before")
    def validate_points(cls, value: RawValue) -> RawValue:
        """Validate the raw its prices over time: a list.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidPointsError: If it is not a list.
        """
        try:
            return cls.CHECK.items(value)
        except PriceCheckError as e:
            raise InvalidPointsError(e.value, e.expected) from e
