from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.data.change_month import ChangeMonth
from models.pricing.data.coverage_count import CoverageCount
from models.pricing.data.monthly_value import MonthlyValue


class PricingData(BaseModel):
    """What the price-history analysis reads from the database.

    Attributes:
        coverage (List[CoverageCount]): How each provider's live products are priced today.
        compute (List[MonthlyValue]): The median price of a vCPU-hour of each provider, by month end, or the monthly
            cost of the usage profile `profile` when one is priced.
        egress (List[MonthlyValue]): The first paid tier of internet egress of each provider, by region and month end.
        changes (List[ChangeMonth]): The price changes of each provider, by month.
        free_tiers (Dict[CloudProvider, int]): The live free tiers and trials of each provider.
        profile (Optional[str]): The usage profile whose monthly cost replaces the compute prices, `None` for none.
    """

    model_config = ConfigDict(frozen=True)

    coverage: List[CoverageCount] = Field(default_factory=list, description="How each catalogue is priced.")
    compute: List[MonthlyValue] = Field(default_factory=list, description="The monthly compute prices.")
    profile: Optional[str] = Field(default=None, max_length=120, description="The usage profile priced.")
    egress: List[MonthlyValue] = Field(default_factory=list, description="The monthly egress prices by region.")
    changes: List[ChangeMonth] = Field(default_factory=list, description="The monthly price changes.")
    free_tiers: Dict[CloudProvider, int] = Field(default_factory=dict, description="The free tiers per provider.")
