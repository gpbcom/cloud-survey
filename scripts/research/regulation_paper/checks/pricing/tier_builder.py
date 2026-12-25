from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from scripts.research.regulation_paper.checks.pricing.tier_schedule import TierSchedule
from scripts.research.regulation_paper.checks.pricing.usd_rates import UsdRates
from scripts.research.regulation_paper.models.data.price_row import PriceRow
from scripts.research.regulation_paper.models.enums import RateRule


class TierBuilder:
    """Turn the stored rows of one priced item into the tiers in force on a day, in US dollars per normalized unit.

    Attributes:
        rates (UsdRates): Converts the prices to US dollars.
        logger (Logger): The builder logger.

    Notes:
        A row is in force from its effective date (the day it was read when none) until a newer version replaced it.
        A tier keeps its latest rows. When several start the same day (the same tier repeated by several services,
        or a scraped page mixing regions), the rate rule combines their prices. A raw unit holding several
        normalized units (`1M requests`) is divided out: prices and tier starts are per normalized unit.
    """

    def __init__(self, rates: UsdRates, logger: Optional[Logger] = None) -> None:
        """Initialize the builder.

        Args:
            rates (UsdRates): Converts the prices to US dollars.
            logger (Optional[Logger]): The builder logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.rates = rates

    ############################
    # Publicly Exposed Methods #
    ############################

    def build(self, rows: Sequence[PriceRow], rule: RateRule, day: date) -> TierSchedule:
        """Build the tiers in force on a day.

        Args:
            rows (Sequence[PriceRow]): The rows of one priced item, every version.
            rule (RateRule): How the prices of one tier are combined.
            day (date): The day.

        Returns:
            TierSchedule: The tiers (none before the first price read, or without exchange rate).
        """
        self.logger.info("Build the tiers in force on a day (rows=%d, rule=%s, day=%s).", len(rows), rule, day)
        latest: Dict[float, Tuple[date, List[float]]] = {}
        for row in rows:
            price = self.rates.usd(row.price / row.unit_factor, row.currency)
            if price is None or not row.in_force(day):
                continue
            tier, start = row.tier_start * row.unit_factor, row.start()
            kept = latest.get(tier)
            if kept is None or start > kept[0]:
                latest[tier] = (start, [price])
            elif start == kept[0]:
                kept[1].append(price)
        return TierSchedule([(tier, rule.pick(prices)) for tier, (_, prices) in latest.items()], self.logger)
