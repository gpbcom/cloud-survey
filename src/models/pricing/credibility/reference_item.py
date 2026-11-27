from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidReferenceItemError


class ReferenceItem(BaseModel):
    """An item of a reference cost: the offer priced, its price and quantity.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        label (str): The item of the use case.
        sku (str): The offer priced (instance type, SKU or meter).
        unit_price (float): Its unit price, in the reference's original currency.
        unit (str): The unit priced.
        quantity (float): The quantity a month.
        subtotal_usd (float): Its cost a month, in US dollars.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(description="The item of the use case.")
    sku: str = Field(default="", description="The offer priced.")
    unit_price: float = Field(default=0.0, description="Its unit price.")
    unit: str = Field(default="", description="The unit priced.")
    quantity: float = Field(default=0.0, description="The quantity a month.")
    subtotal_usd: float = Field(default=0.0, description="Its cost a month.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> RawValue:
        """Validate the raw label: a text of 1 to 120 characters.

        Args:
            value (RawValue): The raw label.

        Returns:
            RawValue: The checked label.

        Raises:
            InvalidReferenceItemError: If it is not a text of 1 to 120 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 120)
        except MarketsModelError as e:
            raise InvalidReferenceItemError("label", str(value), "a text of 1 to 120 characters") from e

    @field_validator("sku", mode="before")
    def validate_sku(cls, value: RawValue) -> RawValue:
        """Validate the raw sku: a text of at most 300 characters.

        Args:
            value (RawValue): The raw sku.

        Returns:
            RawValue: The checked sku.

        Raises:
            InvalidReferenceItemError: If it is not a text of at most 300 characters.
        """
        try:
            return cls.CHECK.text(value, "sku", 300, minimum=0)
        except MarketsModelError as e:
            raise InvalidReferenceItemError("sku", str(value), "a text of at most 300 characters") from e

    @field_validator("unit_price", mode="before")
    def validate_unit_price(cls, value: RawValue) -> RawValue:
        """Validate the raw unit price: a number of at least 0.

        Args:
            value (RawValue): The raw unit price.

        Returns:
            RawValue: The checked unit price.

        Raises:
            InvalidReferenceItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "unit_price", 0)
        except MarketsModelError as e:
            raise InvalidReferenceItemError("unit_price", str(value), "a number of at least 0") from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw unit: a text of at most 60 characters.

        Args:
            value (RawValue): The raw unit.

        Returns:
            RawValue: The checked unit.

        Raises:
            InvalidReferenceItemError: If it is not a text of at most 60 characters.
        """
        try:
            return cls.CHECK.text(value, "unit", 60, minimum=0)
        except MarketsModelError as e:
            raise InvalidReferenceItemError("unit", str(value), "a text of at most 60 characters") from e

    @field_validator("quantity", mode="before")
    def validate_quantity(cls, value: RawValue) -> RawValue:
        """Validate the raw quantity: a number of at least 0.

        Args:
            value (RawValue): The raw quantity.

        Returns:
            RawValue: The checked quantity.

        Raises:
            InvalidReferenceItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "quantity", 0)
        except MarketsModelError as e:
            raise InvalidReferenceItemError("quantity", str(value), "a number of at least 0") from e

    @field_validator("subtotal_usd", mode="before")
    def validate_subtotal_usd(cls, value: RawValue) -> RawValue:
        """Validate the raw subtotal usd: a number of at least 0.

        Args:
            value (RawValue): The raw subtotal usd.

        Returns:
            RawValue: The checked subtotal usd.

        Raises:
            InvalidReferenceItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "subtotal_usd", 0)
        except MarketsModelError as e:
            raise InvalidReferenceItemError("subtotal_usd", str(value), "a number of at least 0") from e
