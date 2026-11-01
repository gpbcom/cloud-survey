from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Tuple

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
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    points: List[Tuple[date, float]] = Field(default_factory=list, description="The monthly costs, oldest first.")
    missing: List[str] = Field(default_factory=list, description="The items never priced.")
    breakdown: List[Tuple[str, float]] = Field(default_factory=list, description="The latest cost of each item.")
