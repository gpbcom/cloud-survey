from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.exception import InvalidPricingValueError


class HistoryPoint(BaseModel):
    """A value of an outside history and the stored one at the same time.

    Attributes:
        label (str): When it is (a month `YYYY-MM`, or a span of years).
        reference (Decimal): The outside value.
        ours (Optional[Decimal]): The stored value, `None` when there is none then.
        difference (Optional[Decimal]): Ours minus the outside value, in percent of it for a price, in points for a
            change.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str = Field(min_length=1, max_length=40, description="When it is.")
    reference: Decimal = Field(description="The outside value.")
    ours: Optional[Decimal] = Field(default=None, description="The stored value.")
    difference: Optional[Decimal] = Field(default=None, description="Ours minus the outside value.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: JsonValue) -> JsonValue:
        """Validate the raw label: a month or a span of years.

        Args:
            value (JsonValue): The raw label.

        Returns:
            JsonValue: The checked label.

        Raises:
            InvalidPricingValueError: If it is not a non-blank string.
        """
        if not isinstance(value, str) or not value.strip():
            raise InvalidPricingValueError("history label", repr(value), "a month or a span of years")
        return value
