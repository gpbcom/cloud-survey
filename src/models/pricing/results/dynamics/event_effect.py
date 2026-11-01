from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class EventEffect(BaseModel):
    """The change of a provider's egress prices across a dated rule, its EU regions against the others.

    Attributes:
        event (str): The rule (its key).
        provider (CloudProvider): The provider.
        eu_regions (int): Its EU regions priced on both sides.
        other_regions (int): Its other regions priced on both sides.
        eu_change (Optional[float]): The mean log change of the EU regions' price, the window after against before.
        other_change (Optional[float]): The same for the other regions.
        effect (Optional[float]): The EU change minus the other change (a difference in differences).
    """

    model_config = ConfigDict(frozen=True)

    event: str = Field(min_length=2, max_length=60, description="The rule.")
    provider: CloudProvider = Field(description="The provider.")
    eu_regions: int = Field(ge=0, description="Its EU regions priced on both sides.")
    other_regions: int = Field(ge=0, description="Its other regions priced on both sides.")
    eu_change: Optional[float] = Field(default=None, description="The mean log change of the EU regions.")
    other_change: Optional[float] = Field(default=None, description="The mean log change of the other regions.")
    effect: Optional[float] = Field(default=None, description="The difference in differences.")
