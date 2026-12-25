from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Set, Tuple

# First Party Imports.
from analytics.pricing.compare.price_scale import PriceScale
from analytics.pricing.costing.free_offer_matcher import FreeOfferMatcher, ProductNames
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.evolution.price_evolution import PriceEvolution
from analytics.pricing.evolution.unit_converter import UnitConverter
from analytics.pricing.finops.commitment_ladder import CommitmentLadder, Terms
from analytics.pricing.growth.coster import GrowthCoster
from analytics.pricing.location.region_locator import RegionLocator
from analytics.pricing.optimise.candidate_finder import CandidateFinder
from analytics.pricing.optimise.workload_optimiser import WorkloadOptimiser
from analytics.pricing.profiles.profile_cost_history import ProfileCostHistory
from models.cloud.enums import CloudProvider
from models.cloud.prices.facts.free_tier import FreeTier
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.line import CompareLine
from models.pricing.compare.query import CompareQuery
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.compare.result import CompareResult
from models.pricing.enums import (
    CompareMode,
    ConfigurationKind,
    CostPeriod,
    FinOpsLever,
    OptimisationMethod,
    PriceLineMode,
    PriceValueMode,
)
from models.pricing.evolution.config import EvolutionConfig
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.growth.catalog import GrowthCatalog
from models.pricing.growth.line import GrowthLine
from models.pricing.growth.scenario import GrowthScenario
from models.pricing.growth.stage_prices import StagePrices
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.profiles.free_offer import FreeOffer
from models.pricing.profiles.item_price_series import ItemPriceSeries
from storage.repositories.pricing.profile_cost_queries import ProfileCostQueries
from storage.storage import Storage

type StoredRegions = Dict[CloudProvider, List[str]]


