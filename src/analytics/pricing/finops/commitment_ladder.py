from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from models.pricing.enums import FinOpsLever
from models.pricing.optimise.configuration import Configuration

type Points = List[Tuple[date, float]]
type Laddered = Tuple[Points, float]
type Terms = Tuple[float, float, int]


class CommitmentLadder:
    """Commit only the steady baseline of a growing workload: each month, the usage that stays on through the term.

    Attributes:
        TERM_MONTHS (ClassVar[Dict[str, int]]): The months of each commitment term.
        logger (Logger): The ladder logger.

    Notes:
        - The committable usage of a month is the share of its cost that machines on demand would bill (`share`).
        - Each month buys commitments up to the least committable usage of the term ahead (the waterline): a
          commitment is never left unused while it runs, a growth is covered as it settles, a peak stays on demand.
        - A committed dollar of on-demand usage costs `ratio` (the provider's best commitment for the use case's
          machines, its upfront fee spread over the term): the rest of the month is billed as before.
        - The share and the ratio come from the best configuration of the scenario's last stage with commitments
          only (`terms`): an approximation of a ladder item by item, documented as such.
    """

    TERM_MONTHS: ClassVar[Dict[str, int]] = {
        "1m": 1,
        "3m": 3,
        "6m": 6,
        "1y": 12,
        "2y": 24,
        "3y": 36,
        "4y": 48,
        "5y": 60,
    }

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the ladder.

        Args:
            logger (Optional[Logger]): The ladder logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _term(self, configuration: Configuration) -> int:
        """Get the term most of a configuration's committed cost uses.

        Args:
            configuration (Configuration): The configuration.

        Returns:
            int: The term in months (12 without commitment).
        """
        weights: Dict[int, float] = {}
        for item in configuration.items:
            if FinOpsLever.COMMITMENTS in item.levers:
                term = next((months for key, months in self.TERM_MONTHS.items() if f" {key}" in item.model), 12)
                weights[term] = weights.get(term, 0.0) + item.cost_usd
        return max(weights, key=lambda term: weights[term]) if weights else 12

    ############################
    # Publicly Exposed Methods #
    ############################

    def terms(self, configuration: Configuration) -> Optional[Terms]:
        """Read the commitment terms of a provider's best configuration.

        Args:
            configuration (Configuration): Its best configuration of the scenario's last stage, commitments allowed.

        Returns:
            Optional[Terms]: The share of the cost committable, the ratio of a committed to an on-demand dollar, and
                the term in months, `None` without commitment or baseline.
        """
        baseline = configuration.baseline()
        committed = [item for item in configuration.items if FinOpsLever.COMMITMENTS in item.levers]
        before = sum(item.baseline_usd or 0.0 for item in committed)
        if not committed or not baseline or before <= 0:
            return None
        after = sum(item.cost_usd for item in committed)
        return min(before / baseline, 1.0), min(after / before, 1.0), self._term(configuration)

    def ladder(self, monthly: Sequence[Tuple[date, float]], share: float, ratio: float, term: int) -> Laddered:
        """Lay the commitments of a monthly cost.

        Args:
            monthly (Sequence[Tuple[date, float]]): The cost of each month, on demand.
            share (float): The share of a month's cost committable (its machines).
            ratio (float): What a committed dollar of on-demand usage costs.
            term (int): The term of a commitment, in months.

        Returns:
            Laddered: The cost of each month with its commitments, and what they saved in all.
        """
        usage = [share * cost for _, cost in monthly]
        bought = [0.0] * len(usage)
        laddered: Points = []
        saved = 0.0
        for month, (end, cost) in enumerate(monthly):
            running = sum(bought[max(0, month - term + 1) : month])
            waterline = min(usage[month : month + term])
            bought[month] = max(waterline - running, 0.0)
            covered = running + bought[month]
            billed = cost - min(covered, usage[month]) + covered * ratio
            saved += cost - billed
            laddered.append((end, billed))
        self.logger.debug(
            "Commitment ladder: %d months, %.0f %% committable at %.0f %% of on demand, %d-month term, %.0f saved.",
            len(usage),
            share * 100,
            ratio * 100,
            term,
            saved,
        )
        return laddered, saved
