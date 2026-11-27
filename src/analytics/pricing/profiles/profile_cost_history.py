from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.costing.item_resolver import ItemResolver
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.evolution.unit_converter import UnitConverter
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.enums import CostPeriod
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.profiles.item_price_series import ItemPriceSeries
from models.pricing.profiles.profile_cost import ProfileCost
from storage.repositories.pricing.internals.profiles.item_cost_parameters import ItemCostParameters
from storage.repositories.pricing.profile_cost_queries import ProfileCostQueries
from storage.storage import Storage


class ProfileCostHistory:
    """Price a usage profile at each provider month by month, over the stored history.

    Attributes:
        CHEAPEST (ClassVar[int]): The cheapest current candidates of an item followed per provider (and region).
        MINIMUMS (ClassVar[Tuple[str, ...]]): The typed attributes an item may set a minimum to.
        config (EvolutionConfig): The scope of the chart (its first month, its units).
        queries (ProfileCostQueries): The monthly cheapest price of an item.
        units (UnitConverter): Converts the prices into the unit of an item.
        logger (Logger): The analysis logger.

    Notes:
        - `item_prices` reads the monthly cheapest price of each item at each provider (and region), in US dollars per
          unit of the item: the first tier, among the candidates of the workload costing (`WorkloadCoster`), the
          prices of the item's concept (Correspondences tab), else of its family, its minimums met and its operating
          system contained.
        - `run` costs the profile from them (`WorkloadCalculator`): the quantity billed of each item under the usage
          assumptions times its price, a month in which an item has no price having no cost (a line starts when
          every item is priced). An item never priced is named in `missing`.
    """

    CHEAPEST: ClassVar[int] = 40
    MINIMUMS: ClassVar[Tuple[str, ...]] = ("vcpu", "memory_gib", "storage_gib")

    def __init__(self, storage: Storage, config: EvolutionConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the analysis.

        Args:
            storage (Storage): The open storage.
            config (EvolutionConfig): The scope of the chart.
            logger (Optional[Logger]): The analysis logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config = config
        self.queries = ProfileCostQueries(storage.database, config.timeout_s)
        self.units = UnitConverter(config.durations)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _item(
        self, item: UsageItem, providers: List[str], regions: Sequence[str], since: date, by_region: bool
    ) -> List[ItemPriceSeries]:
        """Read the monthly cheapest price of an item at each provider (and region).

        Args:
            item (UsageItem): The item.
            providers (List[str]): The providers.
            regions (Sequence[str]): The only regions read, every region when empty.
            since (date): The first month end read.
            by_region (bool): Whether the prices are read region by region (else the cheapest of the regions).

        Returns:
            List[ItemPriceSeries]: The prices of the item at each provider (and region).

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        products: List[int] = []
        if item.concept:
            products = await self.queries.concept_products(item.concept, providers)
            if not products:
                self.logger.warning("The item %r has no product of the concept %r.", item.label, item.concept)
                return []
        conversions = self.units.conversions(item.unit.value)
        parameters = ItemCostParameters(
            providers=providers,
            products=products,
            family=item.family if not item.concept else None,
            units=[unit for unit, _ in conversions],
            factors=[factor for _, factor in conversions],
            models=[item.model.value],
            term=item.term.value,
            vcpu=item.minimums.get(self.MINIMUMS[0]),
            memory_gib=item.minimums.get(self.MINIMUMS[1]),
            storage_gib=item.minimums.get(self.MINIMUMS[2]),
            os=f"%{item.os}%" if item.os else None,
            regions=list(regions),
            cheapest=self.CHEAPEST,
            since=since,
        )
        scanned = not products or any(name in item.minimums for name in self.MINIMUMS)
        rows: List[Tuple[str, str, date, Decimal]] = (
            await self.queries.item_region_costs(parameters, scanned)
            if by_region
            else [
                (provider, "", month, price)
                for provider, month, price in await self.queries.item_costs(parameters, scanned)
            ]
        )
        points: Dict[Tuple[str, str], List[Tuple[date, float]]] = {}
        for provider, region, month, price in rows:
            points.setdefault((provider, region), []).append((month, float(price)))
        self.logger.debug("Item %r priced at %d provider regions.", item.label, len(points))
        return [
            ItemPriceSeries(label=item.label, provider=CloudProvider(provider), region=region, points=values)
            for (provider, region), values in points.items()
            if provider in CloudProvider
        ]

    ############################
    # Publicly Exposed Methods #
    ############################

    async def item_prices(
        self,
        profile: UsageProfile,
        providers: Sequence[CloudProvider],
        regions: Sequence[str] = (),
        since: Optional[date] = None,
        by_region: bool = False,
    ) -> List[ItemPriceSeries]:
        """Read the monthly cheapest price of each item of a profile, and of its fallbacks, at some providers.

        Args:
            profile (UsageProfile): The profile.
            providers (Sequence[CloudProvider]): The providers, every provider when empty.
            regions (Sequence[str]): The only regions read, every region when empty.
            since (Optional[date]): The first month, the configured one by default.
            by_region (bool): Whether the prices are read region by region (else the cheapest of the regions).

        Returns:
            List[ItemPriceSeries]: The prices of each item at each provider (and region).

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        names = [provider.value for provider in providers] or [provider.value for provider in CloudProvider]
        first = since or self.config.since
        self.logger.info("Reading the item prices of %r at %d providers since %s.", profile.name, len(names), first)
        series: List[ItemPriceSeries] = []
        for item in ItemResolver(self.logger).priced_items(profile):
            series.extend(await self._item(item, names, regions, first, by_region))
        return series

    async def run(
        self,
        profile: UsageProfile,
        providers: Sequence[CloudProvider],
        regions: Sequence[str] = (),
        since: Optional[date] = None,
        assumptions: Optional[AssumptionSet] = None,
        period: CostPeriod = CostPeriod.MONTH,
    ) -> List[ProfileCost]:
        """Price a profile at some providers month by month.

        Args:
            profile (UsageProfile): The profile.
            providers (Sequence[CloudProvider]): The providers, every provider when empty.
            regions (Sequence[str]): The only regions read, every region when empty.
            since (Optional[date]): The first month, the configured one by default.
            assumptions (Optional[AssumptionSet]): The usage assumptions, their defaults (every item billed as
                written) when `None`.
            period (CostPeriod): The period of a cost.

        Returns:
            List[ProfileCost]: The monthly cost of each provider pricing at least one item, in the order of the
                providers asked.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        if not profile.items:
            self.logger.warning("The profile %r has no item: nothing to price.", profile.name)
            return []
        series = await self.item_prices(profile, providers, regions, since)
        calculator = WorkloadCalculator(
            assumptions or AssumptionSet(), UsageQuantifier(self.config.durations, self.logger), self.logger
        )
        costs = calculator.costs(profile, series, period)
        order = [provider.value for provider in providers] or [provider.value for provider in CloudProvider]
        costs.sort(key=lambda cost: order.index(cost.provider.value) if cost.provider.value in order else len(order))
        if not costs:
            self.logger.error("The profile %r is priced at none of the providers.", profile.name)
        self.logger.info("Profile %r priced at %d providers.", profile.name, len(costs))
        return costs