class PriceComparison:
    """Compare the providers on a use case, on equivalent services or over a company's growth, where it is.

    Attributes:
        storage (Storage): The open storage.
        config (EvolutionConfig): The scope of the price charts (units, first month, time limit).
        catalog (RegionCatalog): Where the countries and the regions are.
        growth (GrowthCatalog): The growth scenarios, the redundancy factors and the credit currencies.
        assumptions (AssumptionSet): The usage assumptions and the billing rules.
        locator (RegionLocator): Picks each provider's regions from the company's location.
        history (ProfileCostHistory): Reads the monthly prices of the items of a profile.
        queries (ProfileCostQueries): Reads the stored regions and the concepts' products.
        calculator (WorkloadCalculator): Costs a profile under the usage assumptions.
        coster (GrowthCoster): Costs a growth scenario.
        matcher (FreeOfferMatcher): Finds the free offers applying to a profile.
        scale (PriceScale): Makes one value of the regions, or indexes on a reference provider.
        optimiser (WorkloadOptimiser): Finds the best set of services of a use case at each provider (`optimise`).
        ladder (CommitmentLadder): Commits the steady baseline of a growth scenario (lever `commitments`).
        logger (Logger): The comparison logger.

    Notes:
        - The regions of each provider are chosen from the company's country and residency rule (or picked), then the
          prices are read region by region over the regions chosen at every provider, each provider keeping its own
          (two providers may name different places alike: `ap-southeast-1` is Singapore at AWS, Hong Kong at Huawei).
        - Use case (profile): the cost of the profile at each provider and region, in US dollars per month or year,
          the always-free quotas applied, times the redundancy factor, then the regions made one value.
        - Use case (category) and equivalent services: the monthly median of the services (`PriceEvolution`), over
          the regions chosen.
        - Growth: each stage's profile at each provider, month by month from the founding (`GrowthCoster`).
        - The reference index divides every line by the reference provider's line of the month, times 100.
        - Optimise: the best set of services of a use case at each provider among every priced service, its ranked
          alternatives and its spread (`WorkloadOptimiser`).
    """

    def __init__(
        self,
        storage: Storage,
        config: EvolutionConfig,
        catalog: RegionCatalog,
        growth: GrowthCatalog,
        assumptions: AssumptionSet,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the comparison.

        Args:
            storage (Storage): The open storage.
            config (EvolutionConfig): The scope of the price charts.
            catalog (RegionCatalog): Where the countries and the regions are.
            growth (GrowthCatalog): The growth scenarios, the redundancy factors and the credit currencies.
            assumptions (AssumptionSet): The usage assumptions and the billing rules.
            logger (Optional[Logger]): The comparison logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage, self.config, self.catalog = storage, config, catalog
        self.growth, self.assumptions = growth, assumptions
        self.locator = RegionLocator(catalog)
        self.history = ProfileCostHistory(storage, config)
        self.queries = ProfileCostQueries(storage.database, config.timeout_s)
        self.calculator = WorkloadCalculator(assumptions, UsageQuantifier(config.durations))
        self.coster = GrowthCoster(self.calculator)
        self.matcher = FreeOfferMatcher(config.durations, growth)
        self.scale = PriceScale()
        self.optimiser = WorkloadOptimiser(
            self.calculator, self.locator, CandidateFinder(self.queries, UnitConverter(config.durations))
        )
        self.ladder = CommitmentLadder(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _providers(self, query: CompareQuery, stored: StoredRegions) -> List[CloudProvider]:
        """Get the providers compared.

        Args:
            query (CompareQuery): The comparison.
            stored (StoredRegions): The stored regions of each provider.

        Returns:
            List[CloudProvider]: Those picked, else every provider with prices.
        """
        return list(query.providers) or list(stored)

    def _union(self, choices: Sequence[RegionChoice]) -> List[str]:
        """Get every region chosen at some provider.

        Args:
            choices (Sequence[RegionChoice]): The regions chosen at each provider.

        Returns:
            List[str]: The regions, sorted.
        """
        return sorted({region for choice in choices for region in choice.regions})

    def _kept(self, series: Sequence[ItemPriceSeries], choices: Sequence[RegionChoice]) -> List[ItemPriceSeries]:
        """Keep the prices of each provider in its own regions chosen, each stored code read as its region.

        Args:
            series (Sequence[ItemPriceSeries]): The prices read over every region chosen at some provider.
            choices (Sequence[RegionChoice]): The regions chosen at each provider.

        Returns:
            List[ItemPriceSeries]: The prices of each provider in its regions (a `global` price always), a zone or a
                local zone named as its region (`eu-west-3-wl1-cmn1` is `eu-west-3`), the calculator keeping the
                cheapest of a region's codes.
        """
        allowed: Dict[CloudProvider, Set[str]] = {choice.provider: set(choice.regions) for choice in choices}
        self.logger.debug("Keeping the prices of %d providers in their own regions.", len(allowed))
        kept: List[ItemPriceSeries] = []
        for line in series:
            if line.region == WorkloadCalculator.GLOBAL:
                kept.append(line)
            elif line.region in allowed.get(line.provider, set()):
                place = self.locator.locate(line.provider, line.region)
                kept.append(line.model_copy(update={"region": place.code if place else line.region}))
        return kept

    def _finish(
        self, query: CompareQuery, lines: List[CompareLine], choices: List[RegionChoice], unit: str, notes: List[str]
    ) -> CompareResult:
        """Make one value of each provider's regions, then index on the reference provider if asked.

        Args:
            query (CompareQuery): The comparison.
            lines (List[CompareLine]): The lines, by provider (and region).
            choices (List[RegionChoice]): The regions chosen at each provider.
            unit (str): What the absolute values are.
            notes (List[str]): What was left out, and why.

        Returns:
            CompareResult: What the comparison draws.
        """
        merged = self.scale.aggregate(lines, query.aggregate)
        if not merged:
            self.logger.warning("The comparison %s draws no line (%d notes).", query.mode.value, len(notes))
        if query.value_mode == PriceValueMode.REFERENCE_INDEX and merged:
            reference = query.reference or merged[0].provider
            indexed = self.scale.reference(merged, reference)
            if not indexed:
                notes = [
                    *notes,
                    f"The reference provider {reference.value} has no price: the absolute prices are drawn.",
                ]
            else:
                return CompareResult(
                    lines=indexed,
                    choices=choices,
                    unit="index",
                    value_mode=PriceValueMode.REFERENCE_INDEX,
                    reference=reference,
                    notes=notes,
                )
        return CompareResult(lines=merged, choices=choices, unit=unit, notes=notes)

    def _unit(self, period: CostPeriod) -> str:
        """Describe the unit of a workload cost.

        Args:
            period (CostPeriod): The period.

        Returns:
            str: E.g. `$/month` (short: it follows every value of the axis).
        """
        return f"$/{period.value}"

    def _growth_lines(self, line: GrowthLine, period: CostPeriod, founded: date) -> List[CompareLine]:
        """Draw the cost of a growth scenario at a provider: its history solid, its projection dashed.

        Args:
            line (GrowthLine): The scenario's cost at the provider.
            period (CostPeriod): A cost per month or per company year.
            founded (date): The founding.

        Returns:
            List[CompareLine]: The history line, and the projected line from the last month of history.
        """
        points = self.coster.per_year(line.monthly, founded) if period == CostPeriod.YEAR else list(line.monthly)
        if not points:
            return []
        cut = line.projected_from
        past = [point for point in points if cut is None or point[0] < cut]
        ahead = [point for point in points if cut is not None and point[0] >= cut]
        note = f"{line.regions} · free tiers and credits saved {line.free_saved:,.0f}"[:600]
        drawn = (
            [
                CompareLine(
                    key=line.provider.value, label=line.provider.value, provider=line.provider, points=past, note=note
                )
            ]
            if past
            else []
        )
        if ahead:
            joined = past[-1:] + ahead
            drawn.append(
                CompareLine(
                    key=f"{line.provider.value}|projected",
                    label=f"{line.provider.value} (projected)",
                    provider=line.provider,
                    points=joined,
                    note=f"{note} · priced at the latest prices",
                    dashed=True,
                )
            )
        return drawn

    async def _names(self, profiles: Sequence[UsageProfile], providers: Sequence[CloudProvider]) -> ProductNames:
        """Read the products of the concept of each item at each provider.

        Args:
            profiles (Sequence[UsageProfile]): The profiles.
            providers (Sequence[CloudProvider]): The providers.

        Returns:
            ProductNames: The names of the products, by provider and item label.

        Raises:
            StorageReadError: If they cannot be read.
        """
        names: ProductNames = {}
        for profile in profiles:
            for item in profile.items:
                if not item.concept:
                    continue
                for provider, name, _ in await self.queries.concept_product_names(
                    item.concept, [provider.value for provider in providers]
                ):
                    if provider in CloudProvider:
                        names.setdefault((CloudProvider(provider), item.label), []).append(name)
        return names

    async def _launches(
        self, profile: UsageProfile, providers: Sequence[CloudProvider]
    ) -> Dict[CloudProvider, Dict[str, date]]:
        """Read when the services of each item of a profile launched at each provider.

        Args:
            profile (UsageProfile): The profile.
            providers (Sequence[CloudProvider]): The providers.

        Returns:
            Dict[CloudProvider, Dict[str, date]]: The first launch of a product of each item's concept, by provider
                then item label (an item without concept or launch left out, and an item with fallbacks or optional:
                before its service launched, its fallbacks run, or it is left out).

        Raises:
            StorageReadError: If they cannot be read.
        """
        launches: Dict[CloudProvider, Dict[str, date]] = {}
        for item in profile.items:
            if not item.concept or item.fallbacks or item.optional:
                continue
            rows = await self.queries.concept_product_names(item.concept, [provider.value for provider in providers])
            for provider, _, launched in rows:
                if launched is None or provider not in CloudProvider:
                    continue
                known = launches.setdefault(CloudProvider(provider), {})
                known[item.label] = min(known.get(item.label, launched), launched)
        return launches

    async def _offers(
        self, profiles: Sequence[UsageProfile], providers: Sequence[CloudProvider]
    ) -> Dict[str, List[FreeOffer]]:
        """Find the free offers applying to each profile.

        Args:
            profiles (Sequence[UsageProfile]): The profiles.
            providers (Sequence[CloudProvider]): The providers.

        Returns:
            Dict[str, List[FreeOffer]]: The free offers of each profile, by profile name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        tiers: List[FreeTier] = [
            tier for tier in await self.storage.free_tiers.list(limit=None) if tier.provider in providers
        ]
        names = await self._names(profiles, providers)
        return {profile.name: self.matcher.match(profile, tiers, names) for profile in profiles}

    def _choices(self, query: CompareQuery, stored: StoredRegions, year: Optional[int] = None) -> List[RegionChoice]:
        """Pick the regions of each provider compared, from the company's location (or the regions picked).

        Args:
            query (CompareQuery): The comparison (location, residency rule, redundancy, regions picked).
            stored (StoredRegions): The stored regions of each provider.
            year (Optional[int]): The year of the prices (the regions opened later left out), `None` for today.

        Returns:
            List[RegionChoice]: The choice of each provider, in the order of the providers.
        """
        company = self.catalog.country(query.country) if query.country else None
        if query.country and company is None:
            self.logger.warning("The country %s is not in the region catalogue: every region is kept.", query.country)
        return [
            self.locator.choose(
                provider,
                stored.get(provider, []),
                company,
                query.residency,
                query.redundancy,
                query.overrides.get(provider, []),
                year,
            )
            for provider in self._providers(query, stored)
        ]

    async def _profile(self, query: CompareQuery, profile: UsageProfile, stored: StoredRegions) -> CompareResult:
        """Compare the cost of a use-case profile.

        Args:
            query (CompareQuery): The comparison.
            profile (UsageProfile): The profile.
            stored (StoredRegions): The stored regions of each provider.

        Returns:
            CompareResult: A line per provider (or region).

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        choices = self._choices(query, stored)
        eligible = [choice for choice in choices if choice.eligible()]
        notes = [f"{choice.provider.value}: {choice.reason}" for choice in choices if not choice.eligible()]
        self.logger.info(
            "Use case %r: %d of %d providers have a region allowed.", profile.name, len(eligible), len(choices)
        )
        providers = [choice.provider for choice in eligible]
        series = self._kept(
            await self.history.item_prices(profile, providers, self._union(eligible), self.config.since, True), eligible
        )
        offers = (await self._offers([profile], providers))[profile.name]
        factor = self.growth.factor(query.redundancy)
        lines: List[CompareLine] = []
        costs = self.calculator.costs(profile, series, query.period, None, offers, factor, query.partial)
        priced = {cost.provider for cost in costs if cost.points}
        for cost in costs:
            note = f"{cost.provider.value}: no price for {', '.join(cost.missing)} in any region chosen."
            if query.partial and cost.missing and cost.points:
                note = f"{cost.provider.value}: partial cost, without {', '.join(cost.missing)} (no price)."
            if (query.partial or cost.provider not in priced) and cost.missing and note not in notes:
                notes.append(note)
            for change in cost.substitutions:
                if f"{cost.provider.value}: {change}" not in notes:
                    notes.append(f"{cost.provider.value}: {change}")
            if not cost.points:
                continue
            saved = f"free tiers saved {cost.free_saved:,.2f} USD" if cost.free_saved else ""
            lines.append(
                CompareLine(
                    key=f"{cost.provider.value}|{cost.region or ''}",
                    label=cost.provider.value,
                    provider=cost.provider,
                    region=cost.region,
                    points=cost.points,
                    note=saved,
                    breakdown=cost.breakdown,
                )
            )
        return self._finish(query, lines, choices, self._unit(query.period), notes)

    async def _services(self, query: CompareQuery, stored: StoredRegions) -> CompareResult:
        """Compare the median prices of a category, or of services and their equivalents.

        Args:
            query (CompareQuery): The comparison.
            stored (StoredRegions): The stored regions of each provider.

        Returns:
            CompareResult: A line per provider or service.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        choices = self._choices(query, stored)
        eligible = [choice for choice in choices if choice.eligible()]
        evolution = PriceEvolution(self.storage, self.config, logger=self.logger)
        result = await evolution.run(
            PriceEvolutionQuery(
                providers=[choice.provider for choice in eligible],
                product_ids=list(query.product_ids) if query.mode == CompareMode.EQUIVALENTS else [],
                category=query.category if query.mode == CompareMode.CATEGORY else None,
                regions=self._union(eligible) if query.country else [],
                mode=PriceLineMode.MEDIAN,
                equivalents=query.mode == CompareMode.EQUIVALENTS,
            )
        )
        lines = [
            CompareLine(
                key=line.key,
                label=line.label,
                provider=line.provider,
                points=line.points,
                note=line.note,
                dashed=line.equivalent,
            )
            for line in result.lines
            if line.points
        ]
        notes = [f"{left.provider.value} {left.name}: {left.reason.value}" for left in result.left_out]
        notes += [f"{choice.provider.value}: {choice.reason}" for choice in choices if not choice.eligible()]
        if result.message:
            notes.append(result.message)
        return self._finish(query, lines, choices, result.unit, notes)

    async def _commitment_terms(
        self, query: CompareQuery, last: UsageProfile, choices: Sequence[RegionChoice]
    ) -> Dict[CloudProvider, Terms]:
        """Read each provider's commitment terms for a growth scenario: its last stage optimised with commitments only.

        Args:
            query (CompareQuery): The comparison (its levers).
            last (UsageProfile): The profile of the scenario's last stage.
            choices (Sequence[RegionChoice]): The regions chosen at each provider.

        Returns:
            Dict[CloudProvider, Terms]: The committable share, the committed ratio and the term of each provider with
                a commitment worth it, none when the lever is not asked.

        Raises:
            StorageReadError: If the offers cannot be read.
        """
        if not query.pulls(FinOpsLever.COMMITMENTS):
            return {}
        probe = query.model_copy(
            update={"method": OptimisationMethod.MILP, "alternatives": 0, "levers": [FinOpsLever.COMMITMENTS]}
        )
        configurations, _, _ = await self.optimiser.run(probe, last, choices)
        terms: Dict[CloudProvider, Terms] = {}
        for configuration in configurations:
            found = self.ladder.terms(configuration) if configuration.kind == ConfigurationKind.BEST else None
            if found is not None:
                terms[configuration.provider] = found
        self.logger.info("Commitment terms of the growth scenario read at %d providers.", len(terms))
        return terms

    def _committed(self, line: GrowthLine, terms: Optional[Terms]) -> Tuple[GrowthLine, Optional[str]]:
        """Lay the commitments of a provider's growth line on its steady baseline.

        Args:
            line (GrowthLine): The growth line, on demand.
            terms (Optional[Terms]): The provider's commitment terms, `None` without.

        Returns:
            Tuple[GrowthLine, Optional[str]]: The line with its commitments, and a note of what they saved.
        """
        if terms is None or not line.monthly:
            return line, None
        share, ratio, term = terms
        monthly, saved = self.ladder.ladder(line.monthly, share, ratio, term)
        cumulative: List[Tuple[date, float]] = []
        spent = 0.0
        for end, cost in monthly:
            spent += cost
            cumulative.append((end, spent))
        note = (
            f"{line.provider.value}: commitments on the steady baseline ({term}-month term, {share:.0%} of the cost "
            f"committable at {1 - ratio:.0%} off) save {saved:,.0f} USD over the scenario."
        )
        return line.model_copy(update={"monthly": monthly, "cumulative": cumulative}), note

    async def _grow(
        self, query: CompareQuery, scenario: GrowthScenario, profiles: Dict[str, UsageProfile], stored: StoredRegions
    ) -> CompareResult:
        """Compare the cost of a company's growth.

        Args:
            query (CompareQuery): The comparison.
            scenario (GrowthScenario): The scenario.
            profiles (Dict[str, UsageProfile]): The usage profiles, by name.
            stored (StoredRegions): The stored regions of each provider.

        Returns:
            CompareResult: A line per provider (its projection dashed), and the growth of each provider.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        today = date.today()
        founded = (query.founded or today).replace(day=1)
        missing = [stage.profile for stage in scenario.stages if stage.profile not in profiles]
        notes = [f"The profile {name!r} of the scenario is not stored." for name in missing]
        used = [profiles[stage.profile] for stage in scenario.stages if stage.profile in profiles]
        years = range(founded.year, max(founded.year, today.year) + 1)
        by_year: Dict[int, List[RegionChoice]] = {year: self._choices(query, stored, year) for year in years}
        every = [choice for choices in by_year.values() for choice in choices if choice.eligible()]
        providers = sorted({choice.provider for choice in every}, key=lambda provider: provider.value)
        union = self._union(every)
        offers = await self._offers(used, providers)
        series: Dict[str, List[ItemPriceSeries]] = {}
        launches: Dict[str, Dict[CloudProvider, Dict[str, date]]] = {}
        for profile in used:
            series[profile.name] = self._kept(
                await self.history.item_prices(profile, providers, union, founded, True), every
            )
            launches[profile.name] = await self._launches(profile, providers)
        latest = max((month for lines in series.values() for line in lines for month, _ in line.points), default=today)
        factor = self.growth.factor(query.redundancy)
        terms = await self._commitment_terms(query, used[-1], by_year[max(years)]) if used else {}
        growth: List[GrowthLine] = []
        lines: List[CompareLine] = []
        for provider in providers:
            stages = {
                profile.name: StagePrices(
                    profile=profile,
                    tables={
                        region or WorkloadCalculator.GLOBAL: table
                        for (owner, region), table in self.calculator.tables(series[profile.name]).items()
                        if owner == provider
                    },
                    offers=[offer for offer in offers[profile.name] if offer.provider == provider],
                    launches=launches[profile.name].get(provider, {}),
                )
                for profile in used
            }
            choices = {year: next(c for c in found if c.provider == provider) for year, found in by_year.items()}
            line = self.coster.cost(
                scenario, founded, provider, stages, choices, latest, query.aggregate, factor, query.partial
            )
            line, committed = self._committed(line, terms.get(provider))
            if committed is not None:
                notes.append(committed)
            growth.append(line)
            lines.extend(self._growth_lines(line, query.period, founded))
            if line.gaps and not line.monthly:
                notes.append(
                    f"{provider.value}: no month costed ({', '.join(sorted({gap.value for _, gap in line.gaps}))})."
                )
        result = self._finish(query, lines, by_year[max(years)], self._unit(query.period), notes)
        return result.model_copy(update={"growth": growth})

    async def _optimise(self, query: CompareQuery, profile: UsageProfile, stored: StoredRegions) -> CompareResult:
        """Find the best set of services of a use case at each provider.

        Args:
            query (CompareQuery): The comparison (the method, the alternatives, the commitments, the co-location).
            profile (UsageProfile): The use case.
            stored (StoredRegions): The stored regions of each provider.

        Returns:
            CompareResult: The configurations of each provider, and what was left out.

        Raises:
            StorageReadError: If the offers cannot be read.
        """
        choices = self._choices(query, stored)
        configurations, notes, coverage = await self.optimiser.run(query, profile, choices)
        if not configurations:
            self.logger.warning("The use case %r has no configuration at any provider.", profile.name)
        return CompareResult(
            configurations=configurations, choices=choices, unit="$/month", notes=notes, coverage=coverage
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def choices(self, query: CompareQuery, stored: StoredRegions, year: Optional[int] = None) -> List[RegionChoice]:
        """Pick the regions of each provider compared, from the company's location (or the regions picked).

        Args:
            query (CompareQuery): The comparison (location, residency rule, redundancy, regions picked).
            stored (StoredRegions): The stored regions of each provider.
            year (Optional[int]): The year of the prices (the regions opened later left out), `None` for today.

        Returns:
            List[RegionChoice]: The choice of each provider, in the order of the providers.
        """
        return self._choices(query, stored, year)

    async def stored_regions(self, providers: Sequence[CloudProvider] = ()) -> StoredRegions:
        """Read the regions of the current prices of the providers.

        Args:
            providers (Sequence[CloudProvider]): The providers, every provider when empty.

        Returns:
            StoredRegions: The regions of each provider with prices, the most priced first.

        Raises:
            StorageReadError: If they cannot be read.
        """
        names = [provider.value for provider in providers] or [provider.value for provider in CloudProvider]
        regions: StoredRegions = {}
        for provider, region, _ in await self.queries.stored_regions(names):
            if provider in CloudProvider:
                regions.setdefault(CloudProvider(provider), []).append(region)
        return regions

    async def run(self, query: CompareQuery, profiles: Dict[str, UsageProfile], stored: StoredRegions) -> CompareResult:
        """Compare the providers.

        Args:
            query (CompareQuery): What to compare, where the company is, and how to draw it.
            profiles (Dict[str, UsageProfile]): The usage profiles, by name.
            stored (StoredRegions): The stored regions of each provider (`stored_regions`).

        Returns:
            CompareResult: The lines, the regions chosen at each provider, and what was left out.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        self.logger.info("Comparing the providers: %s, %s.", query.mode.value, query.value_mode.value)
        match query.mode:
            case CompareMode.PROFILE:
                profile = profiles.get(query.profile or "")
                if profile is None:
                    return CompareResult(notes=["Pick a usage profile (the use case) to compare."])
                return await self._profile(query, profile, stored)
            case CompareMode.OPTIMISE:
                profile = profiles.get(query.profile or "")
                if profile is None:
                    return CompareResult(notes=["Pick a usage profile (the use case) to optimise."])
                return await self._optimise(query, profile, stored)
            case CompareMode.GROWTH:
                scenario = self.growth.scenario(query.scenario or "")
                if scenario is None:
                    return CompareResult(notes=["Pick a growth scenario to compare."])
                return await self._grow(query, scenario, profiles, stored)
            case _:
                if query.mode == CompareMode.CATEGORY and not query.category:
                    return CompareResult(notes=["Pick a category (the use case) to compare."])
                if query.mode == CompareMode.EQUIVALENTS and not query.product_ids:
                    return CompareResult(notes=["Pick the services whose equivalents are compared."])
                return await self._services(query, stored)
