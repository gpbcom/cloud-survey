from __future__ import annotations

# Standard Library Imports.
from datetime import datetime
from decimal import Decimal
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.prices.exception import (
    InvalidPriceError,
    InvalidValidFromError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue


class PricePoint(BaseModel):
    """A price of a priced dimension from a day on: a point of its price history.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        valid_from (datetime): When the price took effect.
        price (Decimal): The price.

    Notes:
        A point is a stored row of the dimension: it holds from `valid_from` until the next point.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    valid_from: datetime = Field(description="When the price took effect.")
    price: Decimal = Field(description="The price.")

    @field_validator("valid_from", mode="before")
    def validate_valid_from(cls, value: RawValue) -> RawValue:
        """Validate the raw when the price took effect: a date and time.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidValidFromError: If it is not a date and time.
        """
        try:
            return cls.CHECK.moment(value, optional=False)
        except PriceCheckError as e:
            raise InvalidValidFromError(e.value, e.expected) from e

    @field_validator("price", mode="before")
    def validate_price(cls, value: RawValue) -> RawValue:
        """Validate the raw the price: a number.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidPriceError: If it is not a number.
        """
        try:
            return cls.CHECK.number(value)
        except PriceCheckError as e:
            raise InvalidPriceError(e.value, e.expected) from e
