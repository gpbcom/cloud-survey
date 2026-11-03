from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from decimal import Decimal
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.enums import DateVerdict
from models.pricing.exception import InvalidPricingValueError


class EffectiveDateMatch(BaseModel):
    """An official price, the day it applies from, and when the stored history has it.

    Attributes:
        item (str): The item, as the source names it.
        region (str): The region.
        price (Decimal): The official price.
        currency (str): Its currency.
        official_since (date): The day the official price applies from.
        stored_since (Optional[date]): The first day of the stored history's last run of that price.
        stored_first (Optional[date]): The first day the stored history prices the item at all.
        lag_months (Optional[int]): The months from the official start to the stored one (positive when later).
        verdict (DateVerdict): How the stored history dates the price.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    item: str = Field(min_length=1, max_length=200, description="The item.")
    region: str = Field(min_length=1, max_length=80, description="The region.")
    price: Decimal = Field(gt=0, description="The official price.")
    currency: str = Field(description="Its currency.")
    official_since: date = Field(description="The day the official price applies from.")
    stored_since: Optional[date] = Field(default=None, description="When the stored history has it.")
    stored_first: Optional[date] = Field(default=None, description="When the stored history starts.")
    lag_months: Optional[int] = Field(default=None, description="The months from the official start.")
    verdict: DateVerdict = Field(description="How the stored history dates the price.")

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
