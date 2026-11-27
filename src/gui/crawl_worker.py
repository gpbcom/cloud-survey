from __future__ import annotations

# Standard Library Imports.
import asyncio
import threading
from datetime import UTC, datetime
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Sequence, Union

# Third Party Imports.
from pydantic import JsonValue  # isort: skip
from PyQt6.QtCore import QObject, pyqtSignal

# First Party Imports.
from analytics.archive.price_history_run import PriceHistoryRun
from analytics.companies.companies_run import CompaniesRun
from analytics.companies.exception import CompaniesAnalyticsError
from analytics.markets.markets_collector import MarketsCollector
from analytics.metrics.home.home_market_metrics import HomeMarketMetrics
from analytics.metrics.trends.trend_metric_bridge import TrendMetricBridge
from analytics.prices.price_collector import PriceCollector
from analytics.prices.prices_run import PricesRun
from analytics.prices.prices_settings_reader import PricesSettingsReader
from crawler.enums import CrawlSource
from crawler.exception import CrawlerError, EmptyCrawlError
from crawler.runner import CatalogueRunner
from curated.exception import CuratedError
from models.cloud.enums import CloudProvider, Country
from models.cloud.prices.settings.prices_settings import PricesSettings
from models.cloud.products.product import CloudProduct
from models.cloud.software.marketplace_software import MarketplaceSoftware
from models.companies.enums import CompanyFeed
from models.markets.crawl_scope import CrawlScope
from models.markets.enums import MarketFeed
from models.markets.markets_catalog import MarketsCatalog
from storage.exception import StorageError


