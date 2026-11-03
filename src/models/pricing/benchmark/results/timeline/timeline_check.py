from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.benchmark.results.timeline.dated_benchmark import DatedBenchmark
from models.pricing.enums import BenchmarkSource, BenchmarkStatus
from models.pricing.exception import InvalidPricingValueError


class TimelineCheck(BaseModel):
    """How the stored history compares with an official price list over time, day by day.

    Attributes:
        source (BenchmarkSource): The source.
        title (str): Its name.
        status (BenchmarkStatus): Whether it was compared.
        reason (str): Why it was not.
        regions (List[str]): The regions compared.
        days (List[DatedBenchmark]): Each day's comparison, oldest first.
        notes (List[str]): What the report says about it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: BenchmarkSource = Field(description="The source.")
    title: str = Field(min_length=1, max_length=200, description="Its name.")
    status: BenchmarkStatus = Field(default=BenchmarkStatus.OK, description="Whether it was compared.")
    reason: str = Field(default="", max_length=600, description="Why it was not.")
    regions: List[str] = Field(default_factory=list, description="The regions compared.")
    days: List[DatedBenchmark] = Field(default_factory=list, description="Each day's comparison.")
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
            raise InvalidPricingValueError("timeline notes", repr(value), "a list of sentences")
        for note in value:
            if not isinstance(note, str) or not 0 < len(note.strip()) <= 600:
                raise InvalidPricingValueError("timeline note", repr(note), "a sentence of 1 to 600 characters")
        return value
