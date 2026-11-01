from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import ClassVar

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceUnit
from models.cloud.prices.exception import (
    InvalidCheapestError,
    InvalidCurrencyError,
    InvalidMedianError,
    InvalidPricesError,
    InvalidProductError,
    InvalidProductIdError,
    InvalidProviderError,
    InvalidRegionError,
    InvalidUnitError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue


class UnitPrice(BaseModel):
    """The price per normalized unit of a service equivalent to a concept, at a provider.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        provider (CloudProvider): The cloud provider.
        product (str): The catalogue product.
        product_id (int): The catalogue product identifier.
        unit (PriceUnit): The unit compared.
        cheapest (Decimal): The cheapest price per unit.
        median (Decimal): The median price per unit.
        currency (str): The currency of the prices.
        prices (int): How many prices were compared.
        region (str): The region of the cheapest price.

    Notes:
        The prices compared are the current on-demand prices of the product in its unit, divided by their unit
        factor and converted to the currency asked. The cheapest and the median summarize them.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The cloud provider.")
    product: str = Field(description="The catalogue product.")
    product_id: int = Field(description="The catalogue product identifier.")
    unit: PriceUnit = Field(description="The unit compared.")
    cheapest: Decimal = Field(description="The cheapest price per unit.")
    median: Decimal = Field(description="The median price per unit.")
    currency: str = Field(description="The currency of the prices.")
    prices: int = Field(description="How many prices were compared.")
    region: str = Field(default="global", description="The region of the cheapest price.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> RawValue:
        """Validate the raw the cloud provider: a `CloudProvider` value.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidProviderError: If it is not a `CloudProvider` value.
        """
        try:
            return cls.CHECK.choice(value, [member.value for member in CloudProvider])
        except PriceCheckError as e:
            raise InvalidProviderError(e.value, e.expected) from e

    @field_validator("product", mode="before")
    def validate_product(cls, value: RawValue) -> RawValue:
        """Validate the raw the catalogue product: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidProductError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, 300)
        except PriceCheckError as e:
            raise InvalidProductError(e.value, e.expected) from e

    @field_validator("product_id", mode="before")
    def validate_product_id(cls, value: RawValue) -> RawValue:
        """Validate the raw the catalogue product identifier: a positive whole number.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidProductIdError: If it is not a positive whole number.
        """
        try:
            return cls.CHECK.whole(value, positive=True)
        except PriceCheckError as e:
            raise InvalidProductIdError(e.value, e.expected) from e

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: RawValue) -> RawValue:
        """Validate the raw the unit compared: a `PriceUnit` value.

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

    @field_validator("cheapest", mode="before")
    def validate_cheapest(cls, value: RawValue) -> RawValue:
        """Validate the raw the cheapest price per unit: a number.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidCheapestError: If it is not a number.
        """
        try:
            return cls.CHECK.number(value)
        except PriceCheckError as e:
            raise InvalidCheapestError(e.value, e.expected) from e

    @field_validator("median", mode="before")
    def validate_median(cls, value: RawValue) -> RawValue:
        """Validate the raw the median price per unit: a number.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidMedianError: If it is not a number.
        """
        try:
            return cls.CHECK.number(value)
        except PriceCheckError as e:
            raise InvalidMedianError(e.value, e.expected) from e

    @field_validator("currency", mode="before")
    def validate_currency(cls, value: RawValue) -> RawValue:
        """Validate the raw the currency of the prices: an ISO 4217 code.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidCurrencyError: If it is not an ISO 4217 code.
        """
        try:
            return cls.CHECK.currency(value, optional=False)
        except PriceCheckError as e:
            raise InvalidCurrencyError(e.value, e.expected) from e

    @field_validator("prices", mode="before")
    def validate_prices(cls, value: RawValue) -> RawValue:
        """Validate the raw how many prices were compared: a positive whole number.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidPricesError: If it is not a positive whole number.
        """
        try:
            return cls.CHECK.whole(value, positive=True)
        except PriceCheckError as e:
            raise InvalidPricesError(e.value, e.expected) from e

    @field_validator("region", mode="before")
    def validate_region(cls, value: RawValue) -> RawValue:
        """Validate the raw the region of the cheapest price: a text of 1 to 80 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            RawValue: The checked value.

        Raises:
            InvalidRegionError: If it is not a text of 1 to 80 characters.
        """
        try:
            return cls.CHECK.text(value, 80)
        except PriceCheckError as e:
            raise InvalidRegionError(e.value, e.expected) from e
