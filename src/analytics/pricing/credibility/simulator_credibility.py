from __future__ import annotations

# Standard Library Imports.
import statistics
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.compare.price_comparison import PriceComparison, StoredRegions
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.compare.compare_result import CompareResult
from models.pricing.credibility.cost_reference import CostReference
from models.pricing.credibility.credibility_check import CredibilityCheck
from models.pricing.enums import CompareMode, CredibilityVerdict, ReferenceMethod, RegionAggregate, ResidencyRule

type CheckSummary = Dict[str, float]


class SimulatorCredibility:
    """Check the simulated cost of each use case against the reference costs recomputed from official price lists.

    Attributes:
        AGREES (ClassVar[float]): The largest relative deviation of a simulated cost agreeing with its reference.
        NEAR (ClassVar[float]): The largest relative deviation of a simulated cost near its reference.
        GLOBAL (ClassVar[str]): The region of a price applying in every region.
        logger (Logger): The checker logger.

    Notes:
        - Each use case is simulated once, at every provider of its references, each provider's regions picked as
          those of its references, a line per region (`PriceComparison`, the usage assumptions in force).
        - A reference is matched with the line of its region, else with the provider's `global` line (a provider
          pricing every region alike).
        - Only the references recomputed from the official price lists are checked: a published estimate prices a
          comparable workload, never the same one.
    """

    AGREES: ClassVar[float] = 0.10
    NEAR: ClassVar[float] = 0.25
    GLOBAL: ClassVar[str] = "global"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the checker.

        Args:
            logger (Optional[Logger]): The checker logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _query(self, references: Sequence[CostReference]) -> CompareQuery:
        """Write the comparison simulating a use case at the regions of its references.

        Args:
            references (Sequence[CostReference]): The references of the use case.

        Returns:
            CompareQuery: The comparison: absolute US dollars a month, a line per region.
        """
        overrides: Dict[CloudProvider, List[str]] = {}
        for reference in references:
            overrides.setdefault(reference.provider, [])
            if reference.region not in overrides[reference.provider]:
                overrides[reference.provider].append(reference.region)
        return CompareQuery(
            mode=CompareMode.PROFILE,
            providers=list(overrides),
            residency=ResidencyRule.ANYWHERE,
            overrides=overrides,
            aggregate=RegionAggregate.BY_REGION,
            profile=references[0].profile,
        )

    def _simulated(self, result: CompareResult) -> Dict[Tuple[CloudProvider, str], float]:
        """Get the latest simulated cost of each provider and region.

        Args:
            result (CompareResult): The comparison.

        Returns:
            Dict[Tuple[CloudProvider, str], float]: The cost a month, by provider and region (`global` included).
        """
        return {(line.provider, line.region or self.GLOBAL): line.points[-1][1] for line in result.lines if line.points}

    ############################
    # Publicly Exposed Methods #
    ############################

    def verdict(self, reference: float, simulated: Optional[float]) -> Tuple[Optional[float], CredibilityVerdict]:
        """Grade a simulated cost against its reference.

        Args:
            reference (float): The reference cost a month.
            simulated (Optional[float]): The simulated cost a month, `None` when none.

        Returns:
            Tuple[Optional[float], CredibilityVerdict]: The relative deviation (simulated over reference, minus 1)
                and its verdict.
        """
        if simulated is None or reference <= 0:
            return None, CredibilityVerdict.NOT_SIMULATED
        deviation = simulated / reference - 1
        if abs(deviation) <= self.AGREES:
            return deviation, CredibilityVerdict.AGREES
        if abs(deviation) <= self.NEAR:
            return deviation, CredibilityVerdict.NEAR
        return deviation, CredibilityVerdict.DIVERGES

    def match(self, references: Sequence[CostReference], result: CompareResult) -> List[CredibilityCheck]:
        """Match the references of a use case with its simulated costs.

        Args:
            references (Sequence[CostReference]): The references of the use case.
            result (CompareResult): Its simulation.

        Returns:
            List[CredibilityCheck]: One check per recomputed reference.
        """
        simulated = self._simulated(result)
        checks: List[CredibilityCheck] = []
        for reference in references:
            if reference.method != ReferenceMethod.RECOMPUTED:
                continue
            cost = simulated.get((reference.provider, reference.region))
            via = ""
            if cost is None:
                cost = simulated.get((reference.provider, self.GLOBAL))
                via = "the provider's global prices" if cost is not None else ""
            deviation, verdict = self.verdict(reference.monthly_usd, cost)
            missing = [note for note in result.notes if note.startswith(f"{reference.provider.value}:")]
            why = missing if verdict == CredibilityVerdict.NOT_SIMULATED else []
            note = ", ".join(filter(None, [via, *why]))[:600]
            checks.append(
                CredibilityCheck(
                    profile=reference.profile,
                    provider=reference.provider,
                    region=reference.region,
                    reference_usd=reference.monthly_usd,
                    simulated_usd=cost,
                    deviation=deviation,
                    verdict=verdict,
                    comparability=reference.comparability,
                    note=note,
                )
            )
        self.logger.debug("%d checks of %s matched.", len(checks), references[0].profile if references else "-")
        return checks

    async def run(
        self,
        comparison: PriceComparison,
        references: Sequence[CostReference],
        profiles: Dict[str, UsageProfile],
        stored: StoredRegions,
    ) -> List[CredibilityCheck]:
        """Simulate every use case of the references and check each against its references.

        Args:
            comparison (PriceComparison): The simulator.
            references (Sequence[CostReference]): The references.
            profiles (Dict[str, UsageProfile]): The usage profiles, by name.
            stored (StoredRegions): The stored regions of each provider.

        Returns:
            List[CredibilityCheck]: One check per recomputed reference of a stored profile.

        Raises:
            StorageError: If the prices cannot be read.
        """
        by_profile: Dict[str, List[CostReference]] = {}
        for reference in references:
            if reference.method == ReferenceMethod.RECOMPUTED:
                by_profile.setdefault(reference.profile, []).append(reference)
        checks: List[CredibilityCheck] = []
        for name, group in sorted(by_profile.items()):
            if name not in profiles:
                self.logger.warning("The use case %r of %d references is not stored: not checked.", name, len(group))
                continue
            self.logger.info("Simulating %r at %d provider regions.", name, len(group))
            result = await comparison.run(self._query(group), profiles, stored)
            checks.extend(self.match(group, result))
        self.logger.info("%d simulated costs checked against their references.", len(checks))
        return checks

    def summary(self, checks: Sequence[CredibilityCheck]) -> CheckSummary:
        """Sum the checks up.

        Args:
            checks (Sequence[CredibilityCheck]): The checks.

        Returns:
            CheckSummary: The checks, those simulated, the shares agreeing and near (of those simulated), and the
                median absolute deviation.
        """
        simulated = [check for check in checks if check.deviation is not None]
        deviations = [abs(check.deviation) for check in simulated if check.deviation is not None]
        count = len(simulated) or 1
        return {
            "checks": float(len(checks)),
            "simulated": float(len(simulated)),
            "agrees": sum(1 for check in simulated if check.verdict == CredibilityVerdict.AGREES) / count,
            "near": sum(1 for check in simulated if check.verdict == CredibilityVerdict.NEAR) / count,
            "median_abs_deviation": statistics.median(deviations) if deviations else 0.0,
        }
