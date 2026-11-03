from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from decimal import Decimal
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.enums import BenchmarkSource
from models.pricing.exception import InvalidPricingValueError


class ReferencePrice(BaseModel):
    """A price read from an outside source, to compare with the stored one of the same item and region.

    Attributes:
        source (BenchmarkSource): The source.
        provider (CloudProvider): The provider priced.
        item (str): The item as the source names it (an instance type, a machine component).
        region (str): The region, in the provider's stored code.
        unit (PriceUnit): Per hour or per month.
        price (Decimal): The price.
        currency (str): Its currency (ISO 4217).
        usd_per_unit (Optional[Decimal]): The exchange rate the source used, when it converted.
        vcpu (Optional[Decimal]): The virtual CPUs of the machine, when the source gives them.
        memory_gib (Optional[Decimal]): Its memory, when the source gives it.
        effective (Optional[date]): The day the price applies from, or was read.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: BenchmarkSource = Field(description="The source.")
    provider: CloudProvider = Field(description="The provider priced.")
    item: str = Field(min_length=1, max_length=200, description="The item as the source names it.")
    region: str = Field(min_length=1, max_length=80, description="The region.")
    unit: PriceUnit = Field(description="Per hour or per month.")
    price: Decimal = Field(gt=0, description="The price.")
    currency: str = Field(description="Its currency.")
    usd_per_unit: Optional[Decimal] = Field(default=None, gt=0, description="The exchange rate the source used.")
    vcpu: Optional[Decimal] = Field(default=None, gt=0, description="The virtual CPUs.")
    memory_gib: Optional[Decimal] = Field(default=None, gt=0, description="The memory.")
    effective: Optional[date] = Field(default=None, description="The day the price applies from.")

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

    @field_validator("unit", mode="before")
    def validate_unit(cls, value: JsonValue) -> JsonValue:
        """Validate the raw unit: per hour or per month only.

        Args:
            value (JsonValue): The raw unit.

        Returns:
            JsonValue: The checked unit.

        Raises:
            InvalidPricingValueError: If it is another unit.
        """
        if value not in (PriceUnit.HOUR.value, PriceUnit.MONTH.value):
            raise InvalidPricingValueError("reference unit", repr(value), "hour or month")
        return value

    @field_validator("item", "region", mode="before")
    def validate_names(cls, value: JsonValue) -> JsonValue:
        """Validate the raw item or region: a name without surrounding spaces.

        Args:
            value (JsonValue): The raw name.

        Returns:
            JsonValue: The checked name.

        Raises:
            InvalidPricingValueError: If it is not a string, or is blank.
        """
        if not isinstance(value, str) or not value.strip():
            raise InvalidPricingValueError("item or region", repr(value), "a name")
        return value.strip()
