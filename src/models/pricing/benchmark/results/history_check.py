from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.benchmark.results.history_point import HistoryPoint
from models.pricing.enums import BenchmarkSource, BenchmarkStatus
from models.pricing.exception import InvalidPricingValueError


class HistoryCheck(BaseModel):
    """How a stored history compares with an outside one (a price series, a study's yearly change).

    Attributes:
        source (BenchmarkSource): The source.
        key (str): The series or the study.
        title (str): Its name.
        unit (str): The unit of its values.
        status (BenchmarkStatus): Whether it was compared.
        reason (str): Why it was not.
        first (Optional[date]): The first month of the stored history.
        last (Optional[date]): Its last month.
        points (List[HistoryPoint]): The outside values and the stored ones.
        notes (List[str]): What the report says about it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: BenchmarkSource = Field(description="The source.")
    key: str = Field(min_length=1, max_length=100, description="The series or the study.")
    title: str = Field(min_length=1, max_length=200, description="Its name.")
    unit: str = Field(min_length=1, max_length=60, description="The unit of its values.")
    status: BenchmarkStatus = Field(default=BenchmarkStatus.OK, description="Whether it was compared.")
    reason: str = Field(default="", max_length=600, description="Why it was not.")
    first: Optional[date] = Field(default=None, description="The first month of the stored history.")
    last: Optional[date] = Field(default=None, description="Its last month.")
    points: List[HistoryPoint] = Field(default_factory=list, description="The values compared.")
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
            raise InvalidPricingValueError("history notes", repr(value), "a list of sentences")
        for note in value:
            if not isinstance(note, str) or not 0 < len(note.strip()) <= 600:
                raise InvalidPricingValueError("history note", repr(note), "a sentence of 1 to 600 characters")
        return value
