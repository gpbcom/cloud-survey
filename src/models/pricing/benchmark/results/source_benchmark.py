from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.enums import BenchmarkKind, BenchmarkSource, BenchmarkStatus
from models.pricing.exception import InvalidPricingValueError


class SourceBenchmark(BaseModel):
    """How the stored prices compare with one outside source.

    Attributes:
        source (BenchmarkSource): The source.
        title (str): Its name.
        kind (BenchmarkKind): What it is.
        status (BenchmarkStatus): Whether it was read and compared.
        reason (str): Why it was skipped or failed.
        references (int): The prices it gave.
        matched (int): Those with a stored price of the same item and region.
        same (int): Those within the same tolerance.
        close (int): Those within the close tolerance (not the same).
        far (int): The others matched.
        median_abs_pct (Optional[Decimal]): The median distance of the matched prices, in percent.
        outliers (List[PriceMatch]): The farthest matched prices.
        licence (str): Its access and licence.
        credit (str): The credit line its licence asks for.
        notes (List[str]): What the report says about it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: BenchmarkSource = Field(description="The source.")
    title: str = Field(min_length=1, max_length=200, description="Its name.")
    kind: BenchmarkKind = Field(description="What it is.")
    status: BenchmarkStatus = Field(description="Whether it was read and compared.")
    reason: str = Field(default="", max_length=600, description="Why it was skipped or failed.")
    references: int = Field(default=0, ge=0, description="The prices it gave.")
    matched: int = Field(default=0, ge=0, description="Those with a stored price.")
    same: int = Field(default=0, ge=0, description="Those within the same tolerance.")
    close: int = Field(default=0, ge=0, description="Those within the close tolerance.")
    far: int = Field(default=0, ge=0, description="The others matched.")
    median_abs_pct: Optional[Decimal] = Field(default=None, ge=0, description="The median distance.")
    outliers: List[PriceMatch] = Field(default_factory=list, description="The farthest matched prices.")
    licence: str = Field(default="", max_length=200, description="Its access and licence.")
    credit: str = Field(default="", max_length=300, description="The credit line.")
    notes: List[str] = Field(default_factory=list, description="What the report says about it.")

    @field_validator("notes", mode="before")
    def validate_notes(cls, value: JsonValue) -> JsonValue:
        """Validate the raw notes: sentences of 1 to 600 characters.

        Args:
            value (JsonValue): The raw notes.

        Returns:
            JsonValue: The checked notes.

        Raises:
            InvalidPricingValueError: If it is not a list, or a note is empty or too long.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("benchmark notes", repr(value), "a list of sentences")
        for note in value:
            if not isinstance(note, str) or not 0 < len(note.strip()) <= 600:
                raise InvalidPricingValueError("benchmark note", repr(note), "a sentence of 1 to 600 characters")
        return value

    @field_validator("matched", mode="before")
    def validate_matched(cls, value: JsonValue) -> JsonValue:
        """Validate the raw matched count: a whole number.

        Args:
            value (JsonValue): The raw count.

        Returns:
            JsonValue: The checked count.

        Raises:
            InvalidPricingValueError: If it is not a whole number.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidPricingValueError("matched prices", repr(value), "a whole number")
        return value
