from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.data.change_month import ChangeMonth
from models.pricing.results.dynamics.backtest import Backtest
from models.pricing.results.dynamics.event_effect import EventEffect
from models.pricing.results.dynamics.index_point import IndexPoint
from models.pricing.results.dynamics.reaction import Reaction
from models.pricing.results.indicators.bloc_prices import BlocPrices
from models.pricing.results.indicators.provider_prices import ProviderPrices


class PricingReport(BaseModel):
    """Everything the price-history analysis gives, shown card by card and in the generated document.

    Attributes:
        month (Optional[date]): The latest month end computed, `None` without price.
        providers (List[ProviderPrices]): The indicators of each provider.
        blocs (List[BlocPrices]): The indicators of each bloc.
        index (List[IndexPoint]): The compute index of each provider, by month.
        changes (List[ChangeMonth]): The price changes of each provider, by month.
        reactions (List[Reaction]): The lead and lag of every pair of long enough indexes.
        events (List[EventEffect]): The egress effect of each dated rule, per provider.
        backtests (List[Backtest]): The forecasts of each long enough index.
        profile (Optional[str]): The usage profile whose monthly cost replaced the compute prices, `None` for none.
    """

    model_config = ConfigDict(frozen=True)

    month: Optional[date] = Field(default=None, description="The latest month end computed.")
    providers: List[ProviderPrices] = Field(default_factory=list, description="The indicators of each provider.")
    blocs: List[BlocPrices] = Field(default_factory=list, description="The indicators of each bloc.")
    index: List[IndexPoint] = Field(default_factory=list, description="The compute indexes.")
    changes: List[ChangeMonth] = Field(default_factory=list, description="The monthly price changes.")
    reactions: List[Reaction] = Field(default_factory=list, description="The lead and lag of the pairs.")
    events: List[EventEffect] = Field(default_factory=list, description="The egress effects of the rules.")
    backtests: List[Backtest] = Field(default_factory=list, description="The forecast back-tests.")
    profile: Optional[str] = Field(default=None, max_length=120, description="The usage profile priced.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def of(self, provider: CloudProvider) -> Optional[ProviderPrices]:
        """Get the indicators of a provider.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            Optional[ProviderPrices]: Its indicators, `None` when it has none.
        """
        return next((row for row in self.providers if row.provider is provider), None)

    def series(self, provider: CloudProvider) -> List[IndexPoint]:
        """Get the compute index of a provider.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            List[IndexPoint]: Its points, the oldest first.
        """
        return sorted((row for row in self.index if row.provider is provider), key=lambda row: row.month)
