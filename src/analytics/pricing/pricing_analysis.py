from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional

# First Party Imports.
from analytics.pricing.measures.egress_event_study import EgressEventStudy
from analytics.pricing.measures.price_dynamics import PriceDynamics
from analytics.pricing.measures.price_indicators import PriceIndicators
from models.archive.history.price_history import PriceHistory
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.data.pricing_data import PricingData
from models.pricing.pricing_report import PricingReport


class PricingAnalysis:
    """Measure the providers' prices today and over their stored history (`docs/analysis/price-history.md`).

    Attributes:
        config (PricingConfig): The scope of the analysis.
        history (PriceHistory): The key resets of the stored history.
        logger (Logger): The analysis logger.

    Notes:
        - Indicators (today): price transparency, compute and egress prices, free tiers, per provider and bloc.
        - Dynamics (over the history, backfilled past included): the compute index, the price changes, the lead
          and lag between providers, the egress effect of the EU Data Act, and forecast back-tests.
        - The computation reads nothing: the loader does.
    """

    def __init__(self, config: PricingConfig, history: PriceHistory, logger: Optional[Logger] = None) -> None:
        """Initialize the analysis.

        Args:
            config (PricingConfig): The scope of the analysis.
            history (PriceHistory): The key resets.
            logger (Optional[Logger]): The analysis logger.
        """
        self.config = config
        self.history = history
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def run(self, data: PricingData) -> PricingReport:
        """Measure every indicator and dynamic.

        Args:
            data (PricingData): What was read.

        Returns:
            PricingReport: The indicators of each provider and bloc, and the dynamics.
        """
        indicators = PriceIndicators()
        dynamics = PriceDynamics(self.config, self.history)
        providers = indicators.providers(data)
        index = dynamics.index(data.compute)
        months = [value.month for value in data.compute]
        report = PricingReport(
            month=max(months) if months else None,
            providers=providers,
            blocs=indicators.blocs(providers),
            index=index,
            changes=dynamics.changes(data.changes),
            reactions=dynamics.reactions(index),
            events=EgressEventStudy(self.config).effects(data.egress),
            backtests=dynamics.backtests(index),
            profile=data.profile,
        )
        if not report.providers:
            self.logger.warning("No price indicator measured: crawl the prices first.")
        self.logger.info(
            "Prices measured: %d providers, %d index points, %d reactions, %d event effects, %d back-tests.",
            len(report.providers),
            len(report.index),
            len(report.reactions),
            len(report.events),
            len(report.backtests),
        )
        return report
