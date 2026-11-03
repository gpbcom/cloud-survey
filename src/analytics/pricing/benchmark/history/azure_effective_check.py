from __future__ import annotations

# Standard Library Imports.
from collections import Counter
from datetime import date, timedelta
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from analytics.pricing.benchmark.history.stored_history import StoredHistory
from analytics.pricing.benchmark.sources.official.azure_retail_source import AzureRetailSource
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.benchmark.results.dates.effective_date_check import EffectiveDateCheck
from models.pricing.benchmark.results.dates.effective_date_match import EffectiveDateMatch
from models.pricing.enums import BenchmarkSource, BenchmarkStatus, DateVerdict
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries


class AzureEffectiveCheck:
    """Compare the day each official Azure Retail price applies from with the day the stored history has it.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        TOLERANCE (ClassVar[int]): The months within which the two days agree.
        history (StoredHistory): The stored prices over time.
        logger (Logger): The check logger.

    Notes:
        - The API gives each current price with its `effectiveStartDate`. The stored history, live and replayed
          from the archived API pages, should hold that price from that day.
        - A price the stored history has only from a later day is late when the history priced the item before
          (another price stood then), or of later coverage when the history starts after the official day. One it
          has before the official day is early (Azure moves the start of a meter it re-issues).
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.AZURE_EFFECTIVE
    TOLERANCE: ClassVar[int] = 1

    def __init__(
        self, queries: PriceBenchmarkQueries, config: BenchmarkConfig, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the check.

        Args:
            queries (PriceBenchmarkQueries): Reads the stored prices.
            config (BenchmarkConfig): The tolerances and stored-price filters.
            logger (Optional[Logger]): The check logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.history = StoredHistory(queries, config)
        self.logger.debug("Azure effective date check ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _months(self, start: date, end: date) -> int:
        """Count the months from one day to another.

        Args:
            start (date): The first day.
            end (date): The second.

        Returns:
            int: The whole months between them, negative when the second is earlier.
        """
        return (end.year - start.year) * 12 + end.month - start.month

    def _verdict(self, official: date, since: Optional[date], first: Optional[date]) -> DateVerdict:
        """Judge how the stored history dates an official price.

        Args:
            official (date): The day the official price applies from.
            since (Optional[date]): The day the stored history has it from.
            first (Optional[date]): The first day the stored history prices the item.

        Returns:
            DateVerdict: Agrees, later coverage, late, early or missing.
        """
        if since is None:
            return DateVerdict.MISSING
        lag = self._months(official, since)
        if abs(lag) <= self.TOLERANCE:
            return DateVerdict.AGREES
        if lag < 0:
            return DateVerdict.EARLY
        if first is not None and first > official + timedelta(days=31):
            return DateVerdict.LATER_COVERAGE
        return DateVerdict.LATE

    def _match(self, reference: ReferencePrice, provider: CloudProvider) -> Optional[EffectiveDateMatch]:
        """Date an official price in the stored history.

        Args:
            reference (ReferencePrice): The official price and its effective day.
            provider (CloudProvider): The provider.

        Returns:
            Optional[EffectiveDateMatch]: The official and stored days, `None` without an official day.
        """
        if reference.effective is None:
            self.logger.debug("%s in %s has no effective day: not dated.", reference.item, reference.region)
            return None
        since, first = self.history.dates(provider, reference.item, reference.region, reference.price)
        verdict = self._verdict(reference.effective, since, first)
        if verdict is not DateVerdict.AGREES:
            self.logger.debug(
                "%s in %s at %s: official from %s, stored from %s (history from %s): %s.",
                reference.item,
                reference.region,
                reference.price,
                reference.effective,
                since,
                first,
                verdict.value,
            )
        return EffectiveDateMatch(
            item=reference.item,
            region=reference.region,
            price=reference.price,
            currency=reference.currency,
            official_since=reference.effective,
            stored_since=since,
            stored_first=first,
            lag_months=self._months(reference.effective, since) if since else None,
            verdict=verdict,
        )

    def _order(self, match: EffectiveDateMatch) -> Tuple[str, int, str, str]:
        """Order the dated prices: the disagreements first, the largest lags first.

        Args:
            match (EffectiveDateMatch): A dated price.

        Returns:
            Tuple[str, int, str, str]: Its sort key.
        """
        return (
            "1" if match.verdict is DateVerdict.AGREES else "0",
            -abs(match.lag_months or 0),
            match.item,
            match.region,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def check(
        self, source: ReferenceSourceConfig, wanted: List[Tuple[str, str]], reader: AzureRetailSource
    ) -> EffectiveDateCheck:
        """Date the official prices of the stored machines picked in the stored history.

        Args:
            source (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): The stored machines and regions picked.
            reader (AzureRetailSource): Asks the API (its answers cached for the day).

        Returns:
            EffectiveDateCheck: Each official price and its stored days.

        Raises:
            BenchmarkSourceError: If the API cannot be read.
            StorageError: If the stored prices cannot be read.
        """
        provider = source.providers.get("azure", CloudProvider.AZURE)
        references = await reader.references(source, wanted, None)
        await self.history.load(
            provider, sorted({region for _, region in wanted}), sorted({item for item, _ in wanted})
        )
        matches = [match for reference in references if (match := self._match(reference, provider)) is not None]
        verdicts = Counter(match.verdict for match in matches)
        self.logger.info(
            "%d Azure prices dated: %s.",
            len(matches),
            ", ".join(f"{count} {verdict.value}" for verdict, count in verdicts.most_common()) or "none",
        )
        if verdicts[DateVerdict.LATE]:
            self.logger.warning(
                "%d Azure prices reach the stored history later than their official start.", verdicts[DateVerdict.LATE]
            )
        return EffectiveDateCheck(
            source=self.SOURCE,
            title=source.title,
            status=BenchmarkStatus.OK,
            matches=sorted(matches, key=self._order),
            notes=list(source.notes),
        )
