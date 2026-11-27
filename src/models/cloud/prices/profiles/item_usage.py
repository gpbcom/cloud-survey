from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import ClassVar, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import UsageDriver
from models.cloud.prices.exception import (
    InvalidAssumptionsError,
    InvalidDriverCountError,
    InvalidDriverError,
    InvalidDriverRateError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions


class ItemUsage(BaseModel):
    """What drives the billed quantity of an item of a usage profile, instead of a fixed quantity per month.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        driver (UsageDriver): What drives the quantity.
        count (Optional[Decimal]): The instances, users, GiB stored or runs a month, `None` for the users of the
            assumptions (a users driver) or 1.
        rate (Optional[Decimal]): The units a user consumes a day (a users driver), `None` for the rate of the
            assumptions (requests per user and day, or egress per user spread over the active days).
        assumptions (Optional[UsageAssumptions]): The item's own assumptions, over those of its profile.

    Notes:
        A fixed driver bills the item's `quantity` as written (times the `scale` assumption): it is how the items
        written before the drivers keep their cost.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    driver: UsageDriver = Field(default=UsageDriver.FIXED, description="What drives the quantity.")
    count: Optional[Decimal] = Field(default=None, description="The instances, users, GiB or runs a month.")
    rate: Optional[Decimal] = Field(default=None, description="The units a user consumes a day.")
    assumptions: Optional[UsageAssumptions] = Field(default=None, description="The item's own assumptions.")

    @field_validator("driver", mode="before")
    def validate_driver(cls, value: RawValue) -> RawValue:
        """Validate the raw usage driver: a `UsageDriver` value.

        Args:
            value (RawValue): The raw usage driver.

        Returns:
            RawValue: The checked usage driver.

        Raises:
            InvalidDriverError: If it is not a `UsageDriver` value.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in UsageDriver])
        except PriceCheckError as e:
            raise InvalidDriverError(e.value, e.expected) from e

    @field_validator("count", mode="before")
    def validate_count(cls, value: RawValue) -> RawValue:
        """Validate the raw driver count: a number from 0, or nothing.

        Args:
            value (RawValue): The raw driver count.

        Returns:
            RawValue: The checked driver count.

        Raises:
            InvalidDriverCountError: If it is not a number from 0, or nothing.
        """
        try:
            return cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidDriverCountError(e.value, e.expected) from e

    @field_validator("rate", mode="before")
    def validate_rate(cls, value: RawValue) -> RawValue:
        """Validate the raw driver rate: a number from 0, or nothing.

        Args:
            value (RawValue): The raw driver rate.

        Returns:
            RawValue: The checked driver rate.

        Raises:
            InvalidDriverRateError: If it is not a number from 0, or nothing.
        """
        try:
            return cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidDriverRateError(e.value, e.expected) from e

    @field_validator("assumptions", mode="before")
    def validate_assumptions(cls, value: RawValue) -> RawValue:
        """Validate the raw item assumptions: a mapping, or nothing.

        Args:
            value (RawValue): The raw item assumptions.

        Returns:
            RawValue: The checked item assumptions (validated by their model afterwards).

        Raises:
            InvalidAssumptionsError: If it is not a mapping, or nothing.
        """
        if value is None or isinstance(value, UsageAssumptions):
            return value
        try:
            return cls.CHECK.mapping(value)
        except PriceCheckError as e:
            raise InvalidAssumptionsError(e.value, e.expected) from e
