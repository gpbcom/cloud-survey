from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.benchmark.prices.stored_item_price import StoredItemPrice
from models.pricing.enums import MatchVerdict
from models.pricing.exception import InvalidPricingValueError


class PriceMatch(BaseModel):
    """An outside price and the stored price of the same item and region.

    Attributes:
        reference (ReferencePrice): The outside price.
        stored (Optional[StoredItemPrice]): The stored price, `None` when the item is not stored there.
        ours (Optional[Decimal]): The stored price in the unit and currency of the outside one.
        difference_pct (Optional[Decimal]): How far ours is from it, in percent of it (positive when higher).
        verdict (MatchVerdict): Same, close, far or missing.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reference: ReferencePrice = Field(description="The outside price.")
    stored: Optional[StoredItemPrice] = Field(default=None, description="The stored price.")
    ours: Optional[Decimal] = Field(default=None, gt=0, description="The stored price, as the outside one.")
    difference_pct: Optional[Decimal] = Field(default=None, description="How far ours is, in percent.")
    verdict: MatchVerdict = Field(description="Same, close, far or missing.")

    @field_validator("verdict", mode="before")
    def validate_verdict(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw verdict: missing exactly when no stored price was found.

        Args:
            value (JsonValue): The raw verdict.
            info (ValidationInfo): The fields validated before (the stored price).

        Returns:
            JsonValue: The checked verdict.

        Raises:
            InvalidPricingValueError: If it says missing with a stored price, or compares without one.
        """
        missing = info.data.get("stored") is None
        if (value == MatchVerdict.MISSING.value) != missing:
            raise InvalidPricingValueError("match verdict", repr(value), "missing exactly when no price is stored")
        return value
