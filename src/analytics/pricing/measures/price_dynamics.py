from __future__ import annotations

# Standard Library Imports.
import math
from calendar import monthrange
from datetime import date
from itertools import combinations, pairwise
from logging import Logger, getLogger
from statistics import fmean
from typing import Dict, List, Optional

# First Party Imports.
from analytics.markets.correlation.pair_correlation import PairCorrelation
from models.archive.history.price_history import PriceHistory
from models.cloud.enums import CloudProvider
from models.markets.enums import Granularity
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.data.change_month import ChangeMonth
from models.pricing.data.monthly_value import MonthlyValue
from models.pricing.results.dynamics.backtest import Backtest
from models.pricing.results.dynamics.index_point import IndexPoint
from models.pricing.results.dynamics.reaction import Reaction


class PriceDynamics:
    """Follow the prices over time: a compute index per provider, its changes, their lead and lag, and forecasts.

    Attributes:
        config (PricingConfig): The scope of the analysis.
        history (PriceHistory): The key resets of the stored history.
        correlation (PairCorrelation): The lead and lag of two series of changes.
        logger (Logger): The measure logger.

    Notes:
        - The compute index of a provider is its median vCPU-hour price, 100 at its first month. A median moves
          with the price changes but also with the machines offered (a cheaper family added lowers it).
        - A month holding a key reset of a provider is marked: its changes are a change of keys or fields, not of
          prices (`conf/prices/history.yaml`).
        - The reactions correlate the monthly log changes of two indexes at every lag and test both Granger leads
          (`PairCorrelation`). Only indexes of at least `min_months` months are compared.
        - The back-test forecasts each month from the months before only, against the naive "no change".
    """

    def __init__(self, config: PricingConfig, history: PriceHistory, logger: Optional[Logger] = None) -> None:
        """Initialize the measure.

        Args:
            config (PricingConfig): The scope of the analysis.
            history (PriceHistory): The key resets.
            logger (Optional[Logger]): The measure logger.
        """
        self.config = config
        self.history = history
        self.logger = logger if logger else getLogger(__name__)
        self.correlation = PairCorrelation()

    ############################
    # Internal Helpers Methods #
    ############################

    def _levels(self, points: List[IndexPoint]) -> Dict[date, float]:
        """Key the prices of an index by the first day of their month (the periods of `PairCorrelation`).

        Args:
            points (List[IndexPoint]): The index of a provider.

        Returns:
            Dict[date, float]: The price of each month.
        """
        return {point.month.replace(day=1): point.price for point in points if point.price > 0}

    def _reset(self, provider: CloudProvider, month: date) -> bool:
        """Tell whether a key reset of a provider falls in a month.

        Args:
            provider (CloudProvider): The provider.
            month (date): Any day of the month.

        Returns:
            bool: Whether one of its days is a reset.
        """
        days = monthrange(month.year, month.month)[1]
        return any(self.history.reset(provider, month.replace(day=day)) for day in range(1, days + 1))

    ############################
    # Publicly Exposed Methods #
    ############################

    def index(self, compute: List[MonthlyValue]) -> List[IndexPoint]:
        """Build the compute index of every provider.

        Args:
            compute (List[MonthlyValue]): The median vCPU-hour price of each provider and month end.

        Returns:
            List[IndexPoint]: The points, by provider then month.
        """
        points: List[IndexPoint] = []
        for provider in CloudProvider:
            series = sorted((value for value in compute if value.provider is provider), key=lambda value: value.month)
            base = series[0].value if series else 0
            if base <= 0:
                continue
            points.extend(
                IndexPoint(
                    provider=provider,
                    month=value.month,
                    value=100 * value.value / base,
                    price=value.value,
                    machines=value.count,
                )
                for value in series
            )
        self.logger.debug("Compute index of %d points built.", len(points))
        return points

    def changes(self, changes: List[ChangeMonth]) -> List[ChangeMonth]:
        """Mark the months holding a key reset.

        Args:
            changes (List[ChangeMonth]): The monthly changes.

        Returns:
            List[ChangeMonth]: The same months, `reset` set where a key reset falls.
        """
        marked = [row.model_copy(update={"reset": self._reset(row.provider, row.month)}) for row in changes]
        resets = sum(1 for row in marked if row.reset)
        if resets:
            self.logger.info("%d provider months hold a key reset: their changes are not price changes.", resets)
        return marked

    def reactions(self, index: List[IndexPoint]) -> List[Reaction]:
        """Measure the lead and lag of every pair of long enough indexes.

        Args:
            index (List[IndexPoint]): The compute indexes.

        Returns:
            List[Reaction]: One row per pair, in provider order.
        """
        levels = {
            provider: self._levels([point for point in index if point.provider is provider])
            for provider in CloudProvider
        }
        long = [provider for provider in CloudProvider if len(levels[provider]) >= self.config.min_months]
        rows: List[Reaction] = []
        for first, second in combinations(long, 2):
            left = self.correlation.changes(levels[first], Granularity.MONTH, log=True)
            right = self.correlation.changes(levels[second], Granularity.MONTH, log=True)
            lags, first_leads, second_leads = self.correlation.correlate(left, right, Granularity.MONTH)
            measured = [lag for lag in lags if lag.rho is not None]
            best = max(measured, key=lambda lag: abs(lag.rho or 0.0), default=None)
            rows.append(
                Reaction(
                    first=first,
                    second=second,
                    months=len(set(left) & set(right)),
                    lag=best.lag if best else None,
                    rho=best.rho if best else None,
                    q_value=best.q_value if best else None,
                    first_leads=first_leads,
                    second_leads=second_leads,
                )
            )
        if not rows:
            self.logger.info(
                "Fewer than two compute indexes of %d months: no reaction measured.", self.config.min_months
            )
        return rows

    def backtests(self, index: List[IndexPoint]) -> List[Backtest]:
        """Forecast each long enough index one month ahead, month by month, against the naive benchmark.

        Args:
            index (List[IndexPoint]): The compute indexes.

        Returns:
            List[Backtest]: One row per provider with a long enough index.
        """
        rows: List[Backtest] = []
        for provider in CloudProvider:
            prices = [
                point.price for point in sorted((p for p in index if p.provider is provider), key=lambda p: p.month)
            ]
            logs = [math.log(price) for price in prices if price > 0]
            if len(logs) < self.config.min_months:
                if prices:
                    self.logger.debug("%s index of %d months is too short to back-test.", provider.value, len(logs))
                continue
            start = self.config.min_months // 2
            naive: List[float] = []
            drift: List[float] = []
            for month in range(start, len(logs)):
                steps = [later - earlier for earlier, later in pairwise(logs[:month])]
                naive.append(abs(logs[month] - logs[month - 1]))
                drift.append(abs(logs[month] - logs[month - 1] - fmean(steps)))
            naive_error, drift_error = fmean(naive), fmean(drift)
            rows.append(
                Backtest(
                    provider=provider,
                    forecasts=len(naive),
                    naive=naive_error,
                    drift=drift_error,
                    ratio=drift_error / naive_error if naive_error > 0 else 1.0,
                )
            )
        if not rows:
            self.logger.warning("No compute index of %d months: no forecast back-tested.", self.config.min_months)
        self.logger.info("Forecasts back-tested for %d providers.", len(rows))
        return rows
