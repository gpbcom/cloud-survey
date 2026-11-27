from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.profiles.profile_cost_history import ProfileCostHistory
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.data.change_month import ChangeMonth
from models.pricing.data.coverage_count import CoverageCount
from models.pricing.data.monthly_value import MonthlyValue
from models.pricing.data.pricing_data import PricingData
from storage.repositories.pricing.price_series_queries import PriceSeriesQueries
from storage.storage import Storage


class PricingLoader:
    """Read from the database what the price-history analysis measures.

    Attributes:
        config (PricingConfig): The scope of the analysis.
        logger (Logger): The loader logger.

    Notes:
        - The coverage of the catalogues and the free tiers are today's. The compute and egress prices and the
          changes are monthly series over the whole stored history, the backfilled past included.
        - It is the only class of the analysis opening the database: the computation never does.
    """

    def __init__(self, config: PricingConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            config (PricingConfig): The scope of the analysis.
            logger (Optional[Logger]): The loader logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _regions(self) -> List[str]:
        """Get the regions the configuration keeps, as `provider|region` pairs.

        Returns:
            List[str]: The pairs, empty for every region of every provider.
        """
        return [
            f"{provider.value}|{region}" for provider, kept in self.config.compute.regions.items() for region in kept
        ]

    async def _coverage(self, storage: Storage) -> List[CoverageCount]:
        """Count how each provider's live catalogue products are priced.

        Args:
            storage (Storage): The open storage.

        Returns:
            List[CoverageCount]: One count per provider with live products.
        """
        counts: List[CoverageCount] = []
        for provider in CloudProvider:
            rows = await storage.prices.coverage(provider.value)
            if not rows:
                continue
            priced = sum(1 for _, has_price, _ in rows if has_price)
            stated = sum(1 for _, has_price, unpriced in rows if unpriced and not has_price)
            counts.append(CoverageCount(provider=provider, products=len(rows), priced=priced, stated=stated))
        self.logger.debug("Price coverage of %d catalogues read.", len(counts))
        return counts

    async def _free_tiers(self, storage: Storage) -> Dict[CloudProvider, int]:
        """Count the live free tiers and trials of each provider.

        Args:
            storage (Storage): The open storage.

        Returns:
            Dict[CloudProvider, int]: The count of each provider with at least one.
        """
        counts: Dict[CloudProvider, int] = {}
        for tier in await storage.free_tiers.list(limit=None):
            provider = CloudProvider(tier.provider)
            counts[provider] = counts.get(provider, 0) + 1
        self.logger.debug("Free tiers of %d providers read.", len(counts))
        return counts

    async def _egress(self, queries: PriceSeriesQueries) -> List[MonthlyValue]:
        """Read the monthly egress prices of every provider with a rule, by region.

        Args:
            queries (PriceSeriesQueries): The series queries.

        Returns:
            List[MonthlyValue]: One value per provider, region and month end.
        """
        values: List[MonthlyValue] = []
        for rule in self.config.egress:
            rows = await queries.egress(rule.provider.value, rule.services, rule.attributes, self.config.first_month)
            if not rows:
                self.logger.warning("No egress price of %s matches its rule.", rule.provider.value)
            values.extend(
                MonthlyValue(provider=rule.provider, month=month, value=float(price), region=region)
                for region, month, price in rows
            )
        return values

    ############################
    # Publicly Exposed Methods #
    ############################

    async def compute_regions(self, storage: Storage) -> List[Tuple[CloudProvider, str, int]]:
        """List the regions of the current compute prices, those the compute index can keep.

        Args:
            storage (Storage): The open storage.

        Returns:
            List[Tuple[CloudProvider, str, int]]: The provider, the region and its machines priced, by provider, the
                most priced region first (the providers left out of `CloudProvider` are skipped).

        Raises:
            StorageReadError: If the database cannot be read.
        """
        known = {provider.value: provider for provider in CloudProvider}
        rows = await PriceSeriesQueries(storage.database, self.logger).compute_regions(
            self.config.compute.systems, self.config.compute.excluded
        )
        regions = [(known[provider], region, count) for provider, region, count in rows if provider in known]
        self.logger.debug("%d compute regions of %d providers.", len(regions), len({row[0] for row in regions}))
        return regions

    async def load(
        self, storage: Storage, profile: Optional[UsageProfile] = None, regions: Optional[Sequence[str]] = None
    ) -> PricingData:
        """Read the coverage, the monthly compute and egress prices, the changes and the free tiers.

        Args:
            storage (Storage): The open storage.
            profile (Optional[UsageProfile]): A usage profile whose monthly cost at each provider replaces the compute
                prices (the index, blocs, reactions and backtest follow it), `None` for the compute prices.
            regions (Optional[Sequence[str]]): The only regions of the compute prices, as `provider|region` pairs (a
                provider named keeps only its named regions, the others every region), `None` for those of the
                configuration (`compute.regions`), empty for every region.

        Returns:
            PricingData: What the analysis measures.

        Raises:
            StorageReadError: If the database cannot be read.
        """
        queries = PriceSeriesQueries(storage.database, self.logger)
        if profile is not None:
            costs = await ProfileCostHistory(storage, self.config.evolution, self.logger).run(
                profile, [], (), self.config.first_month
            )
            compute = [
                MonthlyValue(provider=cost.provider, month=month, value=value, count=len(profile.items))
                for cost in costs
                for month, value in cost.points
            ]
            self.logger.info("The compute prices follow the usage profile %r.", profile.name)
        else:
            compute = [
                MonthlyValue(provider=CloudProvider(provider), month=month, value=float(price), count=machines)
                for provider, month, _, price, machines in await queries.compute(
                    self.config.compute.systems,
                    self.config.compute.excluded,
                    list(regions) if regions is not None else self._regions(),
                    self.config.first_month,
                )
            ]
        changes = [
            ChangeMonth(provider=CloudProvider(provider), month=month, increases=up, decreases=down, median=median)
            for provider, month, up, down, median in await queries.changes(self.config.first_month)
        ]
        data = PricingData(
            coverage=await self._coverage(storage),
            compute=compute,
            egress=await self._egress(queries),
            changes=changes,
            free_tiers=await self._free_tiers(storage),
            profile=profile.name if profile is not None else None,
        )
        if not data.compute:
            self.logger.warning("No compute price stored: crawl the prices first.")
        self.logger.info(
            "Price history read: %d compute months, %d egress region months, %d change months.",
            len(data.compute),
            len(data.egress),
            len(data.changes),
        )
        return data
