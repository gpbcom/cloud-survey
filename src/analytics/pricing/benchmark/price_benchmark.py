from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Mapping, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.benchmark.history.aws_version_check import AwsVersionCheck
from analytics.pricing.benchmark.history.azure_effective_check import AzureEffectiveCheck
from analytics.pricing.benchmark.history.literature_check import LiteratureCheck
from analytics.pricing.benchmark.history.storage_series_check import StorageSeriesCheck
from analytics.pricing.benchmark.price_matcher import PriceMatcher
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.benchmark.sources.base_reference_source import BaseReferenceSource
from analytics.pricing.benchmark.sources.official.aws_price_list_source import AwsPriceListSource
from analytics.pricing.benchmark.sources.official.azure_retail_source import AzureRetailSource
from analytics.pricing.benchmark.sources.official.google_billing_source import GoogleBillingSource
from analytics.pricing.benchmark.sources.third_party.eu_price_index_source import EuPriceIndexSource
from analytics.pricing.benchmark.sources.third_party.infracost_source import InfracostSource
from analytics.pricing.benchmark.sources.third_party.vantage_source import VantageSource
from analytics.pricing.benchmark.stored_prices import StoredPrices
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.results.benchmark_report import BenchmarkReport
from models.pricing.benchmark.results.dates.effective_date_check import EffectiveDateCheck
from models.pricing.benchmark.results.history_check import HistoryCheck
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.benchmark.results.timeline.timeline_check import TimelineCheck
from models.pricing.enums import BenchmarkSource, BenchmarkStatus
from models.pricing.evolution.evolution_config import EvolutionConfig
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries
from storage.storage import Storage


