from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.exception import InvalidPricingValueError


class DatedBenchmark(BaseModel):
    """How the stored history compares, on a day, with the official price list in effect that day.

    Attributes:
        day (date): The day compared.
        version (str): The official version in effect that day.
        merged (bool): Whether the stored history merged that very version.
        summary (SourceBenchmark): The comparison of that day's prices.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    day: date = Field(description="The day compared.")
    version: str = Field(description="The official version in effect that day.")
    merged: bool = Field(default=False, description="Whether the stored history merged that version.")
    summary: SourceBenchmark = Field(description="The comparison of that day's prices.")

    @field_validator("version", mode="before")
    def validate_version(cls, value: JsonValue) -> JsonValue:
        """Validate the raw version: the 14-digit timestamp of an AWS price list version.

        Args:
            value (JsonValue): The raw version.

        Returns:
            JsonValue: The checked version.

        Raises:
            InvalidPricingValueError: If it is not a 14-digit timestamp.
        """
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{14}", value):
            raise InvalidPricingValueError("price list version", repr(value), "a 14-digit timestamp")
        return value
