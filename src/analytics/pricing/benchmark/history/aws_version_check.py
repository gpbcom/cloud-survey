from __future__ import annotations

# Standard Library Imports.
from datetime import UTC, date, datetime, time
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Set, Tuple

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from analytics.pricing.benchmark.history.stored_history import StoredHistory
from analytics.pricing.benchmark.price_matcher import PriceMatcher
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.benchmark.sources.official.aws_price_list_source import AwsPriceListSource
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.results.timeline.dated_benchmark import DatedBenchmark
from models.pricing.benchmark.results.timeline.timeline_check import TimelineCheck
from models.pricing.enums import BenchmarkSource, BenchmarkStatus
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries
from storage.storage import Storage


class AwsVersionCheck:
    """Compare the stored AWS EC2 history with the official price list version in effect on each day compared.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        OUTLIERS (ClassVar[int]): The farthest prices kept per day.
        EXAMPLES (ClassVar[int]): The official prices lacking in the stored history named per day.
        storage (Storage): The open storage (the versions the backfill merged).
        fetcher (ReferenceFetcher): Downloads the version index.
        config (BenchmarkConfig): The tolerances and stored-price filters.
        history (StoredHistory): The stored prices over time.
        logger (Logger): The check logger.

    Notes:
        - The days compared are `since`, then every `step_months`, up to today. On each, the version whose effective
          period holds the day is read (its region files, streamed, cached for the day) and compared with the stored
          prices valid that day, by the same matcher as the current prices.
        - A day whose version the backfill did not merge shows what the stored history misses between the versions
          it merged (`aws_backfill_step_months`): a price changed by a skipped version reads as different.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.AWS_VERSIONS
    OUTLIERS: ClassVar[int] = 3
    EXAMPLES: ClassVar[int] = 5

    def __init__(
        self,
        storage: Storage,
        fetcher: ReferenceFetcher,
        queries: PriceBenchmarkQueries,
        config: BenchmarkConfig,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the check.

        Args:
            storage (Storage): The open storage.
            fetcher (ReferenceFetcher): Downloads the version index.
            queries (PriceBenchmarkQueries): Reads the stored prices.
            config (BenchmarkConfig): The tolerances and stored-price filters.
            logger (Optional[Logger]): The check logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.fetcher = fetcher
        self.config = config
        self.history = StoredHistory(queries, config)
        self.logger.debug("AWS version check ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _versions(self, document: JsonValue) -> List[Tuple[date, Optional[date], str]]:
        """Read the versions of the price list index.

        Args:
            document (JsonValue): The index (`versions` with their effective begin and end dates).

        Returns:
            List[Tuple[date, Optional[date], str]]: Each version's first day, its end (`None` while current) and
                id, oldest first.

        Raises:
            BenchmarkSourceError: If the index has no versions.
        """
        versions = document.get("versions") if isinstance(document, dict) else None
        if not isinstance(versions, dict) or not versions:
            self.logger.error("The AWS EC2 version index has no versions.")
            raise BenchmarkSourceError(self.SOURCE.value, "the version index has no versions")
        read: List[Tuple[date, Optional[date], str]] = []
        for version, period in versions.items():
            begin = str(period.get("versionEffectiveBeginDate") or "")[:10] if isinstance(period, dict) else ""
            end = str(period.get("versionEffectiveEndDate") or "")[:10] if isinstance(period, dict) else ""
            if len(begin) != 10:
                self.logger.warning("The AWS EC2 version %s has no effective date: left out.", version)
                continue
            read.append((date.fromisoformat(begin), date.fromisoformat(end) if len(end) == 10 else None, version))
        read.sort()
        self.logger.info("%d AWS EC2 versions listed, from %s to %s.", len(read), read[0][0], read[-1][0])
        return read

    def _days(self, source: ReferenceSourceConfig) -> List[date]:
        """List the days compared.

        Args:
            source (ReferenceSourceConfig): The source (`since` and `step_months`).

        Returns:
            List[date]: `since`, then every `step_months`, up to today (`since` alone when the step is 0).
        """
        if source.since is None:
            self.logger.warning("No first day configured: the current version alone is compared.")
            return [date.today()]
        days = [source.since]
        while source.step_months:
            months = days[-1].year * 12 + days[-1].month - 1 + source.step_months
            following = date(months // 12, months % 12 + 1, min(days[-1].day, 28))
            if following > date.today():
                break
            days.append(following)
        self.logger.debug("%d days compared: %s.", len(days), ", ".join(day.isoformat() for day in days))
        return days

    async def _merged(self, provider: CloudProvider) -> Set[str]:
        """List the versions the backfill merged.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            Set[str]: The versions of the price files read.

        Raises:
            StorageError: If the price sources cannot be read.
        """
        sources = await self.storage.price_sources.versions(provider.value)
        merged = {source.version for key, source in sources.items() if "/AmazonEC2/" in key and source.version}
        self.logger.info("%d AWS EC2 versions merged by the backfill.", len(merged))
        return merged

    def _missing(self, matches: List[PriceMatch], provider: CloudProvider) -> List[str]:
        """Say which official prices of a day the stored history lacks, and from when it has them.

        Args:
            matches (List[PriceMatch]): The day's official prices and the stored ones.
            provider (CloudProvider): The provider.

        Returns:
            List[str]: One sentence with the count and the first examples, none when nothing lacks.
        """
        missing = [match.reference for match in matches if match.stored is None]
        if not missing:
            return []
        examples = []
        for reference in missing[: self.EXAMPLES]:
            since, first = self.history.dates(provider, reference.item, reference.region, reference.price)
            stored = since or first
            examples.append(f"{reference.item} ({f'stored from {stored}' if stored else 'never stored'})")
        never = sum(
            1
            for reference in missing
            if self.history.dates(provider, reference.item, reference.region, reference.price)[1] is None
        )
        self.logger.info(
            "%d official prices lack in the stored history that day, %d of them never stored.", len(missing), never
        )
        return [
            f"{len(missing)} official prices have no stored price that day ({never} never stored), e.g. "
            + ", ".join(examples)
            + "."
        ]

    async def _day(
        self,
        day: date,
        version: str,
        source: ReferenceSourceConfig,
        reader: AwsPriceListSource,
        provider: CloudProvider,
    ) -> DatedBenchmark:
        """Compare the version in effect on a day with the stored prices valid that day.

        Args:
            day (date): The day.
            version (str): The version in effect.
            source (ReferenceSourceConfig): The source (its region file template and regions).
            reader (AwsPriceListSource): Reads a region file.
            provider (CloudProvider): The provider.

        Returns:
            DatedBenchmark: The day's comparison (its merged flag set by the caller).

        Raises:
            BenchmarkSourceError: If a version file cannot be read.
        """
        template = source.urls["region"].replace("{version}", version)
        dated = source.model_copy(update={"urls": {"region": template}})
        references = [
            reference.model_copy(update={"source": self.SOURCE})
            for reference in await reader.references(dated, [], None)
        ]
        moment = datetime.combine(day, time(12), tzinfo=UTC)
        matcher = PriceMatcher(self.config, self.history.at(provider, moment))
        matches = [matcher.match(reference, source) for reference in references]
        summary = matcher.summarise(self.SOURCE, source, matches, self._missing(matches, provider))
        self.logger.info(
            "%s (version %s): %d official prices, %d matched, %d same, %d close, %d far.",
            day,
            version,
            summary.references,
            summary.matched,
            summary.same,
            summary.close,
            summary.far,
        )
        return DatedBenchmark(
            day=day,
            version=version,
            summary=summary.model_copy(update={"outliers": summary.outliers[: self.OUTLIERS]}),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def check(self, source: ReferenceSourceConfig, reader: AwsPriceListSource) -> TimelineCheck:
        """Compare the stored history with the official version in effect on each day.

        Args:
            source (ReferenceSourceConfig): The source.
            reader (AwsPriceListSource): Reads a region file.

        Returns:
            TimelineCheck: Each day's comparison.

        Raises:
            BenchmarkSourceError: If the index or a version file cannot be read.
            StorageError: If the stored prices cannot be read.
        """
        provider = source.providers.get("aws", CloudProvider.AWS)
        versions = self._versions(await self.fetcher.json(source.urls["index"]))
        merged = await self._merged(provider)
        await self.history.load(provider, source.regions)
        days: List[DatedBenchmark] = []
        for day in self._days(source):
            version = next((item for item in versions if item[0] <= day and (item[1] is None or day < item[1])), None)
            if version is None:
                self.logger.warning("No AWS EC2 version was in effect on %s: the day is left out.", day)
                continue
            compared = await self._day(day, version[2], source, reader, provider)
            days.append(compared.model_copy(update={"merged": version[2] in merged}))
        skipped = [entry for entry in days if not entry.merged]
        notes = [
            f"{len(days) - len(skipped)} of the {len(days)} versions compared were merged by the backfill, the others "
            "fall between the versions it merged."
        ]
        self.logger.info(
            "AWS EC2 history compared on %d days, %d of them on unmerged versions.", len(days), len(skipped)
        )
        return TimelineCheck(
            source=self.SOURCE,
            title=source.title,
            status=BenchmarkStatus.OK,
            regions=list(source.regions),
            days=days,
            notes=notes,
        )