class PriceBenchmark:
    """Benchmark the stored prices against the outside price sources.

    Attributes:
        config (BenchmarkConfig): The sources, tolerances and series.
        fetcher (ReferenceFetcher): Downloads the sources.
        queries (PriceBenchmarkQueries): Reads the stored prices.
        stored (StoredPrices): The stored prices of the items compared.
        matcher (PriceMatcher): Compares each outside price with its stored one.
        readers (Dict[BenchmarkSource, BaseReferenceSource]): The reader of each source of current prices.
        storage_series (StorageSeriesCheck): Compares the storage price series.
        literature (LiteratureCheck): Compares the studies' yearly changes.
        aws_versions (AwsVersionCheck): Compares the stored AWS history with the official versions over time.
        azure_dates (AzureEffectiveCheck): Compares the stored Azure history with the official effective dates.
        HISTORIES (ClassVar[Tuple[BenchmarkSource, ...]]): The sources compared with the stored history, not with
            the current prices.
        environment (Mapping[str, str]): Where the API keys are read.
        logger (Logger): The benchmark logger.

    Notes:
        - A source needing an API key (`key_env`) is skipped, not failed, when the variable is not set.
        - A source that cannot be read is reported as failed with its reason: the others still run.
        - The sources priced item by item (`sample`) are asked the stored items picked evenly
          (`StoredPrices.pairs`).
    """

    HISTORIES: ClassVar[Tuple[BenchmarkSource, ...]] = (
        BenchmarkSource.STORAGE_SERIES,
        BenchmarkSource.LITERATURE,
        BenchmarkSource.AWS_VERSIONS,
        BenchmarkSource.AZURE_EFFECTIVE,
    )

    def __init__(
        self,
        storage: Storage,
        config: BenchmarkConfig,
        fetcher: ReferenceFetcher,
        evolution: EvolutionConfig,
        environment: Mapping[str, str],
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the benchmark.

        Args:
            storage (Storage): The open storage.
            config (BenchmarkConfig): The sources, tolerances and series.
            fetcher (ReferenceFetcher): Downloads the sources.
            evolution (EvolutionConfig): The scope of the price evolution lines (the studies' comparison).
            environment (Mapping[str, str]): Where the API keys are read (the process environment).
            logger (Optional[Logger]): The benchmark logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config = config
        self.fetcher = fetcher
        self.environment = environment
        self.queries = PriceBenchmarkQueries(storage.database, config.timeout_s)
        self.stored = StoredPrices(self.queries, config)
        self.matcher = PriceMatcher(config, self.stored)
        self.readers: Dict[BenchmarkSource, BaseReferenceSource] = {
            BenchmarkSource.AZURE_RETAIL: AzureRetailSource(fetcher),
            BenchmarkSource.AWS_PRICE_LIST: AwsPriceListSource(fetcher),
            BenchmarkSource.GOOGLE_BILLING: GoogleBillingSource(fetcher),
            BenchmarkSource.VANTAGE: VantageSource(fetcher),
            BenchmarkSource.INFRACOST: InfracostSource(fetcher),
            BenchmarkSource.EU_PRICE_INDEX: EuPriceIndexSource(fetcher),
        }
        self.storage_series = StorageSeriesCheck(fetcher, self.queries, config)
        self.literature = LiteratureCheck(storage, self.queries, evolution)
        self.aws_versions = AwsVersionCheck(storage, fetcher, self.queries, config)
        self.azure_dates = AzureEffectiveCheck(self.queries, config)
        keyed = [source.value for source, settings in config.sources.items() if settings.key_env]
        ready = [
            source.value
            for source, settings in config.sources.items()
            if settings.key_env and environment.get(settings.key_env)
        ]
        self.logger.debug(
            "Price benchmark ready: %d readers, keyed sources %s, keys set for %s.",
            len(self.readers),
            ", ".join(keyed) or "none",
            ", ".join(ready) or "none",
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _skipped(
        self, source: BenchmarkSource, config: ReferenceSourceConfig, status: BenchmarkStatus, reason: str
    ) -> SourceBenchmark:
        """Report a source that was not compared.

        Args:
            source (BenchmarkSource): The source.
            config (ReferenceSourceConfig): Its configuration.
            status (BenchmarkStatus): Skipped or failed.
            reason (str): Why.

        Returns:
            SourceBenchmark: The report of the source, without prices.
        """
        self.logger.warning("The price source %s is %s: %s.", source.value, status.value, reason)
        return SourceBenchmark(
            source=source,
            title=config.title,
            kind=config.kind,
            status=status,
            reason=reason,
            licence=config.licence,
            credit=config.credit,
            notes=list(config.notes),
        )

    def _notes(self, providers: Sequence[CloudProvider]) -> List[str]:
        """Say what the stored side of a comparison left out.

        Args:
            providers (Sequence[CloudProvider]): The providers compared.

        Returns:
            List[str]: One sentence per provider with stored prices left out by its label pattern.
        """
        return [
            f"{self.stored.excluded[provider]} current {provider.value} prices stored as on-demand are spot or "
            "low-priority meters by their label: they are left out of the comparison."
            for provider in providers
            if self.stored.excluded.get(provider)
        ]

    async def _source(
        self, source: BenchmarkSource, config: ReferenceSourceConfig, sample: Optional[int]
    ) -> Tuple[SourceBenchmark, List[PriceMatch]]:
        """Compare the stored prices with a source of current prices.

        Args:
            source (BenchmarkSource): The source.
            config (ReferenceSourceConfig): Its configuration.
            sample (Optional[int]): The items asked one by one, the configured number when `None`.

        Returns:
            Tuple[SourceBenchmark, List[PriceMatch]]: The summary and every outside price with its stored one.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        self.logger.info("Benchmarking the stored prices against %s (%s).", config.title, config.kind.value)
        reader = self.readers.get(source)
        key = self.environment.get(config.key_env, "") if config.key_env else None
        if reader is None:
            return self._skipped(source, config, BenchmarkStatus.SKIPPED, "no reader of current prices"), []
        if config.key_env and not key:
            return self._skipped(source, config, BenchmarkStatus.SKIPPED, f"no API key: set {config.key_env}"), []
        providers = list(dict.fromkeys(config.providers.values()))
        if not providers:
            return self._skipped(source, config, BenchmarkStatus.SKIPPED, "no provider mapped"), []
        self.logger.debug("%s prices %s.", source.value, ", ".join(provider.value for provider in providers))
        for provider in providers:
            await self.stored.load(provider)
        wanted = self.stored.pairs(providers[0], config.sample if sample is None else sample) if config.sample else []
        if config.sample:
            self.logger.info(
                "%d stored %s items asked one by one to %s.", len(wanted), providers[0].value, source.value
            )
        reader.skipped = 0
        try:
            references = await reader.references(config, wanted, key)
        except BenchmarkSourceError as e:
            self.logger.error("The price source %s failed: %s", source.value, e.reason)
            return self._skipped(source, config, BenchmarkStatus.FAILED, e.reason), []
        if reader.skipped:
            self.logger.warning(
                "%d rows of %s had no usable price (missing, zero or malformed) and were left out.",
                reader.skipped,
                source.value,
            )
        if not references:
            self.logger.warning("The price source %s gave no price.", source.value)
        matches = [self.matcher.match(reference, config) for reference in references]
        summary = self.matcher.summarise(source, config, matches, self._notes(providers))
        self.logger.info(
            "%s: %d prices, %d matched, %d same, %d close, %d far.",
            source.value,
            summary.references,
            summary.matched,
            summary.same,
            summary.close,
            summary.far,
        )
        return summary, matches

    async def _history(self, selected: Sequence[BenchmarkSource]) -> List[HistoryCheck]:
        """Compare the stored histories with the storage series and the studies.

        Args:
            selected (Sequence[BenchmarkSource]): The sources asked.

        Returns:
            List[HistoryCheck]: The checks of the series, then of the studies.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        checks: List[HistoryCheck] = []
        series = self.config.sources.get(BenchmarkSource.STORAGE_SERIES)
        if BenchmarkSource.STORAGE_SERIES in selected and series is not None:
            self.logger.info(
                "Comparing %d storage price series with %s.", len(self.config.storage_series), series.title
            )
            try:
                checks.extend(await self.storage_series.check(series))
            except BenchmarkSourceError as e:
                self.logger.warning("The storage series are not compared: %s", e.reason)
        elif BenchmarkSource.STORAGE_SERIES in selected:
            self.logger.warning("The storage series source is not configured: not compared.")
        else:
            self.logger.debug("The storage series are not asked.")
        if BenchmarkSource.LITERATURE in selected:
            self.logger.info("Comparing %d studies' yearly changes with the stored lines.", len(self.config.literature))
            checks.extend(await self.literature.check(list(self.config.literature)))
        else:
            self.logger.debug("The studies are not asked.")
        skipped = [check.key for check in checks if check.status is not BenchmarkStatus.OK]
        if skipped:
            self.logger.warning("%d history checks not compared: %s.", len(skipped), ", ".join(skipped))
        return checks

    async def _timeline(self) -> Optional[TimelineCheck]:
        """Compare the stored AWS history with the official price list versions over time.

        Returns:
            Optional[TimelineCheck]: The comparison day by day (failed with its reason when a file cannot be read),
                `None` when the source is not configured.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        source = self.config.sources.get(BenchmarkSource.AWS_VERSIONS)
        reader = self.readers[BenchmarkSource.AWS_PRICE_LIST]
        if source is None or not isinstance(reader, AwsPriceListSource):
            self.logger.warning("The AWS price list versions are not configured: not compared.")
            return None
        self.logger.info("Comparing the stored AWS history with %s.", source.title)
        try:
            return await self.aws_versions.check(source, reader)
        except BenchmarkSourceError as e:
            self.logger.error("The AWS price list versions cannot be compared: %s", e.reason)
            return TimelineCheck(
                source=BenchmarkSource.AWS_VERSIONS, title=source.title, status=BenchmarkStatus.FAILED, reason=e.reason
            )

    async def _dates(self, sample: Optional[int]) -> Optional[EffectiveDateCheck]:
        """Compare the stored Azure history with the official effective dates of the Azure machines picked.

        Args:
            sample (Optional[int]): The machines asked, the configured number when `None`.

        Returns:
            Optional[EffectiveDateCheck]: Each official price and its stored days (failed with its reason when the API
                cannot be read), `None` when the source is not configured.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        source = self.config.sources.get(BenchmarkSource.AZURE_EFFECTIVE)
        reader = self.readers[BenchmarkSource.AZURE_RETAIL]
        if source is None or not isinstance(reader, AzureRetailSource):
            self.logger.warning("The Azure effective dates are not configured: not compared.")
            return None
        provider = source.providers.get("azure", CloudProvider.AZURE)
        await self.stored.load(provider)
        wanted = self.stored.pairs(provider, source.sample if sample is None else sample)
        self.logger.info("Dating %d official Azure prices in the stored history.", len(wanted))
        try:
            return await self.azure_dates.check(source, wanted, reader)
        except BenchmarkSourceError as e:
            self.logger.error("The Azure effective dates cannot be compared: %s", e.reason)
            return EffectiveDateCheck(
                source=BenchmarkSource.AZURE_EFFECTIVE,
                title=source.title,
                status=BenchmarkStatus.FAILED,
                reason=e.reason,
            )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, selected: Sequence[BenchmarkSource], sample: Optional[int] = None) -> BenchmarkReport:
        """Benchmark the stored prices against the sources asked.

        Args:
            selected (Sequence[BenchmarkSource]): The sources asked.
            sample (Optional[int]): The items asked one by one per source, the configured number when `None`.

        Returns:
            BenchmarkReport: Each source's comparison, the history checks and every price compared.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        summaries: List[SourceBenchmark] = []
        matches: List[PriceMatch] = []
        self.logger.info("Price benchmark started: %s.", ", ".join(source.value for source in selected))
        unconfigured = [source.value for source in selected if source not in self.config.sources]
        if unconfigured:
            self.logger.warning("Price sources asked but not configured: %s.", ", ".join(unconfigured))
        for source, config in self.config.sources.items():
            if source not in selected or source in self.HISTORIES:
                self.logger.debug("%s is not a source of current prices asked.", source.value)
                continue
            summary, compared = await self._source(source, config, sample)
            summaries.append(summary)
            matches.extend(compared)
        history = await self._history(selected)
        timelines = [await self._timeline()] if BenchmarkSource.AWS_VERSIONS in selected else []
        dates = [await self._dates(sample)] if BenchmarkSource.AZURE_EFFECTIVE in selected else []
        self.logger.info(
            "Price benchmark done: %d sources, %d prices compared, %d history checks, %d timelines, %d date checks.",
            len(summaries),
            len(matches),
            len(history),
            len(timelines),
            len(dates),
        )
        return BenchmarkReport(
            day=date.today(),
            sources=summaries,
            history=history,
            matches=matches,
            timelines=[timeline for timeline in timelines if timeline is not None],
            dates=[check for check in dates if check is not None],
            not_automatable=dict(self.config.not_automatable),
        )
