from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.evolution.unit_converter import UnitConverter
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.profiles.profile_cost import ProfileCost
from storage.repositories.pricing.internals.profiles.item_cost_parameters import ItemCostParameters
from storage.repositories.pricing.profile_cost_queries import ProfileCostQueries
from storage.storage import Storage


class ProfileCostHistory:
    """Price a usage profile at each provider month by month, over the stored history.

    Attributes:
        CHEAPEST (ClassVar[int]): The cheapest current candidates of an item followed per provider.
        MINIMUMS (ClassVar[Tuple[str, ...]]): The typed attributes an item may set a minimum to.
        config (EvolutionConfig): The scope of the chart (its first month, its units).
        queries (ProfileCostQueries): The monthly cheapest price of an item.
        units (UnitConverter): Converts the prices into the unit of an item.
        logger (Logger): The analysis logger.

    Notes:
        - The cost of a month is the sum over the items of their quantity times the cheapest price of the item at
          the provider at that month end (the first tier, the free tiers not applied), in US dollars.
        - A month in which an item has no price at the provider has no cost: a line starts when every item is
          priced. An item never priced is named in `missing`.
        - The candidates are those of the workload costing (`WorkloadCoster`): the prices of the item's concept
          (Correspondences tab), else of its family, its minimums met and its operating system contained.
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
        self, item: UsageItem, providers: List[str], regions: Sequence[str], since: date
    ) -> Dict[str, Dict[date, Decimal]]:
        """Read the monthly cheapest price of an item at each provider.

        Args:
            item (UsageItem): The item.
            providers (List[str]): The providers.
            regions (Sequence[str]): The only regions read, every region when empty.
            since (date): The first month end read.

        Returns:
            Dict[str, Dict[date, Decimal]]: The price per unit of the item of each provider and month end.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        products: List[int] = []
        if item.concept:
            products = await self.queries.concept_products(item.concept, providers)
            if not products:
                self.logger.warning("The item %r has no product of the concept %r.", item.label, item.concept)
                return {}
        conversions = self.units.conversions(item.unit.value)
        rows = await self.queries.item_costs(
            ItemCostParameters(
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
            ),
            scanned=not products or any(name in item.minimums for name in self.MINIMUMS),
        )
        prices: Dict[str, Dict[date, Decimal]] = {}
        for provider, month, price in rows:
            prices.setdefault(provider, {})[month] = price
        self.logger.debug("Item %r priced at %d providers.", item.label, len(prices))
        return prices

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(
        self,
        profile: UsageProfile,
        providers: Sequence[CloudProvider],
        regions: Sequence[str] = (),
        since: Optional[date] = None,
    ) -> List[ProfileCost]:
        """Price a profile at some providers month by month.

        Args:
            profile (UsageProfile): The profile.
            providers (Sequence[CloudProvider]): The providers, every provider when empty.
            regions (Sequence[str]): The only regions read, every region when empty.
            since (Optional[date]): The first month, the configured one by default.

        Returns:
            List[ProfileCost]: The monthly cost of each provider pricing at least one item, by provider.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        names = [provider.value for provider in providers] or [provider.value for provider in CloudProvider]
        first = since or self.config.since
        self.logger.info("Pricing the profile %r at %d providers since %s.", profile.name, len(names), first)
        if not profile.items:
            self.logger.warning("The profile %r has no item: nothing to price.", profile.name)
            return []
        priced = [(item, await self._item(item, names, regions, first)) for item in profile.items]
        costs: List[ProfileCost] = []
        for name in names:
            per_item = [(item, prices.get(name, {})) for item, prices in priced]
            if not any(months for _, months in per_item):
                continue
            missing = [item.label for item, months in per_item if not months]
            shared = set.intersection(*(set(months) for _, months in per_item)) if not missing else set()
            points = [
                (month, float(sum(item.quantity * months[month] for item, months in per_item)))
                for month in sorted(shared)
            ]
            last = max(shared) if shared else None
            breakdown = [(item.label, float(item.quantity * months[last])) for item, months in per_item] if last else []
            costs.append(ProfileCost(provider=CloudProvider(name), points=points, missing=missing, breakdown=breakdown))
        if not costs:
            self.logger.error("The profile %r is priced at none of the %d providers.", profile.name, len(names))
        self.logger.info("Profile %r priced at %d providers.", profile.name, len(costs))
        return costs
