from __future__ import annotations

# Standard Library Imports.
import heapq
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Set, Tuple

# First Party Imports.
from models.pricing.enums import ConfigurationKind

type Picks = Tuple[int, ...]
type RankedPick = Tuple[float, Picks]


class RankedEnumerator:
    """Rank the configurations of a use case whose items are chosen independently: the k cheapest, and the spread.

    Attributes:
        SPREAD (ClassVar[Dict[ConfigurationKind, float]]): The rank of the offer of each item each spread pick takes,
            as a share of the offers (0.5 the median offer).
        logger (Logger): The enumerator logger.

    Notes:
        - Each item has its offers' costs, cheapest first. A configuration is one offer per item, its cost the sum.
        - `best` enumerates the k cheapest configurations exactly, best first (the k smallest sums of sorted lists): a
          heap of configurations, each popped one pushing the configurations moving one item to its next offer.
        - `spread` picks the median, the 90th-percentile and the dearest offer of every item: a typical, a poor and
          the worst compliant pick, beside the best.
    """

    SPREAD: ClassVar[Dict[ConfigurationKind, float]] = {
        ConfigurationKind.MEDIAN: 0.5,
        ConfigurationKind.P90: 0.9,
        ConfigurationKind.DEAREST: 1.0,
    }

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the enumerator.

        Args:
            logger (Optional[Logger]): The enumerator logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def best(self, costs: Sequence[Sequence[float]], count: int) -> List[RankedPick]:
        """Enumerate the cheapest configurations.

        Args:
            costs (Sequence[Sequence[float]]): The cost of each offer of each item, cheapest first.
            count (int): The configurations wanted.

        Returns:
            List[RankedPick]: Each configuration's cost and the offer of each item (its index), cheapest first,
                empty when an item has no offer.
        """
        if not costs or any(not item for item in costs) or count <= 0:
            self.logger.warning("No configuration to rank: an item has no offer (or none is wanted).")
            return []
        start: Picks = tuple(0 for _ in costs)
        heap: List[RankedPick] = [(sum(item[0] for item in costs), start)]
        seen: Set[Picks] = {start}
        ranked: List[RankedPick] = []
        while heap and len(ranked) < count:
            total, picks = heapq.heappop(heap)
            ranked.append((total, picks))
            for index, pick in enumerate(picks):
                if pick + 1 < len(costs[index]):
                    following = (*picks[:index], pick + 1, *picks[index + 1 :])
                    if following not in seen:
                        seen.add(following)
                        cost = total - costs[index][pick] + costs[index][pick + 1]
                        heapq.heappush(heap, (cost, following))
        self.logger.debug("%d configurations ranked over %d items.", len(ranked), len(costs))
        return ranked

    def spread(self, costs: Sequence[Sequence[float]]) -> Dict[ConfigurationKind, RankedPick]:
        """Pick the median, the 90th-percentile and the dearest offer of every item.

        Args:
            costs (Sequence[Sequence[float]]): The cost of each offer of each item, cheapest first.

        Returns:
            Dict[ConfigurationKind, RankedPick]: Each spread pick's cost and offers, empty when an item has no offer.
        """
        if not costs or any(not item for item in costs):
            return {}
        picks: Dict[ConfigurationKind, RankedPick] = {}
        for kind, share in self.SPREAD.items():
            chosen = tuple(round(share * (len(item) - 1)) for item in costs)
            picks[kind] = (sum(item[pick] for item, pick in zip(costs, chosen, strict=True)), chosen)
        self.logger.debug("Spread of %d items picked.", len(costs))
        return picks
