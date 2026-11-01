from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.exception import InvalidPricingValueError


class ComputeFilter(BaseModel):
    """Which stored prices make the compute price index: plain virtual machines, priced on demand by the hour.

    Attributes:
        systems (List[str]): The operating systems kept, lower case (a price without system is kept too).
        excluded (List[str]): The service name patterns left out (`ILIKE`): dedicated servers, bare metal, GPUs.
        regions (Dict[CloudProvider, List[str]]): The only regions kept for some providers: those of their backfilled
            history, so that the live months, which cover every region, do not change the mix of the index.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    systems: List[str] = Field(min_length=1, description="The operating systems kept.")
    excluded: List[str] = Field(default_factory=list, description="The service name patterns left out.")
    regions: Dict[CloudProvider, List[str]] = Field(default_factory=dict, description="The only regions kept.")

    @field_validator("systems", mode="before")
    def validate_systems(cls, value: JsonValue) -> JsonValue:
        """Validate the raw systems: lower case.

        Args:
            value (JsonValue): The raw systems.

        Returns:
            JsonValue: The systems (checked by pydantic afterwards).

        Raises:
            InvalidPricingValueError: If one is not in lower case.
        """
        for item in value if isinstance(value, list) else []:
            if isinstance(item, str) and item != item.lower():
                raise InvalidPricingValueError("operating system", item, "a lower-case name")
        return value