class CrawlWorker(QObject):
    """Crawl one cloud provider catalogue or marketplace, those of a country, or every one, in a background `QThread`.

    Attributes:
        STREAM_BATCH (ClassVar[int]): The facts of a companies crawl written, then shown, at once.
        METRIC_SOURCES (ClassVar[FrozenSet[CrawlSource]]): The crawls whose data feed the provider metrics: the
            metrics are computed again once they are over.
        product_crawled (pyqtSignal): Emitted for each crawled product, with the provider and its product count.
        company_batch (pyqtSignal): Emitted for each batch of companies facts written, with the source, the facts
            (each naming its kind) and the rows written.
        succeeded (pyqtSignal): Emitted at the end of a successful crawl, with a summary.
        failed (pyqtSignal): Emitted when the crawl failed, with the reason.
        warned (pyqtSignal): Emitted when steps of a successful crawl failed (the fill of the price history), with
            the reasons.
        stopped (pyqtSignal): Emitted once the crawl is over, whatever its outcome.
        runner (CatalogueRunner): The runner crawling the catalogues into the store.
        provider (Optional[CloudProvider]): The crawled cloud provider, `None` for several of them.
        country (Optional[Country]): The country whose providers are crawled when no provider is given, `None` for
            every provider.
        source (CrawlSource): What is crawled: the catalogues, the marketplaces, the statistics, the markets, the
            companies or the prices (and their coverage report).
        providers (Optional[List[CloudProvider]]): The crawled cloud providers when no provider is given, before the
            country filter, `None` for every one.
        feeds (List[MarketFeed]): The markets sources crawled (`CrawlSource.MARKETS`), every one when empty.
        company_feeds (List[CompanyFeed]): The companies sources crawled (`CrawlSource.COMPANIES`), every one when
            empty.
        companies (List[str]): The companies crawled (`CrawlSource.COMPANIES`), every one of the catalogue when
            empty.
        stop_event (threading.Event): Set by `request_stop`: the companies crawl ends gracefully.
        market_history (bool): Whether the Synergy market history follows (`CrawlSource.CATALOGUE`) or ends
            (`CrawlSource.STATISTICS`) the crawl, with its derivations: the `cloud` market shares and the provider
            metrics.
        counts (Dict[CloudProvider, int]): The products (or software) crawled so far, by cloud provider.

    Notes:
        With `market_history`, the statistics crawl is followed by the shares of the stored reports
        (`MarketsCollector.write_stored_shares`, no markets crawl needed), `Storage.refresh_metrics` and the trend chart
        measures (`TrendMetricBridge.refresh`), so that
        `market_shares` and `provider_metrics` are filled at once. A statistics crawl bringing no report keeps the
        stored statistics, and the derivations still run on them.
        The "Parallel crawls" of the explorer (the runner's `concurrency`) sets every crawl: the providers crawled
        at the same time (catalogues, marketplaces, and prices up to `PricesSettings.CONCURRENCY_LIMIT`), the
        markets sources, and the chains of companies sources (`CompaniesRun`).
        A statistics crawl reads its two sources, one after the other.
        A price crawl is followed at once, in the same thread, by the fill of the price history of its providers
        (`PriceHistoryRun`: the archive survey of the missing targets, the backfill, the service matching), which
        `CrawlSource.PRICE_HISTORY` runs alone for every provider.
    """

    STREAM_BATCH: ClassVar[int] = 25
    METRIC_SOURCES: ClassVar[FrozenSet[CrawlSource]] = frozenset(
        {
            CrawlSource.CATALOGUE,
            CrawlSource.MARKETPLACE,
            CrawlSource.BOTH,
            CrawlSource.STATISTICS,
            CrawlSource.MARKETS,
            CrawlSource.COMPANIES,
        }
    )

    product_crawled = pyqtSignal(str, int)
    company_batch = pyqtSignal(str, list, int)
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)
    warned = pyqtSignal(str)
    stopped = pyqtSignal()

    def __init__(
        self,
        runner: CatalogueRunner,
        provider: Optional[CloudProvider],
        logger: Optional[Logger] = None,
        country: Optional[Country] = None,
        source: CrawlSource = CrawlSource.CATALOGUE,
        providers: Optional[Sequence[CloudProvider]] = None,
        feeds: Optional[Sequence[MarketFeed]] = None,
        company_feeds: Optional[Sequence[CompanyFeed]] = None,
        market_history: bool = False,
        companies: Optional[Sequence[str]] = None,
    ) -> None:
        """Initialize the worker.

        Args:
            runner (CatalogueRunner): The runner crawling the catalogues into the store.
            provider (Optional[CloudProvider]): The crawled cloud provider, `None` for several of them.
            logger (Optional[Logger]): The worker logger.
            country (Optional[Country]): The country whose providers are crawled when no provider is given.
            source (CrawlSource): What is crawled: the catalogues (default), the marketplaces or the statistics.
            providers (Optional[Sequence[CloudProvider]]): The crawled cloud providers when no provider is given,
                e.g. the marketplaces chosen in the marketplace menu, `None` for every one.
            feeds (Optional[Sequence[MarketFeed]]): The markets sources crawled (`CrawlSource.MARKETS`), every one
                by default.
            company_feeds (Optional[Sequence[CompanyFeed]]): The companies sources crawled
                (`CrawlSource.COMPANIES`), every one by default.
            market_history (bool): Whether the Synergy market history and its derivations follow the catalogue
                crawls, or the statistics crawl.
            companies (Optional[Sequence[str]]): The companies crawled (`CrawlSource.COMPANIES`), every one when
                `None` or empty.
        """
        super().__init__()
        self.runner = runner
        self.provider = provider
        self.country = country
        self.source = source
        self.providers: Optional[List[CloudProvider]] = list(providers) if providers is not None else None
        self.feeds: List[MarketFeed] = list(feeds) if feeds else []
        self.company_feeds: List[CompanyFeed] = list(company_feeds) if company_feeds else []
        self.market_history = market_history
        self.companies: List[str] = list(companies) if companies else []
        self.stop_event = threading.Event()
        self.counts: Dict[CloudProvider, int] = {}
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug(
            "Crawl worker prepared: %s of %s.", source.value, provider.value if provider else "several providers"
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_product(self, provider: CloudProvider, product: Union[CloudProduct, MarketplaceSoftware]) -> None:
        """Count a crawled product (or software) and notify the GUI.

        Args:
            provider (CloudProvider): The cloud provider of the product.
            product (Union[CloudProduct, MarketplaceSoftware]): The crawled product or software.
        """
        self.counts[provider] = self.counts.get(provider, 0) + 1
        self.product_crawled.emit(provider.value, self.counts[provider])

    def _price_providers(self) -> List[CloudProvider]:
        """Get the providers whose prices are crawled or reported.

        Returns:
            List[CloudProvider]: The provider chosen, those chosen, or every provider with a crawler.
        """
        known = list(self.runner.factory.CRAWLER_MAP)
        if self.provider is not None:
            if self.provider not in known:
                self.logger.warning("The provider %s has no price crawler.", self.provider.value)
                return []
            return [self.provider]
        if self.providers is not None:
            kept = [provider for provider in self.providers if provider in known]
            self.logger.debug("%d of the %d providers chosen have a price crawler.", len(kept), len(self.providers))
            return kept
        self.logger.debug("Every provider with a price crawler is chosen: %d providers.", len(known))
        return known

    def _prices_settings(self) -> PricesSettings:
        """Read the resource caps of the price crawl (the `prices` block of `conf/settings.yaml`).

        Returns:
            PricesSettings: The settings, the defaults when the block cannot be read.

        Notes:
            The providers read at the same time are the explorer's "Parallel crawls", up to
            `PricesSettings.CONCURRENCY_LIMIT`.
        """
        settings = PricesSettingsReader(self.logger).read()
        concurrency = min(self.runner.concurrency, PricesSettings.CONCURRENCY_LIMIT)
        if concurrency < self.runner.concurrency:
            self.logger.warning(
                "%d parallel crawls asked: the prices are read %d providers at a time at most.",
                self.runner.concurrency,
                concurrency,
            )
        self.logger.debug(
            "Prices settings read: %d ms between requests, %d providers at a time.",
            settings.request_delay_ms,
            concurrency,
        )
        return settings.model_copy(update={"max_concurrency": concurrency})

    def _on_company_batch(self, feed: CompanyFeed, items: List[Dict[str, JsonValue]], rows: int) -> None:
        """Hand a batch of companies facts written to the GUI.

        Args:
            feed (CompanyFeed): The source of the batch.
            items (List[Dict[str, JsonValue]]): The facts, each naming its kind.
            rows (int): The rows written.
        """
        self.logger.debug("Companies batch of %s handed to the GUI: %d facts, %d rows.", feed.value, len(items), rows)
        self.company_batch.emit(feed.value, list(items), rows)

    async def _crawl_marketplaces(self) -> str:
        """Run a marketplace crawl.

        Returns:
            str: The crawl summary.
        """
        self.logger.debug("Running a marketplace crawl.")
        if self.provider is None:
            available = self.runner.factory.marketplace_providers() if self.providers is None else self.providers
            targets = [provider for provider in available if self.country in (None, provider.country)]
            self.logger.debug("Crawling %d marketplaces.", len(targets))
            written = await self.runner.run_all_marketplaces(self._on_product, targets)
            failed = len(targets) - len(written)
            if failed:
                self.logger.warning("%d of %d marketplace crawls failed.", failed, len(targets))
            self.logger.info("%d marketplaces updated.", len(written))
            return f"{len(written)} marketplaces updated" + (f", {failed} failed (see the logs)" if failed else "")
        summary = await self.runner.run_marketplace(self.provider, self._on_product)
        self.logger.info("%d %s software written.", summary.found, self.provider.value)
        return (
            f"{summary.found} {self.provider.value} software written "
            f"({summary.added} added, {summary.updated} updated, {summary.deleted} deleted)"
        )

    async def _crawl_catalogues(self) -> str:
        """Run a catalogue crawl.

        Returns:
            str: The crawl summary.
        """
        self.logger.debug("Running a catalogue crawl.")
        if self.provider is None:
            available = list(CloudProvider) if self.providers is None else self.providers
            targets = [provider for provider in available if self.country in (None, provider.country)]
            self.logger.debug("Crawling %d catalogues.", len(targets))
            chosen = self.country is not None or self.providers is not None
            written = await self.runner.run_all(self._on_product, targets if chosen else None)
            failed = len(targets) - len(written)
            if failed:
                self.logger.warning("%d of %d catalogue crawls failed.", failed, len(targets))
            self.logger.info("%d catalogues updated.", len(written))
            return f"{len(written)} catalogues updated" + (f", {failed} failed (see the logs)" if failed else "")
        summary = await self.runner.run(self.provider, self._on_product)
        self.logger.info("%d %s products written.", summary.found, self.provider.value)
        return (
            f"{summary.found} {self.provider.value} products written "
            f"({summary.added} added, {summary.updated} updated, {summary.deleted} deleted)"
        )

    async def _refresh_metrics(self) -> int:
        """Compute the provider metrics again: the derived and Synergy measures, then the trend chart measures.

        Returns:
            int: The measures written.

        Raises:
            StorageError: If the storage cannot be read or written.
        """
        now = datetime.now(UTC)
        self.logger.debug("Computing the provider metrics again after the crawl.")
        metrics = await self.runner.storage.refresh_metrics(now)
        metrics += await TrendMetricBridge(logger=self.logger).refresh(self.runner.storage, now)
        metrics += await HomeMarketMetrics(logger=self.logger).refresh(self.runner.storage, now)
        self.logger.info("%d provider metrics computed again.", metrics)
        return metrics

    async def _derive_market_history(self) -> str:
        """Write the cloud market shares of the stored Synergy reports, then compute the provider metrics again.

        Returns:
            str: The derivation summary.

        Raises:
            StorageError: If the storage cannot be read or written, or the curated catalogues were never seeded.
        """
        self.logger.debug("Deriving the cloud market shares and the provider metrics.")
        catalogs = self.runner.storage.catalogs
        collector = MarketsCollector(
            await catalogs.markets(), await catalogs.chronology(), self.runner.storage, self.logger
        )
        shares = await collector.write_stored_shares()
        metrics = await self._refresh_metrics()
        self.logger.info("%d market shares and %d provider metrics derived.", shares, metrics)
        return f"{shares} market shares and {metrics} provider metrics derived"

    async def _crawl_statistics(self) -> str:
        """Run the statistics crawl, followed by its derivations with `market_history`.

        Returns:
            str: The crawl summary.

        Raises:
            CrawlerError: If the crawl fails, or brings no report without `market_history`.
            StorageError: If the storage cannot be read or written.
        """
        self.logger.debug("Running a statistics crawl%s.", " with its derivations" if self.market_history else "")
        try:
            await self.runner.run_quoted_statistics()
            await self.runner.run_home_market_statistics()
            summary = await self.runner.run_statistics()
        except EmptyCrawlError:
            if not self.market_history:
                self.logger.error("The statistics crawl brought no report.")
                raise
            self.logger.warning("The statistics crawl brought no report: deriving from the stored statistics.")
            reports = "no new market report"
        else:
            self.logger.info("%d market reports written.", summary.found)
            reports = f"{summary.found} market reports written"
        if not self.market_history:
            return reports
        return f"{reports}, {await self._derive_market_history()}"

    async def _crawl_market(
        self, feed: MarketFeed, collector: MarketsCollector, catalog: MarketsCatalog, gate: asyncio.Semaphore
    ) -> int:
        """Crawl one markets source once the gate lets it in.

        Args:
            feed (MarketFeed): The source.
            collector (MarketsCollector): Writes its facts.
            catalog (MarketsCatalog): The markets catalogue.
            gate (asyncio.Semaphore): Lets the runner's `concurrency` sources in at a time.

        Returns:
            int: The rows written.
        """
        async with gate:
            self.logger.debug("Crawling the markets source %s.", feed.value)
            return await self.runner.stream_markets(feed, collector.write, catalog, CrawlScope())

    async def _crawl_markets(self) -> str:
        """Run a markets crawl: each source picked, then the measures derived from several of them.

        Returns:
            str: The crawl summary.

        Raises:
            StorageError: If the curated catalogues cannot be read (a database never seeded).

        Notes:
            As `CRAWLER_SOURCE=markets`: the World Bank weights join StatCounter (the EU-27 estimate needs them), the
            facts are written by batches as they come, then the EU-27 is estimated, the dossier's manual shares and
            the Synergy cloud shares are written, and the providers' stock measures computed. The sources run at
            the same time, the runner's `concurrency` of them (the weights are only used once they are all over).
        """
        feeds = [feed for feed in self.runner.factory.MARKETS_MAP if not self.feeds or feed in self.feeds]
        if MarketFeed.STATCOUNTER in feeds and MarketFeed.WORLD_BANK not in feeds:
            self.logger.debug("Adding the World Bank weights, which the StatCounter estimate needs.")
            feeds.insert(0, MarketFeed.WORLD_BANK)
        self.logger.debug("Running a markets crawl of %s.", ", ".join(feed.value for feed in feeds))
        catalog = await self.runner.storage.catalogs.markets()
        collector = MarketsCollector(
            catalog, await self.runner.storage.catalogs.chronology(), self.runner.storage, self.logger
        )
        gate = asyncio.Semaphore(self.runner.concurrency)
        tasks = [asyncio.ensure_future(self._crawl_market(feed, collector, catalog, gate)) for feed in feeds]
        try:
            written = sum(await asyncio.gather(*tasks))
        except Exception:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.logger.error("A markets source failed: the other sources were stopped.")
            raise
        written += await collector.finish(feeds)
        if not written:
            self.logger.warning("The markets crawl wrote no row.")
        self.logger.info("%d markets rows written.", written)
        return f"{written} markets rows written from {', '.join(feed.value for feed in feeds)}"

    async def _crawl_prices(self) -> str:
        """Run a price crawl of the providers chosen (as `CRAWLER_SOURCE=prices`), within the resource caps.

        Returns:
            str: The crawl summary.

        Raises:
            StorageError: If the prices cannot be written.
        """
        providers = self._price_providers()
        if not providers:
            self.logger.warning("No provider with a price crawler was chosen: nothing crawled.")
            return "No provider with a price crawler was chosen: nothing crawled."
        self.logger.info("Crawling the prices of %d providers.", len(providers))
        results = await PricesRun(self.runner, self._prices_settings(), self.logger).run(providers)
        changed = sum(closed + inserted for closed, inserted in results.values())
        if not changed:
            self.logger.warning("No price changed in %d providers.", len(results))
        return f"prices of {len(results)} providers crawled, {changed} rows changed"

    async def _fill_price_history(self, providers: Optional[List[CloudProvider]]) -> str:
        """Fill the price history: survey the archives, read the archived past prices, then match the services.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every one when `None`.

        Returns:
            str: The fill summary.

        Notes:
            The steps that failed are emitted (`warned`): the summary only counts them.
        """
        fill = await PriceHistoryRun(self.runner, self.logger).run(providers)
        matched = (
            f"{fill.matched} services matched"
            if fill.language_model
            else "no service matched (set the language model's API key, e.g. ANTHROPIC_API_KEY, to price the profiles)"
        )
        summary = f"price history filled: {fill.inserted} archived prices read, {fill.ended} ended, {matched}"
        if fill.failures:
            self.logger.warning("%d steps of the price history fill failed.", len(fill.failures))
            self.warned.emit("\n".join(fill.failures))
            return f"{summary}, {len(fill.failures)} steps failed"
        return summary

    async def _report_price_coverage(self) -> str:
        """Apply the curated price coverage, then report how the catalogue products are priced.

        Returns:
            str: The report summary: the live products, priced, stated unpriced and missing.

        Raises:
            StorageError: If the storage cannot be read or written.

        Notes:
            As `CRAWLER_SOURCE=price-coverage`: the curated statements are merged and the prices linked again,
            then each live product is priced, stated unpriced or missing.
        """
        self.logger.debug("Applying the curated price coverage, then reporting it.")
        collector = PriceCollector(self.runner.storage, self.logger)
        live = priced = unpriced = missing = 0
        for provider in self._price_providers():
            await collector.curate(provider, self.runner.factory.CRAWLER_MAP[provider].name_prefixes)
            coverage = await self.runner.storage.prices.coverage(provider.value)
            gaps = [name for name, has_price, stated in coverage if not has_price and not stated]
            live += len(coverage)
            priced += sum(1 for _, has_price, _ in coverage if has_price)
            unpriced += sum(1 for _, has_price, stated in coverage if stated and not has_price)
            missing += len(gaps)
            if gaps:
                self.logger.warning("%s products without price: %s", provider.value, ", ".join(gaps))
        self.logger.info(
            "Price coverage: %d live, %d priced, %d unpriced, %d missing.", live, priced, unpriced, missing
        )
        return (
            f"price coverage: {live} live products, {priced} priced, {unpriced} stated unpriced, {missing} missing"
            + (" (see the logs)" if missing else "")
        )

    async def _crawl_companies(self) -> str:
        """Run a companies crawl: each source picked, then the indicator series derived.

        Returns:
            str: The crawl summary.

        Raises:
            CrawlerError: If a catalogue cannot be loaded.
            StorageError: If the storage cannot be read or written.

        Notes:
            As `CRAWLER_SOURCE=companies`, for every company of the catalogue.
        """
        chosen = self.company_feeds
        every = [*self.runner.factory.COMPANIES_MAP, *CompaniesRun.LOCAL_FEEDS]
        feeds = [feed for feed in every if feed in chosen or (not chosen and feed not in CompaniesRun.ON_DEMAND_FEEDS)]
        self.logger.debug(
            "Running a companies crawl of %s for %s.",
            ", ".join(feed.value for feed in feeds),
            ", ".join(self.companies) or "every company",
        )
        run = CompaniesRun(self.runner, self.logger)
        written = await run.run(
            feeds,
            CrawlScope(companies=self.companies),
            observer=self._on_company_batch,
            batch_size=self.STREAM_BATCH,
            stop=self.stop_event,
        )
        self.logger.info("%d companies rows written.", written)
        summary = f"{written} companies rows written from {', '.join(feed.value for feed in feeds)}"
        if self.stop_event.is_set():
            return f"{summary} (stopped)"
        if run.refusals:
            self.logger.warning("Companies sources refused: %s.", ", ".join(feed.value for feed in run.refusals))
            return f"{summary}. {'. '.join(run.refusals.values())} (refused)"
        return summary

    async def _run_source(self) -> str:
        """Run the crawl of the source picked, on the opened storage.

        Returns:
            str: The crawl summary.
        """
        self.logger.debug("Running the %s crawl.", self.source.value)
        match self.source:
            case CrawlSource.MARKETPLACE:
                self.logger.info("Background crawl of the marketplaces.")
                return await self._crawl_marketplaces()
            case CrawlSource.STATISTICS:
                self.logger.info("Background crawl of the market statistics.")
                return await self._crawl_statistics()
            case CrawlSource.MARKETS:
                self.logger.info("Background crawl of %d markets sources.", len(self.feeds))
                return await self._crawl_markets()
            case CrawlSource.COMPANIES:
                self.logger.info("Background crawl of %d companies sources.", len(self.company_feeds))
                return await self._crawl_companies()
            case CrawlSource.PRICES:
                self.logger.info("Background crawl of the prices, then the fill of their history.")
                prices = await self._crawl_prices()
                providers = self._price_providers()
                return f"{prices}, then {await self._fill_price_history(providers)}" if providers else prices
            case CrawlSource.PRICE_HISTORY:
                self.logger.info("Background fill of the price history.")
                every = self.provider is None and self.providers is None
                return await self._fill_price_history(None if every else self._price_providers())
            case CrawlSource.PRICE_COVERAGE:
                self.logger.info("Background report of the price coverage.")
                return await self._report_price_coverage()
            case _ if self.market_history:
                self.logger.info("Background crawl of the catalogues, then of the Synergy market history.")
                catalogues = await self._crawl_catalogues()
                return f"{catalogues}, {await self._crawl_statistics()}"
            case _:
                self.logger.info("Background crawl of the catalogues.")
                return await self._crawl_catalogues()

    async def _crawl(self) -> str:
        """Run the crawl, with the storage of the runner opened in the event loop of the crawl.

        Returns:
            str: The crawl summary.

        Notes:
            - With `market_history`, a catalogue crawl is followed by the Synergy history and its derivations.
            - Once a crawl feeding the provider metrics is over (`METRIC_SOURCES`), the metrics are computed again,
              with their history, so that the Rise drivers never read stale measures. A failure there is logged and
              does not fail the crawl.
        """
        self.logger.debug("Opening the storage of the crawl %s.", self.runner.storage.url)
        async with self.runner.storage:
            summary = await self._run_source()
            if self.source in self.METRIC_SOURCES and not self.market_history:
                try:
                    await self._refresh_metrics()
                except StorageError as e:
                    self.logger.error("The provider metrics cannot be computed again after the crawl: %s", e)
            else:
                self.logger.debug("No provider metric to compute again after the %s crawl.", self.source.value)
            return summary

    ############################
    # Publicly Exposed Methods #
    ############################

    def request_stop(self) -> None:
        """Ask a companies crawl to end gracefully (the facts read are kept, the next run resumes)."""
        self.logger.info("Stop of the crawl requested.")
        self.stop_event.set()

    def run(self) -> None:
        """Run the crawl in its own event loop, then emit its outcome."""
        match self.source:
            case CrawlSource.MARKETS:
                self.logger.info("Crawl scope: %d markets sources picked.", len(self.feeds))
                scope = ", ".join(feed.value for feed in self.feeds) or "every markets source"
            case CrawlSource.COMPANIES:
                self.logger.info("Crawl scope: %d companies sources picked.", len(self.company_feeds))
                scope = ", ".join(feed.value for feed in self.company_feeds) or "every companies source"
            case _ if self.provider:
                self.logger.info("Crawl scope: the provider %s.", self.provider.value)
                scope = self.provider.value
            case _ if self.providers is not None:
                self.logger.info("Crawl scope: %d providers picked.", len(self.providers))
                scope = ", ".join(provider.value for provider in self.providers)
            case _:
                self.logger.info("Crawl scope: %s.", self.country.value if self.country else "every provider")
                scope = self.country.value if self.country else "all"
        target = f"{scope} ({self.source.value}{', market history' if self.market_history else ''})"
        self.logger.info("Background crawl of %s started.", target)
        try:
            summary = asyncio.run(self._crawl())
        except (CrawlerError, CuratedError, CompaniesAnalyticsError, StorageError) as e:
            self.logger.error("Background crawl of %s failed: %s", target, e)
            self.failed.emit(str(e))
        except Exception as e:
            self.logger.exception("Background crawl of %s failed unexpectedly.", target)
            self.failed.emit(f"Unexpected error: {e!r}")
        else:
            self.logger.info("Background crawl of %s over: %s.", target, summary)
            self.succeeded.emit(summary)
        finally:
            self.stopped.emit()
