from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.config.compute_filter import ComputeFilter
from models.pricing.config.egress_rule import EgressRule
from models.pricing.config.policy_event import PolicyEvent
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.exception import DuplicatePricingEntryError


class PricingConfig(BaseModel):
    """The scope of the price indicators and dynamics, read from `conf/analysis/pricing.yaml`.

    Attributes:
        first_month (date): The first month computed.
        compute (ComputeFilter): Which prices make the compute price index.
        egress (List[EgressRule]): Which prices of each provider are its internet egress prices.
        eu_regions (List[str]): The region patterns of the European Union (`ILIKE`), in the egress event study.
        events (List[PolicyEvent]): The dated rules whose effect on the egress prices is measured.
        event_window_months (int): The months on each side of an event compared.
        min_months (int): The fewest months a compute index needs for the reactions and the back-tests.
        focus (List[CloudProvider]): The providers of the document tables.
        evolution (EvolutionConfig): The scope of the price evolution chart.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    first_month: date = Field(default=date(2010, 1, 1), description="The first month computed.")
    compute: ComputeFilter = Field(description="Which prices make the compute price index.")
    egress: List[EgressRule] = Field(default_factory=list, description="The egress rules.")
    eu_regions: List[str] = Field(default_factory=list, description="The region patterns of the EU.")
    events: List[PolicyEvent] = Field(default_factory=list, description="The dated rules measured.")
    event_window_months: int = Field(default=12, ge=1, le=60, description="The months on each side of an event.")
    min_months: int = Field(default=24, ge=6, le=600, description="The fewest months of a compute index used.")
    focus: List[CloudProvider] = Field(default_factory=list, description="The providers of the document tables.")
    evolution: EvolutionConfig = Field(default_factory=EvolutionConfig, description="The price evolution chart.")

    @field_validator("egress", "events", "focus", mode="before")
    def validate_unique(cls, value: JsonValue) -> JsonValue:
        """Validate a raw list: each provider (or event) once.

        Args:
            value (JsonValue): The raw list.

        Returns:
            JsonValue: The list (validated by pydantic afterwards).

        Raises:
            DuplicatePricingEntryError: If an entry is listed twice.
        """
        seen: List[str] = []
        for item in value if isinstance(value, list) else []:
            key = str(item.get("provider", item.get("key"))) if isinstance(item, dict) else str(item)
            if key in seen:
                raise DuplicatePricingEntryError("entry", key)
            seen.append(key)
        return value
