from __future__ import annotations

# Standard Library Imports.
import math
import re
from datetime import date
from logging import Logger, getLogger
from statistics import fmean
from typing import Dict, List, Optional, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.config.policy_event import PolicyEvent
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.data.monthly_value import MonthlyValue
from models.pricing.results.dynamics.event_effect import EventEffect


class EgressEventStudy:
    """Measure how the egress prices of the EU regions moved around a dated rule, against the other regions.

    Attributes:
        config (PricingConfig): The scope of the analysis (the rules, the window, the EU region patterns).
        eu (List[re.Pattern[str]]): The EU region patterns, as regular expressions.
        logger (Logger): The measure logger.

    Notes:
        - For each provider and region priced on both sides of the rule, the log of its mean price over the
          `event_window_months` after against the same months before. The effect is the EU regions' mean change
          minus the other regions' (a difference in differences): a rule aimed at EU customers that lowers only the
          EU prices shows a negative effect.
        - A rule not yet in force, or without a priced region on one side, gives no effect.
    """

    def __init__(self, config: PricingConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the measure.

        Args:
            config (PricingConfig): The scope of the analysis.
            logger (Optional[Logger]): The measure logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)
        self.eu = [
            re.compile("^" + ".*".join(re.escape(part) for part in pattern.split("%")) + "$", re.IGNORECASE)
            for pattern in config.eu_regions
        ]

    ############################
    # Internal Helpers Methods #
    ############################

    def _shift(self, day: date, months: int) -> date:
        """Move a day by whole months (to the first of the month).

        Args:
            day (date): The day.
            months (int): The months, negative to go back.

        Returns:
            date: The first day of the month reached.
        """
        index = day.year * 12 + day.month - 1 + months
        return date(index // 12, index % 12 + 1, 1)

    def _changes(self, values: List[MonthlyValue], event: PolicyEvent) -> Dict[str, float]:
        """Measure the log change of each region of a provider across a rule.

        Args:
            values (List[MonthlyValue]): The provider's monthly egress prices by region.
            event (PolicyEvent): The rule.

        Returns:
            Dict[str, float]: The log change of each region priced on both sides.
        """
        start, end = (
            self._shift(event.day, -self.config.event_window_months),
            self._shift(event.day, self.config.event_window_months),
        )
        sides: Dict[str, Tuple[List[float], List[float]]] = {}
        for value in values:
            if value.region is None or value.value <= 0 or not start <= value.month < end:
                continue
            before, after = sides.setdefault(value.region, ([], []))
            (before if value.month < event.day else after).append(value.value)
        changes = {
            region: math.log(fmean(after) / fmean(before))
            for region, (before, after) in sides.items()
            if before and after
        }
        if len(changes) < len(sides):
            self.logger.debug(
                "%s: %d regions priced on one side only left out.", event.title, len(sides) - len(changes)
            )
        self.logger.debug("%s: log changes of %d regions measured.", event.title, len(changes))
        return changes

    ############################
    # Publicly Exposed Methods #
    ############################

    def effects(self, egress: List[MonthlyValue]) -> List[EventEffect]:
        """Measure every rule's effect on every provider with egress prices on both sides.

        Args:
            egress (List[MonthlyValue]): The monthly egress prices by provider and region.

        Returns:
            List[EventEffect]: One row per rule and provider with a measured region.
        """
        rows: List[EventEffect] = []
        for event in self.config.events:
            for provider in CloudProvider:
                changes = self._changes([value for value in egress if value.provider is provider], event)
                if not changes:
                    continue
                eu = [change for region, change in changes.items() if any(pattern.match(region) for pattern in self.eu)]
                other = [
                    change
                    for region, change in changes.items()
                    if not any(pattern.match(region) for pattern in self.eu)
                ]
                rows.append(
                    EventEffect(
                        event=event.key,
                        provider=provider,
                        eu_regions=len(eu),
                        other_regions=len(other),
                        eu_change=fmean(eu) if eu else None,
                        other_change=fmean(other) if other else None,
                        effect=fmean(eu) - fmean(other) if eu and other else None,
                    )
                )
        self.logger.info("Egress event study: %d rule and provider effects measured.", len(rows))
        return rows
