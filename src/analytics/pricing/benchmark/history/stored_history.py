from __future__ import annotations

# Standard Library Imports.
from datetime import date, datetime
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.benchmark.stored_prices import StoredPrices
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from storage.repositories.pricing.internals.benchmark.instance_history_parameters import InstanceHistoryParameters
from storage.repositories.pricing.price_benchmark_queries import InstanceSpan, PriceBenchmarkQueries


class StoredHistory:
    """The stored on-demand instance prices of some regions over time, as the official histories are compared.

    Attributes:
        HUNDRED (ClassVar[Decimal]): Percent.
        queries (PriceBenchmarkQueries): Reads the stored prices.
        config (BenchmarkConfig): Which stored prices are each provider's instance prices, and the tolerances.
        naming (StoredPrices): Names the items as the comparison does, and tells the prices left out by label.
        spans (Dict[CloudProvider, List[InstanceSpan]]): Each provider's prices with their validity, oldest first.
        rates (Dict[str, Decimal]): The latest US dollars per unit of each currency.
        logger (Logger): The history logger.

    Notes:
        - `at` rebuilds the stored prices valid on a day, as `StoredPrices` holds the current ones, so the same
          matcher compares an official price list of that day.
        - `dates` finds when the stored history starts to hold a price: the start of the last run of rows of the
          same key priced within the same tolerance.
    """

    HUNDRED: ClassVar[Decimal] = Decimal(100)

    def __init__(
        self, queries: PriceBenchmarkQueries, config: BenchmarkConfig, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the history.

        Args:
            queries (PriceBenchmarkQueries): Reads the stored prices.
            config (BenchmarkConfig): Which stored prices are each provider's instance prices.
            logger (Optional[Logger]): The history logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.queries = queries
        self.config = config
        self.naming = StoredPrices(queries, config)
        self.spans: Dict[CloudProvider, List[InstanceSpan]] = {}
        self.rates: Dict[str, Decimal] = {}
        self.logger.debug("Stored price history ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _close(self, price: Decimal, reference: Decimal) -> bool:
        """Tell whether two prices are the same within the same tolerance.

        Args:
            price (Decimal): A stored price.
            reference (Decimal): The official price.

        Returns:
            bool: Whether they differ by at most `same_pct` percent of the official one.
        """
        return abs(price - reference) / reference * self.HUNDRED <= self.config.same_pct

    def _run_start(self, spans: List[InstanceSpan], price: Decimal) -> Optional[datetime]:
        """Find the start of the last run of a key's rows at a price.

        Args:
            spans (List[InstanceSpan]): The rows of one key, oldest first.
            price (Decimal): The official price.

        Returns:
            Optional[datetime]: When the last run of rows at that price starts, `None` when no row has it.
        """
        start: Optional[datetime] = None
        last: Optional[datetime] = None
        for span in spans:
            if self._close(span[2], price):
                start = start or span[7]
                last = start
            else:
                start = None
        return start or last

    ############################
    # Publicly Exposed Methods #
    ############################

    async def load(self, provider: CloudProvider, regions: Sequence[str], items: Sequence[str] = ()) -> int:
        """Read a provider's stored prices of some regions over time.

        Args:
            provider (CloudProvider): The provider.
            regions (Sequence[str]): The regions.
            items (Sequence[str]): The stored instance types, every one when empty.

        Returns:
            int: The rows read and kept (those left out by their label dropped).

        Raises:
            StorageError: If they cannot be read.
        """
        parameters = self.naming.parameters(provider)
        spans = await self.queries.instance_history(
            InstanceHistoryParameters(**parameters, regions=list(regions), items=list(items))
        )
        kept = [span for span in spans if not self.naming.excluded_label(provider, span[6])]
        if len(kept) < len(spans):
            self.logger.info("%d %s rows over time left out by their label.", len(spans) - len(kept), provider.value)
        self.spans[provider] = kept
        if not self.rates:
            self.rates = await self.queries.fx()
        if kept:
            self.logger.info(
                "Stored %s history read: %d rows from %s to now, %d regions.",
                provider.value,
                len(kept),
                kept[0][7].date(),
                len(regions),
            )
        else:
            self.logger.warning("No stored %s history in %s.", provider.value, ", ".join(regions))
        return len(kept)

    def at(self, provider: CloudProvider, day: datetime) -> StoredPrices:
        """Rebuild the stored prices valid on a day.

        Args:
            provider (CloudProvider): The provider (read first with `load`).
            day (datetime): The day.

        Returns:
            StoredPrices: The prices valid then, for the matcher.
        """
        prices = StoredPrices(self.queries, self.config)
        prices.rates = self.rates
        rows = [
            span[:7] for span in self.spans.get(provider, []) if span[7] <= day and (span[8] is None or span[8] > day)
        ]
        prices.fill(provider, rows)
        if not rows:
            self.logger.warning("No stored %s price was valid on %s.", provider.value, day.date())
        self.logger.debug("%d stored %s prices valid on %s.", len(rows), provider.value, day.date())
        return prices

    def dates(
        self, provider: CloudProvider, item: str, region: str, price: Decimal
    ) -> Tuple[Optional[date], Optional[date]]:
        """Find when the stored history holds an official price of an item, and when it starts pricing the item.

        Args:
            provider (CloudProvider): The provider (read first with `load`).
            item (str): The item, as the source names it.
            region (str): The region.
            price (Decimal): The official price.

        Returns:
            Tuple[Optional[date], Optional[date]]: The start of the stored history's last run at that price (the
                earliest among the keys of the item), and the first day it prices the item at all.
        """
        key = self.naming.key(item)
        by_key: Dict[str, List[InstanceSpan]] = {}
        for span in self.spans.get(provider, []):
            if span[1] == region and self.naming.key(span[0]) == key:
                by_key.setdefault(span[4], []).append(span)
        if not by_key:
            self.logger.debug("No stored %s history of %s in %s.", provider.value, item, region)
            return None, None
        first = min(spans[0][7] for spans in by_key.values()).date()
        starts = [start for spans in by_key.values() if (start := self._run_start(spans, price)) is not None]
        since = min(starts).date() if starts else None
        self.logger.debug(
            "%s in %s: %d stored keys, priced from %s, at %s from %s.", item, region, len(by_key), first, price, since
        )
        return since, first
