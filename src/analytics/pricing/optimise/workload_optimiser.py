from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.costing.item_resolver import ItemResolver
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.location.region_locator import RegionLocator
from analytics.pricing.optimise.candidate_finder import CandidateFinder
from analytics.pricing.optimise.dominance_filter import DominanceFilter
from analytics.pricing.optimise.milp_optimiser import MilpOptimiser, Solution
from analytics.pricing.optimise.ranked_enumerator import RankedEnumerator, RankedPick
from models.cloud.enums import CloudProvider, PriceUnit
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import ConfigurationKind, OptimisationMethod
from models.pricing.optimise.configuration import Configuration
from models.pricing.optimise.configuration_item import ConfigurationItem
from models.pricing.optimise.item_demand import ItemDemand
from models.pricing.optimise.offer_candidate import OfferCandidate

type Found = Tuple[List[Configuration], List[str]]
type Offers = Dict[str, List[OfferCandidate]]


class WorkloadOptimiser:
    """Find the best set of services of a use case at each provider, its ranked alternatives and its spread.

    Attributes:
        GLOBAL (ClassVar[str]): The region of a price applying in every region.
        calculator (WorkloadCalculator): Bills each item under the usage assumptions.
        locator (RegionLocator): Names each offer's region as its curated region.
        finder (CandidateFinder): Finds the offers of each item among every priced service.
        dominance (DominanceFilter): Leaves out the offers never worth picking.
        enumerator (RankedEnumerator): Ranks the configurations of independent items, and picks the spread.
        optimiser (MilpOptimiser): Solves the programme packing the machines, weighing the commitments, one region.
        logger (Logger): The optimiser logger.

    Notes:
        - Step 1: every item's offers among every priced service, matched by capability (`CandidateFinder`), each
          provider keeping its offers in its own regions chosen (a zone named as its region), the dominated ones
          left out (`DominanceFilter`).
        - Step 2 (`separable`): each item its cheapest offer, then the next configurations ranked exactly.
        - Step 3 (`milp`): the machines packed (several instances of any shape meeting the vCPUs and memory), the
          commitments weighed (`commitments`), every item in one region (`co_locate`).
        - A service without equivalent at a provider is replaced by its item's fallbacks, or left out when optional
          (`ItemResolver`), before the provider is optimised: the notes say so.
        - Either way, the spread (median, 90th-percentile and dearest offer of each item) shows how much choosing
          well matters at the provider.
        - The costs are list prices: the free tiers are not applied, the volume tiers past the first are not read.
    """

    GLOBAL: ClassVar[str] = "global"

    def __init__(
        self,
        calculator: WorkloadCalculator,
        locator: RegionLocator,
        finder: CandidateFinder,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the optimiser.

        Args:
            calculator (WorkloadCalculator): Bills each item under the usage assumptions.
            locator (RegionLocator): Names each offer's region as its curated region.
            finder (CandidateFinder): Finds the offers of each item.
            logger (Optional[Logger]): The optimiser logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.calculator, self.locator, self.finder = calculator, locator, finder
        self.dominance = DominanceFilter(self.logger)
        self.enumerator = RankedEnumerator(self.logger)
        self.optimiser = MilpOptimiser(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _packable(self, item: UsageItem) -> bool:
        """Say whether an item's machines may be packed (several instances of any shape).

        Args:
            item (UsageItem): The item.

        Returns:
            bool: Whether it is billed per hour with a vCPU or memory minimum.
        """
        vcpu, memory = self.finder.minimums(item)
        return item.unit == PriceUnit.HOUR and (vcpu is not None or memory is not None)

    def _own(self, offers: Sequence[OfferCandidate], choices: Sequence[RegionChoice]) -> List[OfferCandidate]:
        """Keep each provider's offers in its own regions chosen, each named as its curated region.

        Args:
            offers (Sequence[OfferCandidate]): The offers read over every region chosen at some provider.
            choices (Sequence[RegionChoice]): The regions chosen at each provider.

        Returns:
            List[OfferCandidate]: The offers kept (a `global` price always).
        """
        allowed = {choice.provider: set(choice.regions) for choice in choices}
        kept: List[OfferCandidate] = []
        for offer in offers:
            if offer.region == self.GLOBAL:
                kept.append(offer)
            elif offer.region in allowed.get(offer.provider, set()):
                place = self.locator.locate(offer.provider, offer.region)
                kept.append(offer.model_copy(update={"region": place.code if place else offer.region}))
        return kept

    async def _offers(
        self, profile: UsageProfile, choices: Sequence[RegionChoice], relaxed: bool, commitments: bool
    ) -> Offers:
        """Find every item's offers at the eligible providers.

        Args:
            profile (UsageProfile): The use case.
            choices (Sequence[RegionChoice]): The eligible providers and their regions.
            relaxed (bool): Whether the packable items' vCPU and memory minimums are dropped.
            commitments (bool): Whether committed prices are read for the packable items.

        Returns:
            Offers: The offers of each item, by item label, dominated ones left out.

        Raises:
            StorageReadError: If they cannot be read.
        """
        providers = [choice.provider for choice in choices]
        regions = sorted({region for choice in choices for region in choice.regions})
        found: Offers = {}
        for item in ItemResolver(self.logger).priced_items(profile):
            packed = relaxed and self._packable(item)
            read = await self.finder.find(item, providers, regions, packed, commitments and packed)
            found[item.label] = self.dominance.prune(self._own(read, choices))
        return found

    def _demands(
        self, profile: UsageProfile, provider: CloudProvider, offers: Offers, packing: bool
    ) -> List[ItemDemand]:
        """Write what each item needs at a provider.

        Args:
            profile (UsageProfile): The use case.
            provider (CloudProvider): The provider (its billing rules).
            offers (Offers): The offers of each item.
            packing (bool): Whether the packable items are packed.

        Returns:
            List[ItemDemand]: Each item's quantity billed, its packing, and its offers at the provider.
        """
        demands: List[ItemDemand] = []
        for item, quantity, _ in self.calculator.bill(profile, provider):
            layered = self.calculator.assumptions.layered(item, profile)
            hours = layered.value("hours_per_day") * layered.value("active_days") * layered.value("uptime")
            vcpu, memory = self.finder.minimums(item)
            packed = packing and self._packable(item) and hours > 0
            demands.append(
                ItemDemand(
                    label=item.label,
                    unit=item.unit.value,
                    quantity=float(quantity),
                    packed=packed,
                    hours_each=hours or 730.0,
                    instances=float(quantity) / hours if packed else 0.0,
                    vcpu=float(vcpu) if vcpu is not None else None,
                    memory_gib=float(memory) if memory is not None else None,
                    candidates=[offer for offer in offers.get(item.label, []) if offer.provider == provider],
                )
            )
        return demands

    def _configuration(
        self,
        provider: CloudProvider,
        demands: Sequence[ItemDemand],
        pick: RankedPick,
        kind: ConfigurationKind,
        rank: int,
        best: float,
    ) -> Configuration:
        """Write a configuration of independent items.

        Args:
            provider (CloudProvider): The provider.
            demands (Sequence[ItemDemand]): Each item's needs and its offers, cheapest first.
            pick (RankedPick): The configuration's cost and the offer of each item.
            kind (ConfigurationKind): What it stands for.
            rank (int): Its rank.
            best (float): The cost of the best configuration.

        Returns:
            Configuration: The configuration.
        """
        total, picks = pick
        items = [
            ConfigurationItem(
                label=demand.label,
                offer=offer.offer or offer.service,
                service=offer.service,
                region=offer.region,
                model=offer.model,
                quantity=demand.quantity,
                unit=demand.unit,
                unit_usd=offer.usd,
                cost_usd=demand.quantity * offer.usd,
            )
            for demand, index in zip(demands, picks, strict=True)
            for offer in [demand.candidates[index]]
        ]
        return Configuration(
            provider=provider,
            kind=kind,
            rank=rank,
            method=OptimisationMethod.SEPARABLE,
            total_usd=total,
            gap=total / best - 1 if best > 0 else 0.0,
            items=items,
        )

    def _solved(
        self, provider: CloudProvider, demands: Sequence[ItemDemand], solution: Solution, rank: int, best: float
    ) -> Configuration:
        """Write a configuration found by the programme.

        Args:
            provider (CloudProvider): The provider.
            demands (Sequence[ItemDemand]): Each item's needs and its offers.
            solution (Solution): The configuration's cost and the offers it uses.
            rank (int): Its rank.
            best (float): The cost of the best configuration.

        Returns:
            Configuration: The configuration (a packed item an entry per offer it combines).
        """
        total, used = solution
        items: List[ConfigurationItem] = []
        for item, index, amount in used:
            demand, offer = demands[item], demands[item].candidates[index]
            hours = 730.0 if offer.committed() else demand.hours_each
            unit_usd = hours * offer.usd if demand.packed else offer.usd
            quantity = amount if demand.packed else demand.quantity
            items.append(
                ConfigurationItem(
                    label=demand.label,
                    offer=offer.offer or offer.service,
                    service=offer.service,
                    region=offer.region,
                    model=f"{offer.model} {offer.term}" if offer.committed() else offer.model,
                    quantity=quantity,
                    unit="instances" if demand.packed else demand.unit,
                    unit_usd=unit_usd,
                    cost_usd=quantity * unit_usd,
                )
            )
        kind = ConfigurationKind.BEST if rank == 1 else ConfigurationKind.ALTERNATIVE
        return Configuration(
            provider=provider,
            kind=kind,
            rank=rank,
            method=OptimisationMethod.MILP,
            total_usd=total,
            gap=total / best - 1 if best > 0 else 0.0,
            items=items,
        )

    def _provider(
        self, query: CompareQuery, profile: UsageProfile, provider: CloudProvider, strict: Offers, relaxed: Offers
    ) -> Found:
        """Optimise a use case at a provider.

        Args:
            query (CompareQuery): The method, the alternatives wanted, the commitments and the co-location.
            profile (UsageProfile): The use case.
            provider (CloudProvider): The provider.
            strict (Offers): The offers meeting each item's minimums.
            relaxed (Offers): The offers a packed item may combine (empty for the separable method).

        Returns:
            Found: The configurations (best, alternatives, spread) and what was left out.
        """
        priced = [label for label, offers in strict.items() if any(offer.provider == provider for offer in offers)]
        profile, substitutions = self.calculator.resolver.resolve(profile, priced)
        changes = [f"{provider.value}: {change}" for change in substitutions]
        separable = self._demands(profile, provider, strict, False)
        missing = [demand.label for demand in separable if not demand.candidates]
        if missing:
            self.logger.info("%s has no offer for %s: no configuration.", provider.value, ", ".join(missing))
            return [], [*changes, f"{provider.value}: no offer for {', '.join(missing)}."]
        ordered = [
            demand.model_copy(update={"candidates": sorted(demand.candidates, key=lambda offer: offer.usd)})
            for demand in separable
        ]
        costs = [[demand.quantity * offer.usd for offer in demand.candidates] for demand in ordered]
        configurations: List[Configuration] = []
        if query.method == OptimisationMethod.MILP:
            packed = self._demands(profile, provider, {**strict, **relaxed}, True)
            solutions = self.optimiser.solve(packed, query.alternatives + 1, query.co_locate)
            best = solutions[0][0] if solutions else 0.0
            configurations = [
                self._solved(provider, packed, solution, rank, best) for rank, solution in enumerate(solutions, 1)
            ]
        if not configurations:
            ranked = self.enumerator.best(costs, query.alternatives + 1)
            best = ranked[0][0] if ranked else 0.0
            configurations = [
                self._configuration(
                    provider,
                    ordered,
                    pick,
                    ConfigurationKind.BEST if rank == 1 else ConfigurationKind.ALTERNATIVE,
                    rank,
                    best,
                )
                for rank, pick in enumerate(ranked, 1)
            ]
        best = configurations[0].total_usd if configurations else 0.0
        for rank, (kind, pick) in enumerate(self.enumerator.spread(costs).items(), len(configurations) + 1):
            configurations.append(self._configuration(provider, ordered, pick, kind, rank, best))
        self.logger.info(
            "%s: %d configurations of %r, the best %.2f USD a month.",
            provider.value,
            len(configurations),
            profile.name,
            best,
        )
        return configurations, changes

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, query: CompareQuery, profile: UsageProfile, choices: Sequence[RegionChoice]) -> Found:
        """Optimise a use case at every eligible provider.

        Args:
            query (CompareQuery): The method, the alternatives wanted, the commitments and the co-location.
            profile (UsageProfile): The use case.
            choices (Sequence[RegionChoice]): The regions chosen at each provider.

        Returns:
            Found: The configurations of every provider, and what was left out.

        Raises:
            StorageReadError: If the offers cannot be read.
        """
        eligible = [choice for choice in choices if choice.eligible()]
        notes = [f"{choice.provider.value}: {choice.reason}" for choice in choices if not choice.eligible()]
        if not profile.items:
            self.logger.warning("The use case %r has no item: nothing to optimise.", profile.name)
            return [], [*notes, f"The use case {profile.name} has no item."]
        strict = await self._offers(profile, eligible, False, False)
        relaxed: Offers = {}
        if query.method == OptimisationMethod.MILP:
            relaxed = {
                label: offers
                for label, offers in (await self._offers(profile, eligible, True, query.commitments)).items()
                if any(item.label == label and self._packable(item) for item in ItemResolver().priced_items(profile))
            }
        configurations: List[Configuration] = []
        for choice in eligible:
            found, left = self._provider(query, profile, choice.provider, strict, relaxed)
            configurations.extend(found)
            notes.extend(left)
        self.logger.info(
            "Use case %r optimised (%s) at %d providers: %d configurations.",
            profile.name,
            query.method.value,
            len(eligible),
            len(configurations),
        )
        return configurations, notes
