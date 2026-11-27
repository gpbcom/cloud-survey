from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class ProfileCost(BaseModel):
    """The monthly cost of a usage profile at a provider over the stored history.

    Attributes:
        provider (CloudProvider): The provider.
        points (List[Tuple[date, float]]): The cost of each month end every item is priced, in US dollars per
            month, oldest first.
        missing (List[str]): The items never priced at the provider (its months have no cost).
        breakdown (List[Tuple[str, float]]): The cost of each item in the latest month, in US dollars.
        region (Optional[str]): The region priced (`global` for a price of every region), `None` for the cheapest
            of the regions read.
        free_saved (float): What the free quotas saved in the latest month, in US dollars.
        substitutions (List[str]): What was replaced by its fallbacks or left out (optional) at the provider, a
            sentence each.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    points: List[Tuple[date, float]] = Field(default_factory=list, description="The monthly costs, oldest first.")
    missing: List[str] = Field(default_factory=list, description="The items never priced.")
    breakdown: List[Tuple[str, float]] = Field(default_factory=list, description="The latest cost of each item.")
    region: Optional[str] = Field(default=None, max_length=300, description="The region priced.")
    free_saved: float = Field(default=0.0, ge=0, description="What the free quotas saved in the latest month.")
    substitutions: List[str] = Field(default_factory=list, description="What was replaced or left out.")
