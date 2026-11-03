from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.results.dates.effective_date_check import EffectiveDateCheck
from models.pricing.benchmark.results.history_check import HistoryCheck
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.benchmark.results.timeline.timeline_check import TimelineCheck
from models.pricing.exception import InvalidPricingValueError


class BenchmarkReport(BaseModel):
    """The benchmark of the stored prices against the outside sources, on a day.

    Attributes:
        day (date): When it ran.
        sources (List[SourceBenchmark]): Each source's comparison of current prices.
        history (List[HistoryCheck]): The comparisons of histories.
        matches (List[PriceMatch]): Every outside price and its stored one (written as CSV).
        timelines (List[TimelineCheck]): The comparisons of the stored history with official price lists over time.
        dates (List[EffectiveDateCheck]): The comparisons of the stored history with official effective dates.
        not_automatable (Dict[str, str]): The sources no script reads, with the reason.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    day: date = Field(description="When it ran.")
    sources: List[SourceBenchmark] = Field(default_factory=list, description="Each source's comparison.")
    history: List[HistoryCheck] = Field(default_factory=list, description="The comparisons of histories.")
    matches: List[PriceMatch] = Field(default_factory=list, description="Every outside price and its stored one.")
    timelines: List[TimelineCheck] = Field(default_factory=list, description="The official lists over time.")
    dates: List[EffectiveDateCheck] = Field(default_factory=list, description="The official effective dates.")
    not_automatable: Dict[str, str] = Field(default_factory=dict, description="The sources no script reads.")

    @field_validator("sources", mode="before")
    def validate_sources(cls, value: JsonValue) -> JsonValue:
        """Validate the raw source comparisons: a list (each source once is checked by the run).

        Args:
            value (JsonValue): The raw comparisons.

        Returns:
            JsonValue: The checked comparisons.

        Raises:
            InvalidPricingValueError: If it is not a list.
        """
        if not isinstance(value, list):
            raise InvalidPricingValueError("source comparisons", repr(value), "a list")
        return value
