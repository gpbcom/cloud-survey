from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional, Sequence, Tuple


class TierSchedule:
    """The tiers of a volume-priced service in force on a day: what a volume costs.

    Attributes:
        tiers (List[Tuple[float, float]]): The tiers: where each starts (GiB) and its price per GiB, by start.
        logger (Logger): The schedule logger.
    """

    def __init__(self, tiers: Sequence[Tuple[float, float]], logger: Optional[Logger] = None) -> None:
        """Initialize the schedule.

        Args:
            tiers (Sequence[Tuple[float, float]]): The tiers: where each starts and its price per GiB.
            logger (Optional[Logger]): The schedule logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.tiers = sorted(tiers)

    ############################
    # Publicly Exposed Methods #
    ############################

    def first_paid(self) -> Optional[float]:
        """Get the price of the first paid tier (the headline rate).

        Returns:
            Optional[float]: Its price per GiB, 0 when every tier is free, `None` without tier.
        """
        self.logger.info("Get the price of the first paid tier (the headline rate).")
        if not self.tiers:
            return None
        return next((price for _, price in self.tiers if price > 0), 0.0)

    def cost(self, volume: float, free: float) -> float:
        """Price a volume, its first GiB free.

        Args:
            volume (float): The volume, in GiB.
            free (float): The free allowance, in GiB.

        Returns:
            float: What the volume costs, in US dollars.
        """
        self.logger.info("Price a volume, its first GiB free (volume=%s, free=%s).", volume, free)
        total = 0.0
        for position, (start, price) in enumerate(self.tiers):
            end = self.tiers[position + 1][0] if position + 1 < len(self.tiers) else volume
            billed = min(volume, end) - max(start, free)
            total += max(billed, 0.0) * price
        return total
