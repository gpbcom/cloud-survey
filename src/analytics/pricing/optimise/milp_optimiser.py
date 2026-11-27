from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, OptimizeResult, milp

# First Party Imports.
from models.pricing.optimise.item_demand import ItemDemand
from models.pricing.optimise.offer_candidate import OfferCandidate

type Use = Tuple[int, int, float]
type Solution = Tuple[float, List[Use]]
type Row = Tuple[Dict[int, float], float, float]


class MilpOptimiser:
    """Search the cheapest configurations of a use case as a mixed-integer linear programme (HiGHS, through SciPy).

    Attributes:
        HOURS_COMMITTED (ClassVar[float]): The hours a month a committed instance is billed, used or not.
        MAX_INSTANCES (ClassVar[int]): The most instances of one offer a packed item may use.
        MAX_OFFERS (ClassVar[int]): The cheapest offers of an item the programme weighs (after the dominance filter).
        MIN_SHARE (ClassVar[float]): The least share of a packed item's per-instance vCPUs and memory an instance it
            uses must have (two halves, or a larger machine consolidating several, never a swarm of tiny ones).
        TIME_LIMIT_S (ClassVar[float]): The longest a solve may run, in seconds.
        GLOBAL (ClassVar[str]): The region of a price applying in every region.
        logger (Logger): The optimiser logger.

    Notes:
        - An item that is not packed picks one offer (binary `y`): its cost is its quantity times the offer's price.
        - A packed item (machines with a vCPU or memory minimum, billed per hour) uses whole instances of any offers
          (integer `k`, a binary `u` saying an offer is used, `u ≤ k ≤ 1000 u`): their vCPUs and memory must sum to
          at least those of
          the instances it needs. An on-demand instance is billed the hours it runs, a committed one (reserved,
          savings plan, commitment) 730 hours: the programme commits only where the usage pays for it.
        - With `co_locate`, every item sits in one region (binary `z` per region, one picked): a price named
          `global` fits any.
        - The next configurations exclude each one found (a no-good cut: the offers used may not all be used again)
          and solve again, so each is a different set of offers, cheapest first.
    """

    HOURS_COMMITTED: ClassVar[float] = 730.0
    MAX_INSTANCES: ClassVar[int] = 1000
    MAX_OFFERS: ClassVar[int] = 60
    MIN_SHARE: ClassVar[float] = 0.5
    TIME_LIMIT_S: ClassVar[float] = 20.0
    GLOBAL: ClassVar[str] = "global"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the optimiser.

        Args:
            logger (Optional[Logger]): The optimiser logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _offers(self, demand: ItemDemand) -> List[OfferCandidate]:
        """Get the offers of an item the programme weighs.

        Args:
            demand (ItemDemand): The item.

        Returns:
            List[OfferCandidate]: Its cheapest offers (a packed item's with a vCPU count and memory of at least
                `MIN_SHARE` of an instance needed, its cheapest per vCPU first).
        """
        if not demand.packed:
            return sorted(demand.candidates, key=lambda offer: offer.usd)[: self.MAX_OFFERS]
        vcpu = (demand.vcpu or 0) * self.MIN_SHARE
        memory = (demand.memory_gib or 0) * self.MIN_SHARE
        sized = [
            offer
            for offer in demand.candidates
            if offer.vcpu and offer.memory_gib and offer.vcpu >= vcpu and offer.memory_gib >= memory
        ]
        return sorted(sized, key=lambda offer: offer.usd / (offer.vcpu or 1))[: self.MAX_OFFERS]

    def _unit_cost(self, demand: ItemDemand, offer: OfferCandidate) -> float:
        """Get what one unit of a variable costs: an offer for the item's quantity, or one instance a month.

        Args:
            demand (ItemDemand): The item.
            offer (OfferCandidate): The offer.

        Returns:
            float: The cost, in US dollars a month.
        """
        if not demand.packed:
            return demand.quantity * offer.usd
        hours = self.HOURS_COMMITTED if offer.committed() else demand.hours_each
        return hours * offer.usd

    def _solve(self, cost: np.ndarray, rows: List[Row], integral: np.ndarray, upper: np.ndarray) -> OptimizeResult:
        """Solve the programme.

        Args:
            cost (np.ndarray): The cost of each variable.
            rows (List[Row]): Each constraint: its coefficients by variable, its lower and upper bound.
            integral (np.ndarray): Whether each variable is an integer.
            upper (np.ndarray): The upper bound of each variable.

        Returns:
            OptimizeResult: The solution (`success` false when none was found).
        """
        matrix = np.zeros((len(rows), len(cost)))
        lower_bounds, upper_bounds = np.zeros(len(rows)), np.zeros(len(rows))
        for index, (coefficients, low, high) in enumerate(rows):
            for column, value in coefficients.items():
                matrix[index, column] = value
            lower_bounds[index], upper_bounds[index] = low, high
        constraints = [LinearConstraint(matrix, lower_bounds, upper_bounds)] if rows else []
        return milp(
            cost,
            constraints=constraints,
            integrality=integral,
            bounds=Bounds(np.zeros(len(cost)), upper),
            options={"time_limit": self.TIME_LIMIT_S, "disp": False},
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def solve(self, demands: Sequence[ItemDemand], count: int, co_locate: bool = True) -> List[Solution]:
        """Search the cheapest configurations.

        Args:
            demands (Sequence[ItemDemand]): What each item needs, and its offers.
            count (int): The configurations wanted.
            co_locate (bool): Whether every item sits in one region.

        Returns:
            List[Solution]: Each configuration's cost, and the offers it uses: the item, the offer (its index in the
                item's `candidates`) and how many (1 for an item not packed, the instances for a packed one),
                cheapest first, empty when no configuration meets every item.
        """
        offers = [self._offers(demand) for demand in demands]
        if not demands or any(not item for item in offers):
            self.logger.warning("No configuration: an item has no offer the programme can weigh.")
            return []
        cost: List[float] = []
        integral: List[int] = []
        upper: List[float] = []
        rows: List[Row] = []
        binaries: Dict[Tuple[int, int], int] = {}
        counts: Dict[Tuple[int, int], int] = {}
        for item, (demand, weighed) in enumerate(zip(demands, offers, strict=True)):
            picks: Dict[int, float] = {}
            vcpus: Dict[int, float] = {}
            memory: Dict[int, float] = {}
            for position, offer in enumerate(weighed):
                if demand.packed:
                    counts[(item, position)] = len(cost)
                    cost.append(self._unit_cost(demand, offer))
                    integral.append(1)
                    upper.append(float(self.MAX_INSTANCES))
                    vcpus[counts[(item, position)]] = float(offer.vcpu or 0)
                    memory[counts[(item, position)]] = float(offer.memory_gib or 0)
                binaries[(item, position)] = len(cost)
                cost.append(0.0 if demand.packed else self._unit_cost(demand, offer))
                integral.append(1)
                upper.append(1.0)
                if demand.packed:
                    instances, marker = counts[(item, position)], binaries[(item, position)]
                    rows.append(({instances: 1.0, marker: -float(self.MAX_INSTANCES)}, -np.inf, 0.0))
                    rows.append(({instances: 1.0, marker: -1.0}, 0.0, np.inf))
                else:
                    picks[binaries[(item, position)]] = 1.0
            if demand.packed:
                if demand.vcpu:
                    rows.append((vcpus, demand.instances * demand.vcpu, np.inf))
                if demand.memory_gib:
                    rows.append((memory, demand.instances * demand.memory_gib, np.inf))
            else:
                rows.append((picks, 1.0, 1.0))
        regions = sorted({offer.region for weighed in offers for offer in weighed if offer.region != self.GLOBAL})
        if co_locate and regions:
            zones = {region: len(cost) + index for index, region in enumerate(regions)}
            for _ in regions:
                cost.append(0.0)
                integral.append(1)
                upper.append(1.0)
            rows.append(({column: 1.0 for column in zones.values()}, 1.0, 1.0))
            for (item, position), column in binaries.items():
                region = offers[item][position].region
                if region != self.GLOBAL:
                    rows.append(({column: 1.0, zones[region]: -1.0}, -np.inf, 0.0))
        solutions: List[Solution] = []
        vector, flags, limits = np.array(cost), np.array(integral), np.array(upper)
        for rank in range(count):
            result = self._solve(vector, rows, flags, limits)
            if not result.success or result.x is None:
                self.logger.info("No configuration %d: %s", rank + 1, result.message)
                break
            values = np.round(result.x).astype(int)
            used: List[Use] = []
            chosen = [column for (key, column) in binaries.items() if values[column] >= 1]
            for item, position in binaries:
                if values[binaries[(item, position)]] < 1:
                    continue
                amount = float(values[counts[(item, position)]]) if (item, position) in counts else 1.0
                if amount > 0:
                    used.append((item, demands[item].candidates.index(offers[item][position]), amount))
            solutions.append((float(result.fun), used))
            rows.append(({column: 1.0 for column in chosen}, -np.inf, float(len(chosen) - 1)))
        self.logger.info(
            "MILP: %d configurations of %d items (%d variables, %d constraints).",
            len(solutions),
            len(demands),
            len(cost),
            len(rows),
        )
        return solutions
