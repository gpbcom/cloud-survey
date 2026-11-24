from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, Field

# First Party Imports.
from models.cloud.enums import MarketPlayer


class ProviderRevenue(BaseModel):
    """The revenue a source publishes for a player over the period of a report, in the currency of the report.

    Attributes:
        player (MarketPlayer): The provider.
        amount_bn (float): The revenue, in billions.
        restated (bool): Whether the figure is the prior-year column of a later edition, not the first published one.
    """

    player: MarketPlayer = Field(description="The provider.")
    amount_bn: float = Field(gt=0, description="The revenue, in billions.")
    restated: bool = Field(default=False, description="Whether it comes from the prior-year column of a later edition.")
