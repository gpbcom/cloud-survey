from __future__ import annotations

# Standard Library Imports.
import re
from decimal import Decimal

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.exception import InvalidPricingValueError


class StoredItemPrice(BaseModel):
    """The stored current on-demand price of an item in a region, as the benchmark compares it.

    Attributes:
        provider (CloudProvider): The provider.
        item (str): The item's comparison name (lower case, without `Standard_`, underscores and spaces).
        region (str): The stored region.
        price (Decimal): The price per hour (or of the component's unit for a machine component).
        currency (str): Its currency.
        sku_key (str): The stored key of the price (its sum of keys for a machine rebuilt from components).
        source_kind (str): Where it was read from (`api`, `page`...).
        rebuilt (bool): Whether it is a machine price rebuilt from its core and memory prices.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    item: str = Field(min_length=1, max_length=200, description="The item's comparison name.")
    region: str = Field(min_length=1, max_length=80, description="The stored region.")
    price: Decimal = Field(gt=0, description="The price per hour.")
    currency: str = Field(description="Its currency.")
    sku_key: str = Field(min_length=1, max_length=1000, description="The stored key of the price.")
    source_kind: str = Field(min_length=1, max_length=40, description="Where it was read from.")
    rebuilt: bool = Field(default=False, description="Whether it is rebuilt from components.")

    @field_validator("currency", mode="before")
    def validate_currency(cls, value: JsonValue) -> JsonValue:
        """Validate the raw currency: three upper-case letters.

        Args:
            value (JsonValue): The raw currency.

        Returns:
            JsonValue: The checked currency.

        Raises:
            InvalidPricingValueError: If it is not an ISO 4217 code.
        """
        if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
            raise InvalidPricingValueError("currency", repr(value), "an ISO 4217 code such as USD")
        return value

    @field_validator("item", mode="before")
    def validate_item(cls, value: JsonValue) -> JsonValue:
        """Validate the raw comparison name: lower case, without spaces.

        Args:
            value (JsonValue): The raw name.

        Returns:
            JsonValue: The checked name.

        Raises:
            InvalidPricingValueError: If it is not a lower-case name without spaces.
        """
        if not isinstance(value, str) or not value or value != value.lower() or " " in value:
            raise InvalidPricingValueError("comparison name", repr(value), "a lower-case name without spaces")
        return value
