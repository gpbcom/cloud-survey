from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence, Set

# First Party Imports.
from analytics.pricing.comparison.comparison_loader import ComparisonLoader
from analytics.pricing.comparison.price_comparator import PriceComparator
from models.cloud.enums import CloudProvider
from storage.repositories.pricing.price_comparison_queries import PriceComparisonQueries
from storage.storage import Storage


class ComparisonFill:
    """Write the comparison keys of the page prices, so that their history follows their item across sources.

    Attributes:
        BATCH (ClassVar[int]): The prices read and written at once.
        ANALYZE_AFTER (ClassVar[int]): The rows written (keys, and the rows of the backfill before) from which the
            planner statistics of the prices are refreshed.
        comparator (PriceComparator): Reads the priced item of a price.
        queries (PriceComparisonQueries): The page prices without key, and the writing of their keys.
        archived (Set[str]): The providers with archived page prices naming an item, read by `fill`.
        logger (Logger): The fill logger.

    Notes:
        - It runs after every price crawl and archive backfill of a provider, on its new page prices only (the
          partial index `ix_service_prices_uncompared`), and resumes where it stopped.
        - The current API prices of a provider with archived page prices get a key too (except those of
          `unkeyed_apis`), so that the items with an archived history are found when drawn.
        - `reset` erases a provider's keys first, to read them again after a change of
          `conf/prices/comparison.yaml` (`CRAWLER_SOURCE=price-compare-keys`).
        - After a large fill or backfill (`ANALYZE_AFTER`), the statistics are refreshed at once, so the first draws
          of the Prices view do not wait for autovacuum.
    """

    BATCH: ClassVar[int] = 5000
    ANALYZE_AFTER: ClassVar[int] = 10000

    def __init__(
        self, storage: Storage, comparator: Optional[PriceComparator] = None, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the fill.

        Args:
            storage (Storage): The open storage.
            comparator (Optional[PriceComparator]): Reads the priced items, else built from the rules file.
            logger (Optional[Logger]): The fill logger.

        Raises:
            PricingFileError: If the rules file cannot be read.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.comparator = comparator if comparator else PriceComparator(ComparisonLoader(self.logger).load())
        self.queries = PriceComparisonQueries(storage.database, self.logger)
        self.archived: Set[str] = set()
        self.logger.debug("Comparison key fill ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    async def _live(self, provider: CloudProvider) -> int:
        """Write the comparison keys of the current API prices of a provider without one.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            int: The prices whose key is written (an empty one when no item is named).

        Raises:
            StorageError: If they cannot be read or written.
        """
        after = ""
        written = 0
        named = 0
        while batch := await self.queries.live_uncompared(provider.value, after, self.BATCH):
            ids: List[int] = []
            keys: List[str] = []
            for row_id, kind, unit, model, term, instance_type, os, attributes, _ in batch:
                key = self.comparator.key(provider, kind, unit, model, term, instance_type, os, attributes)
                ids.append(row_id)
                keys.append(key or "")
                named += key is not None
            written += await self.queries.write(ids, keys)
            after = batch[-1][8]
        self.logger.info("%d API prices of %s compared, %d of them naming an item.", written, provider.value, named)
        return written

    async def _provider(self, provider: CloudProvider, reset: bool) -> int:
        """Write the comparison keys of the page prices of a provider without one.

        Args:
            provider (CloudProvider): The provider.
            reset (bool): Whether its keys are erased first, to be read again.

        Returns:
            int: The prices whose key is written (an empty one when no item is named).

        Raises:
            StorageError: If they cannot be read or written.
        """
        if reset:
            await self.queries.reset(provider.value)
        after = 0
        written = 0
        named = 0
        while batch := await self.queries.uncompared(provider.value, after, self.BATCH):
            ids: List[int] = []
            keys: List[str] = []
            for row_id, kind, unit, model, term, instance_type, os, attributes in batch:
                key = self.comparator.key(provider, kind, unit, model, term, instance_type, os, attributes)
                ids.append(row_id)
                keys.append(key or "")
                named += key is not None
            written += await self.queries.write(ids, keys)
            after = batch[-1][0]
        if named and provider.value not in self.archived:
            self.archived = set(await self.queries.archived())
        if provider.value in self.archived and provider not in self.comparator.catalog.unkeyed_apis:
            written += await self._live(provider)
        if written and not named:
            self.logger.warning("No item named in the %d page prices of %s.", written, provider.value)
        self.logger.info("%d page prices of %s compared, %d of them naming an item.", written, provider.value, named)
        return written

    ############################
    # Publicly Exposed Methods #
    ############################

    async def fill(
        self, providers: Optional[Sequence[CloudProvider]] = None, reset: bool = False, changed: int = 0
    ) -> int:
        """Write the comparison keys of the page prices without one, then refresh the statistics after many.

        Args:
            providers (Optional[Sequence[CloudProvider]]): The providers, every provider with such prices when `None`.
            reset (bool): Whether their keys are erased first, to be read again with the rules of now.
            changed (int): The price rows written just before (a backfill's ended and inserted rows), counted with
                the keys toward `ANALYZE_AFTER`.

        Returns:
            int: The prices whose key is written.

        Raises:
            StorageError: If they cannot be read, written or their statistics refreshed.
        """
        self.archived = set(await self.queries.archived())
        if providers is None:
            known = {provider.value: provider for provider in CloudProvider}
            stored = sorted({*await self.queries.providers(), *self.archived}) if not reset else list(known)
            unknown = [name for name in stored if name not in known]
            if unknown:
                self.logger.warning("Prices of unknown providers left uncompared: %s.", ", ".join(unknown))
            providers = [known[name] for name in stored if name in known]
        written = 0
        for provider in providers:
            written += await self._provider(provider, reset)
        self.logger.info("%d page prices compared over %d providers.", written, len(providers))
        if written + changed >= self.ANALYZE_AFTER:
            self.logger.info(
                "%d keys and %d other rows written, at least %d: the statistics are refreshed now.",
                written,
                changed,
                self.ANALYZE_AFTER,
            )
            await self.queries.analyze()
        else:
            self.logger.debug("%d rows written: the statistics are left to autovacuum.", written + changed)
        return written
