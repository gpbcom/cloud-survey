from __future__ import annotations

# Standard Library Imports.
import asyncio
import re
import shutil
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime, time
from logging import Logger, getLogger
from operator import itemgetter
from typing import ClassVar, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin

from analytics.archive.exception import ArchiveError

# First Party Imports.
from analytics.archive.files import ArchiveFiles
from analytics.archive.workers.aws_file_stager import AwsFileStager, init_worker, stage_share
from crawler.archive.archived_sources.crawler import ArchivedSourceCrawler
from crawler.archive.aws_prices.crawler import AwsArchivePriceCrawler
from crawler.archive.common_crawl.crawler import CommonCrawlPriceCrawler
from crawler.archive.wayback_prices.crawler import WaybackPriceCrawler
from crawler.cloud.base import BaseCloudCrawler
from crawler.exception import CrawlerError
from crawler.factory import CrawlerFactory
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveKind, ArchiveMatch, ArchiveName, ArchiveParser
from models.archive.survey.offer_version import OfferVersion
from models.archive.survey.offer_versions import OfferVersions
from models.archive.workers.aws_file_job import AwsFileJob
from models.archive.workers.aws_file_share import AwsFileShare
from models.cloud.enums import CloudProvider, PriceFactKind, PriceSourceKind, PriceSourceStatus
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.stored.price_source import PriceSource
from storage.storage import Storage


class ArchiveBackfillRun:
    """Read the archived past prices into the price history, as far back as the archives go, skipping what is read.

    Attributes:
        BACKFILL_KINDS (ClassVar[List[str]]): The source kinds of the backfilled rows.
        BATCH (ClassVar[int]): The prices staged at once.
        PENDING_LIMIT (ClassVar[int]): The most prices held in memory before every pending batch is staged (a target of
            many small snapshots, e.g. the pages of the Azure price API, would otherwise hold them all).
        GIGABYTE (ClassVar[int]): The bytes of a gigabyte, for the free disk space.
        LAST (ClassVar[List[CloudProvider]]): The providers whose captures are read after every other provider's: AWS,
            whose own price list archive is read at the same time (`PriceHistoryRun`), so that the two never wait for
            the advisory lock of its history (each merge into its ten million rows takes minutes).
        URL_TEMPLATE (ClassVar[str]): The CSV file of an offer, version and region (its source key).
        FILE_KEY (ClassVar[re.Pattern[str]]): The offer, version and region of an AWS price file, read from its URL.
        storage (Storage): The open storage.
        files (ArchiveFiles): The archive configuration and survey.
        logger (Logger): The run logger.

    Notes:
        - AWS: the offers and regions of `aws_backfill_*` in `conf/prices/archive.yaml` (every offer of the survey,
          the key offers first, and every region of each version when they are empty), every version or one per
          `aws_backfill_step_months`, the oldest first, from the version list of the survey
          (`CRAWLER_TARGET=aws-versions`). Each region file of a version is a dated snapshot merged into the history
          (`ServicePriceRepository.backfill`): only the changes are stored, as closed rows ending where the live
          crawls start.
        - Nothing is read twice: a file recorded as a price source is skipped, and so is a version whose region
          index is (read whole). A snapshot read between two already merged changes the history only up to the
          next one (`until`), so a shorter step fills the months in between without breaking the series.
        - Internet Archive: the exact `page` targets of every provider the survey found captured, and the pages
          listed under its captured `page` prefixes, every capture whose content changed (at most one a day) or one
          per `wayback_step_months`. Each target is read and merged before the next one, each page and capture day
          a snapshot.
        - Archived price sources (`sources`): the `source` targets the survey found captured in the Internet
          Archive, each capture replayed through the provider's live crawler (`ArchivedSourceCrawler`), so the
          prices have the live keys. Each capture is a snapshot of its target and day, merged whole (its delisted
          rows ended) only when it is a complete capture of the live crawler's own request of a target flagged
          `whole`. AWS has its own archive and is never replayed (its crawler streams its price files itself).
        - Common Crawl (`common_crawl`): the `page` and `source` targets of the Common Crawl providers the survey
          found captured there, read as above (`CommonCrawlPriceCrawler`).
        - A snapshot is merged, and its captures recorded as read, as soon as the crawler settles it (a `settled`
          item after its last price), so an interrupted run loses only the snapshots still being read. A snapshot
          settled before an older one of its service bounds it (`until`), as one merged by an earlier run does. The
          snapshots never settled (a failed capture, Common Crawl) are merged when the target ends, oldest first.
        - The run stops before the next version or target when the disk of the database has less than
          `min_free_disk_gb` free (`disk_path`): run it again once space is freed, it resumes.
    """

    BACKFILL_KINDS: ClassVar[List[str]] = [
        PriceSourceKind.LIST_VERSION.value,
        PriceSourceKind.WAYBACK.value,
        PriceSourceKind.DATASET.value,
        PriceSourceKind.ARCHIVED_SOURCE.value,
        PriceSourceKind.COMMONCRAWL.value,
    ]
    BATCH: ClassVar[int] = 5000
    PENDING_LIMIT: ClassVar[int] = 20000
    GIGABYTE: ClassVar[int] = 1024**3
    LAST: ClassVar[List[CloudProvider]] = [CloudProvider.AWS]
    URL_TEMPLATE: ClassVar[str] = (
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{offer}/{version}/{region}/index.csv"
    )
    FILE_KEY: ClassVar[re.Pattern[str]] = re.compile(r"/aws/([^/]+)/(\d+)/([^/]+)/index\.csv$")

    def __init__(self, storage: Storage, files: Optional[ArchiveFiles] = None, logger: Optional[Logger] = None) -> None:
        """Initialize the run.

        Args:
            storage (Storage): The open storage.
            files (Optional[ArchiveFiles]): The archive configuration and survey, the shipped ones by default.
            logger (Optional[Logger]): The run logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.files = files if files else ArchiveFiles()

    ############################
    # Internal Helpers Methods #
    ############################

    def _disk_full(self, config: ArchiveConfig) -> bool:
        """Tell whether the disk of the database has less free space than the backfill keeps.

        Args:
            config (ArchiveConfig): The configuration (`disk_path`, `min_free_disk_gb`).

        Returns:
            bool: Whether the backfill must stop.
        """
        free = shutil.disk_usage(config.disk_path).free / self.GIGABYTE
        if free < config.min_free_disk_gb:
            self.logger.warning(
                "Only %.1f GB free on %s (the backfill keeps %d GB): stopped, run it again once space is freed.",
                free,
                config.disk_path,
                config.min_free_disk_gb,
            )
            return True
        self.logger.debug("%.1f GB free on %s.", free, config.disk_path)
        return False

    def _ordered(self, providers: List[CloudProvider]) -> List[CloudProvider]:
        """Put the providers read last (`LAST`) at the end, the others keeping their order.

        Args:
            providers (List[CloudProvider]): The providers, in the survey's order.

        Returns:
            List[CloudProvider]: The same providers, those of `LAST` at the end.
        """
        ordered = [provider for provider in providers if provider not in self.LAST]
        ordered += [provider for provider in self.LAST if provider in providers]
        self.logger.debug("Providers read in order, %s last.", ", ".join(p.value for p in self.LAST))
        return ordered

    def _steps(self, history: List[OfferVersion], months: int, before: datetime) -> List[OfferVersion]:
        """Pick the versions read before the live crawls: every one, or the first of each step of months.

        Args:
            history (List[OfferVersion]): Every version, the oldest first.
            months (int): The months of a step, 0 for every version.
            before (datetime): When the live crawls started.

        Returns:
            List[OfferVersion]: The versions read, the oldest first.
        """
        kept = [version for version in history if version.begins < before.date()]
        if not kept or months == 0:
            return kept
        origin = kept[0].begins.year * 12 + kept[0].begins.month
        picked: Dict[int, OfferVersion] = {}
        for version in kept:
            step = (version.begins.year * 12 + version.begins.month - origin) // months
            picked.setdefault(step, version)
        return [picked[step] for step in sorted(picked)]

    def _offers(self, config: ArchiveConfig, surveyed: List[str]) -> List[str]:
        """List the AWS offers read, in order.

        Args:
            config (ArchiveConfig): The configuration.
            surveyed (List[str]): The offers of the survey.

        Returns:
            List[str]: The configured offers, or every surveyed offer, the key offers first (or them only, with
                `aws_backfill_key_offers_only`).
        """
        if config.aws_backfill_offers:
            return list(config.aws_backfill_offers)
        keys = [offer for offer in config.aws_key_offers if offer in surveyed]
        if config.aws_backfill_key_offers_only:
            self.logger.debug("Only the %d key AWS offers are backfilled.", len(keys))
            return keys
        return keys + sorted(offer for offer in surveyed if offer not in keys)

    def _merged_versions(self, done: Dict[str, int]) -> Dict[Tuple[str, str], List[str]]:
        """List, by offer and region, the versions of the AWS files already read that gave prices.

        Args:
            done (Dict[str, int]): The AWS price sources read, with the prices each gave.

        Returns:
            Dict[Tuple[str, str], List[str]]: The version identifiers, by offer and region.
        """
        merged: Dict[Tuple[str, str], List[str]] = {}
        for key, rows in done.items():
            found = self.FILE_KEY.search(key)
            if found and rows:
                merged.setdefault((found.group(1), found.group(3)), []).append(found.group(2))
        return merged

    def _bound(self, begins: Dict[str, date], versions: List[str], day: date) -> Optional[datetime]:
        """Find the start of the next version already merged after a day.

        Args:
            begins (Dict[str, date]): The start of each version of the offer.
            versions (List[str]): The versions of the offer and region already merged.
            day (date): The start of the version read.

        Returns:
            Optional[datetime]: The earliest later start, `None` when none is merged.
        """
        later = [begins[version] for version in versions if version in begins and begins[version] > day]
        return datetime.combine(min(later), time.min, tzinfo=UTC) if later else None

    def _pages(self, provider: CloudProvider, config: ArchiveConfig) -> List[ArchiveTarget]:
        """List the pricing pages of a provider with captures.

        Args:
            provider (CloudProvider): The provider.
            config (ArchiveConfig): The configuration.

        Returns:
            List[ArchiveTarget]: Its `page` targets the survey found captured (exact ones, and prefixes whose pages
                are listed), and its exact targets read by a parser of their own (their captures are listed by the
                crawler).

        Notes:
            A target is matched to its survey row by its URL, match and filter: a target changed since the survey
            is skipped until it is surveyed again, with a warning naming it.
        """
        rows = self.files.survey().of(provider)
        surveyed = {(row.url, row.match, row.contains) for row in rows}
        captured = {(row.url, row.match, row.contains) for row in rows if row.captures}
        unsurveyed = [
            target.key()
            for target in config.providers.get(provider, [])
            if target.kind is ArchiveKind.PAGE and (target.url, target.match, target.contains) not in surveyed
        ]
        if unsurveyed:
            self.logger.warning(
                "%s pages configured but never surveyed, skipped (survey them: CRAWLER_SOURCE=price-history-survey "
                "CRAWLER_TARGET=missing): %s.",
                provider.value,
                ", ".join(unsurveyed),
            )
        return [
            target
            for target in config.providers.get(provider, [])
            if (target.match is ArchiveMatch.EXACT and target.parser is not ArchiveParser.PAGE)
            or (target.kind is ArchiveKind.PAGE and (target.url, target.match, target.contains) in captured)
        ]

    def _until(
        self, snapshot: Tuple[str, str], bound: Optional[date], merged: Dict[str, List[str]]
    ) -> Optional[datetime]:
        """Find where a snapshot stops changing the history.

        Args:
            snapshot (Tuple[str, str]): Its service and day (ISO).
            bound (Optional[date]): The day of the next capture of its page merged by an earlier run.
            merged (Dict[str, List[str]]): The days (ISO) of each service merged by this run.

        Returns:
            Optional[datetime]: The first of its bound and the next day of its service merged by this run, `None`
                when there is neither.
        """
        later = [day for day in merged.get(snapshot[0], []) if day > snapshot[1]]
        if bound is not None:
            later.append(bound.isoformat())
        if not later:
            return None
        self.logger.debug("The snapshot of %s on %s is bounded by %s.", snapshot[0], snapshot[1], min(later))
        return datetime.combine(date.fromisoformat(min(later)), time.min, tzinfo=UTC)

    def _live(self, provider: CloudProvider, config: ArchiveConfig) -> Optional[BaseCloudCrawler]:
        """Build the live crawler of a provider in price mode, whose readers replay its archived sources.

        Args:
            provider (CloudProvider): The provider.
            config (ArchiveConfig): The configuration (the wait between requests).

        Returns:
            Optional[BaseCloudCrawler]: The crawler, never run, `None` for AWS or a provider without crawler.
        """
        if provider is CloudProvider.AWS:
            self.logger.warning("AWS sources are never replayed: the AWS Price List archive holds them.")
            return None
        try:
            live = CrawlerFactory(logger=self.logger).get(provider)
        except CrawlerError as e:
            self.logger.warning("No live crawler of %s to replay its sources: %s", provider.value, e)
            return None
        live.use_prices(provider, {}, config.request_delay_ms / 1000)
        self.logger.debug("Live %s crawler ready to replay its archived sources.", provider.value)
        return live

    def _archived(self, provider: CloudProvider, config: ArchiveConfig, archive: ArchiveName) -> List[ArchiveTarget]:
        """List the targets of a provider an archive holds and the backfill reads.

        Args:
            provider (CloudProvider): The provider.
            config (ArchiveConfig): The configuration.
            archive (ArchiveName): The archive.

        Returns:
            List[ArchiveTarget]: Its `source` targets the Internet Archive survey found captured, or its `page` and
                `source` targets the Common Crawl survey found captured.
        """
        kinds = (ArchiveKind.SOURCE,) if archive is ArchiveName.WAYBACK else (ArchiveKind.SOURCE, ArchiveKind.PAGE)
        captured = {
            (row.url, row.match, row.contains, row.kind)
            for row in self.files.survey().of(provider, archive)
            if row.captures
        }
        targets = [
            target
            for target in config.providers.get(provider, [])
            if target.kind in kinds and (target.url, target.match, target.contains, target.kind) in captured
        ]
        self.logger.debug("%d %s targets of %s to read.", len(targets), archive.value, provider.value)
        return targets

    async def _done(self, provider: CloudProvider, prefix: str) -> Dict[str, int]:
        """List the price sources of a provider already read under a URL prefix.

        Args:
            provider (CloudProvider): The provider.
            prefix (str): The prefix of their URLs.

        Returns:
            Dict[str, int]: The sources, with the prices each gave.
        """
        sources = await self.storage.price_sources.versions(provider.value)
        return {key: source.rows for key, source in sources.items() if key.startswith(prefix)}

    async def _stage_pending(
        self, runs: Dict[Tuple[str, str], str], batches: Dict[Tuple[str, str], List[ServicePrice]]
    ) -> None:
        """Stage every pending batch, so that the prices of many small snapshots are not held in memory.

        Args:
            runs (Dict[Tuple[str, str], str]): The run of each snapshot.
            batches (Dict[Tuple[str, str], List[ServicePrice]]): The prices of each snapshot not staged yet, emptied.

        Raises:
            StorageError: If the prices cannot be staged.

        Notes:
            Staging only writes the prices under their snapshot's run: the snapshots are merged into the history after
            the whole target, as before.
        """
        pending = sum(len(batch) for batch in batches.values())
        for snapshot, batch in batches.items():
            await self.storage.prices.stage(runs[snapshot], batch)
        batches.clear()
        self.logger.info("%d pending prices of %d snapshots staged.", pending, len(runs))

    async def _merge(
        self,
        provider: CloudProvider,
        crawler: WaybackPriceCrawler,
        snapshot: Tuple[str, str],
        run: str,
        live: datetime,
        merged: Dict[str, List[str]],
        whole: bool,
    ) -> Tuple[int, int]:
        """Merge a staged snapshot into the history.

        Args:
            provider (CloudProvider): The provider.
            crawler (WaybackPriceCrawler): The crawler that read it (its bounds).
            snapshot (Tuple[str, str]): Its service and day (ISO).
            run (str): The run its prices are staged under.
            live (datetime): Where the live crawls start.
            merged (Dict[str, List[str]]): The days (ISO) of each service merged by this run (completed with its own).
            whole (bool): Whether it lists every price of its services and regions.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            StorageError: If the history cannot be written.
        """
        service, day = snapshot
        if day in merged.get(service, []):
            self.logger.warning(
                "Prices of %s on %s came after its snapshot was merged: merged without ending the others.", service, day
            )
            whole = False
        moment = datetime.combine(date.fromisoformat(day), time.min, tzinfo=UTC)
        until = self._until(snapshot, crawler.bounds.get(snapshot), merged)
        self.logger.debug(
            "Merging the %s snapshot of %s on %s (run %s, %s, until %s).",
            provider.value,
            service,
            day,
            run,
            "whole" if whole else "partial",
            until.date() if until else "the live crawls",
        )
        result = await self.storage.prices.backfill(
            run, provider.value, moment, self.BACKFILL_KINDS, live, whole=whole, until=until
        )
        merged.setdefault(service, []).append(day)
        self.logger.debug(
            "Snapshot of %s on %s merged: %d rows ended, %d inserted.", service, day, result[0], result[1]
        )
        return result

    async def _checkpoint(
        self,
        provider: CloudProvider,
        crawler: WaybackPriceCrawler,
        snapshot: Tuple[str, str],
        runs: Dict[Tuple[str, str], str],
        batches: Dict[Tuple[str, str], List[ServicePrice]],
        live: datetime,
        merged: Dict[str, List[str]],
        whole: bool,
        done: Dict[str, int],
    ) -> Tuple[int, int]:
        """Merge a settled snapshot at once, and record its captures as read, so that a later run skips them.

        Args:
            provider (CloudProvider): The provider.
            crawler (WaybackPriceCrawler): The crawler that settled it (its captures read).
            snapshot (Tuple[str, str]): Its service and day (ISO).
            runs (Dict[Tuple[str, str], str]): The run of each snapshot not merged yet (its own removed).
            batches (Dict[Tuple[str, str], List[ServicePrice]]): The prices of each snapshot not staged yet (its own
                removed).
            live (datetime): Where the live crawls start.
            merged (Dict[str, List[str]]): The days (ISO) of each service merged by this run (completed with its own).
            whole (bool): Whether it lists every price of its services and regions.
            done (Dict[str, int]): The captures already read, with the prices each gave (completed with its own).

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted (none for a snapshot without prices).

        Raises:
            StorageError: If the prices cannot be staged or merged, or the captures recorded.
        """
        result = (0, 0)
        self.logger.debug("The %s snapshot of %s on %s settled.", provider.value, snapshot[0], snapshot[1])
        if snapshot in runs:
            batch = batches.pop(snapshot, [])
            if batch:
                self.logger.debug("Staging the %d last prices of %s on %s.", len(batch), snapshot[0], snapshot[1])
                await self.storage.prices.stage(runs[snapshot], batch)
            result = await self._merge(provider, crawler, snapshot, runs.pop(snapshot), live, merged, whole)
        else:
            self.logger.debug("The snapshot of %s on %s gave no price: only its captures are recorded.", *snapshot)
        keys = [key for key in crawler.snapshot_sources.pop(snapshot, []) if key in crawler.price_reads]
        if not keys:
            self.logger.warning("No capture of %s on %s is recorded: a later run reads it again.", *snapshot)
        if keys:
            await self.storage.price_sources.upsert([crawler.price_reads[key] for key in keys])
            done.update({key: crawler.price_reads[key].rows for key in keys})
        self.logger.debug(
            "Snapshot of %s on %s merged as it settled: %d rows ended, %d inserted, %d captures recorded.",
            snapshot[0],
            snapshot[1],
            result[0],
            result[1],
            len(keys),
        )
        return result

    async def _wayback_target(
        self, provider: CloudProvider, target: ArchiveTarget, config: ArchiveConfig, done: Dict[str, int]
    ) -> Tuple[int, int]:
        """Read the captures of one target, merging each page and capture day into the history as it settles.

        Args:
            provider (CloudProvider): The provider.
            target (ArchiveTarget): Its page, or its prefix of pages.
            config (ArchiveConfig): The configuration.
            done (Dict[str, int]): The captures already read, with the prices each gave (completed with this one's).

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            StorageError: If the storage cannot be read or written.

        Notes:
            With an `until`, the archived rows of its service, or of every page a prefix lists (their services under
            both names, see `WaybackPriceCrawler.listed_services`), still open on that day end then, those of the
            pages read by an earlier run included.
        """
        crawler = WaybackPriceCrawler(provider, [target], config, done)
        runs: Dict[Tuple[str, str], str] = {}
        batches: Dict[Tuple[str, str], List[ServicePrice]] = {}
        merged: Dict[str, List[str]] = {}
        live = await self.storage.prices.live_start(provider.value, self.BACKFILL_KINDS) or datetime.now(UTC)
        ended = inserted = 0
        async for item in crawler.stream():
            if item.get(crawler.PRICE_KIND_KEY) == PriceFactKind.SETTLED.value:
                snapshot = (str(item.get(crawler.SETTLED_SERVICE_KEY)), str(item.get(crawler.SETTLED_DAY_KEY)))
                done_now = await self._checkpoint(provider, crawler, snapshot, runs, batches, live, merged, True, done)
                ended, inserted = ended + done_now[0], inserted + done_now[1]
                continue
            fact = item.get(crawler.PRICE_MODEL_KEY)
            if not isinstance(fact, ServicePrice) or fact.captured is None:
                continue
            snapshot = (fact.service, fact.captured.isoformat())
            runs.setdefault(snapshot, f"wayback-{uuid.uuid4().hex[:12]}")
            batches.setdefault(snapshot, []).append(fact)
            if len(batches[snapshot]) >= self.BATCH:
                await self.storage.prices.stage(runs[snapshot], batches.pop(snapshot))
            if sum(len(batch) for batch in batches.values()) >= self.PENDING_LIMIT:
                await self._stage_pending(runs, batches)
        for snapshot, batch in batches.items():
            await self.storage.prices.stage(runs[snapshot], batch)
        if runs:
            self.logger.info("%d %s snapshots never settled are merged as the target ends.", len(runs), provider.value)
        for snapshot in sorted(runs, key=itemgetter(1, 0)):
            done_now = await self._merge(provider, crawler, snapshot, runs[snapshot], live, merged, True)
            ended, inserted = ended + done_now[0], inserted + done_now[1]
        if target.until is not None:
            last = datetime.combine(target.until, time.min, tzinfo=UTC)
            services = {service for service, _ in runs} | crawler.listed_services | {target.service or target.url}
            for service in sorted(services):
                ended += await self.storage.prices.end_backfill(
                    provider.value, PriceSourceKind.WAYBACK.value, service, last
                )
        await self.storage.price_sources.upsert(list(crawler.price_reads.values()))
        done.update({key: source.rows for key, source in crawler.price_reads.items()})
        self.logger.info(
            "%s Internet Archive history of %s: %d snapshots merged, %d rows ended, %d inserted.",
            provider.value,
            target.url,
            sum(len(days) for days in merged.values()),
            ended,
            inserted,
        )
        return ended, inserted

    async def _replay_target(
        self, provider: CloudProvider, target: ArchiveTarget, crawler: ArchivedSourceCrawler, done: Dict[str, int]
    ) -> Tuple[int, int]:
        """Read the captures of one target, merging each capture (target and day) into the history as it settles.

        Args:
            provider (CloudProvider): The provider.
            target (ArchiveTarget): The target read.
            crawler (ArchivedSourceCrawler): The crawler reading its captures (Internet Archive or Common Crawl).
            done (Dict[str, int]): The captures already read, with the prices each gave (completed with this one's).

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            StorageError: If the storage cannot be read or written.
        """
        runs: Dict[Tuple[str, str], str] = {}
        batches: Dict[Tuple[str, str], List[ServicePrice]] = {}
        replayed: Set[Tuple[str, str]] = set()
        merged: Dict[str, List[str]] = {}
        live = await self.storage.prices.live_start(provider.value, self.BACKFILL_KINDS) or datetime.now(UTC)
        ended = inserted = 0
        async for item in crawler.stream():
            if item.get(crawler.PRICE_KIND_KEY) == PriceFactKind.SETTLED.value:
                snapshot = (str(item.get(crawler.SETTLED_SERVICE_KEY)), str(item.get(crawler.SETTLED_DAY_KEY)))
                whole = snapshot in crawler.whole if snapshot in replayed else True
                done_now = await self._checkpoint(provider, crawler, snapshot, runs, batches, live, merged, whole, done)
                ended, inserted = ended + done_now[0], inserted + done_now[1]
                continue
            fact = item.get(crawler.PRICE_MODEL_KEY)
            if not isinstance(fact, ServicePrice) or fact.captured is None:
                continue
            snapshot = crawler.snapshots.get(fact.source_url, (fact.service, fact.captured.isoformat()))
            if fact.source_kind is PriceSourceKind.ARCHIVED_SOURCE:
                replayed.add(snapshot)
            runs.setdefault(snapshot, f"{crawler.name}-{uuid.uuid4().hex[:12]}")
            batches.setdefault(snapshot, []).append(fact)
            if len(batches[snapshot]) >= self.BATCH:
                await self.storage.prices.stage(runs[snapshot], batches.pop(snapshot))
            if sum(len(batch) for batch in batches.values()) >= self.PENDING_LIMIT:
                await self._stage_pending(runs, batches)
        for snapshot, batch in batches.items():
            await self.storage.prices.stage(runs[snapshot], batch)
        if runs:
            self.logger.info("%d %s snapshots never settled are merged as the target ends.", len(runs), provider.value)
        for snapshot in sorted(runs, key=itemgetter(1, 0)):
            whole = snapshot in crawler.whole if snapshot in replayed else True
            done_now = await self._merge(provider, crawler, snapshot, runs[snapshot], live, merged, whole)
            ended, inserted = ended + done_now[0], inserted + done_now[1]
        if target.until is not None and target.kind is ArchiveKind.PAGE:
            last = datetime.combine(target.until, time.min, tzinfo=UTC)
            for service in sorted({service for service, _ in runs} | {target.service or target.url}):
                ended += await self.storage.prices.end_backfill(
                    provider.value, crawler.SOURCE_KIND.value, service, last
                )
        await self.storage.price_sources.upsert(list(crawler.price_reads.values()))
        done.update({key: source.rows for key, source in crawler.price_reads.items()})
        self.logger.info(
            "%s %s history of %s: %d snapshots merged (%d complete source captures), %d rows ended, %d inserted.",
            provider.value,
            crawler.name,
            target.url,
            sum(len(days) for days in merged.values()),
            len(crawler.whole),
            ended,
            inserted,
        )
        return ended, inserted

    async def _stage_version(
        self,
        offer: str,
        version: OfferVersion,
        regions: List[str],
        done: Dict[str, int],
        config: ArchiveConfig,
        pool: Optional[ProcessPoolExecutor],
    ) -> List[AwsFileShare]:
        """Read the region files of a version and stage their prices, shared out among the workers.

        Args:
            offer (str): The offer.
            version (OfferVersion): The version.
            regions (List[str]): The regions to read, every region of the version when empty.
            done (Dict[str, int]): The AWS price sources read, with the prices each gave (skipped).
            config (ArchiveConfig): The configuration (`aws_workers` and the AWS pace).
            pool (Optional[ProcessPoolExecutor]): The worker processes, `None` to read in this process.

        Returns:
            List[AwsFileShare]: What each share staged, or why it stopped.
        """
        prefix = f"/{offer}/{version.version}/"
        jobs = [
            AwsFileJob(
                offer=offer,
                version=version,
                regions=regions,
                share=share,
                shares=config.aws_workers,
                done={key: rows for key, rows in done.items() if prefix in key},
                delay_s=config.aws_request_delay_ms / 1000,
                files_at_once=config.aws_files_at_once,
                batch=self.BATCH,
                storage=self.storage.settings,
            )
            for share in range(config.aws_workers)
        ]
        if pool is None:
            return [await AwsFileStager(job, self.logger).run(self.storage) for job in jobs]
        loop = asyncio.get_running_loop()
        return list(await asyncio.gather(*(loop.run_in_executor(pool, stage_share, job) for job in jobs)))

    async def _discard(self, shares: List[AwsFileShare]) -> None:
        """Remove the staged prices of some shares never merged.

        Args:
            shares (List[AwsFileShare]): The shares.

        Raises:
            StorageError: If the staging table cannot be written.
        """
        runs = [run for share in shares for run in share.runs.values()]
        for run in runs:
            await self.storage.prices.discard(run)
        self.logger.info("%d staged AWS files discarded.", len(runs))

    async def _merge_version(
        self,
        offer: str,
        version: OfferVersion,
        regions: List[str],
        shares: List[AwsFileShare],
        live: datetime,
        done: Dict[str, int],
        merged: Dict[Tuple[str, str], List[str]],
        begins: Dict[str, date],
        config: ArchiveConfig,
        index: str,
    ) -> Tuple[int, int]:
        """Merge each staged region file of a version into the history, then record the files read.

        Args:
            offer (str): The offer.
            version (OfferVersion): The version.
            regions (List[str]): The regions read, every region of the version when empty.
            shares (List[AwsFileShare]): What each share staged.
            live (datetime): When the live crawls started.
            done (Dict[str, int]): The AWS price sources read (completed with this version's).
            merged (Dict[Tuple[str, str], List[str]]): The versions merged by offer and region (completed with this
                version's).
            begins (Dict[str, date]): The start of each version of the offer.
            config (ArchiveConfig): The configuration (`aws_workers`).
            index (str): The region index of the version, recorded once every region is read whole.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            ArchiveError: If a share of the version stopped (its staged prices are discarded).
            StorageError: If the storage cannot be read or written.
        """
        runs = {source: run for share in shares for source, run in share.runs.items()}
        errors = [share.error for share in shares if share.error]
        if errors:
            await self._discard(shares)
            self.logger.error("AWS %s %s stopped: %s", offer, version.begins, "; ".join(errors))
            raise ArchiveError(f"AWS {offer} {version.begins} stopped: {'; '.join(errors)}")
        staged = sum(share.staged for share in shares)
        failures = sorted(failure for share in shares for failure in share.failures)
        reads = [read for share in shares for read in share.reads]
        if config.aws_workers > 1 and not regions and not failures:
            reads.append(
                PriceSource(
                    provider=CloudProvider.AWS,
                    source_key=index,
                    version=version.version,
                    rows=staged,
                    status=PriceSourceStatus.FETCHED,
                )
            )
            self.logger.info("The AWS %s version %s is read whole.", offer, version.version)
        day = datetime.combine(version.begins, time.min, tzinfo=UTC)
        ended = inserted = 0
        for source in sorted(runs):
            found = self.FILE_KEY.search(source)
            region = found.group(3) if found else ""
            until = self._bound(begins, merged.get((offer, region), []), version.begins)
            done_now = await self.storage.prices.backfill(
                runs[source], CloudProvider.AWS.value, day, self.BACKFILL_KINDS, live, until=until
            )
            ended, inserted = ended + done_now[0], inserted + done_now[1]
        await self.storage.price_sources.upsert(reads)
        done.update({read.source_key: read.rows for read in reads})
        for key, versions in self._merged_versions({read.source_key: read.rows for read in reads}).items():
            merged.setdefault(key, []).extend(versions)
        if failures:
            self.logger.error("%d AWS %s files of %s failed.", len(failures), offer, version.begins)
        self.logger.info(
            "AWS %s %s merged: %d prices read over %d files, %d rows ended, %d inserted.",
            offer,
            version.begins,
            staged,
            len(runs),
            ended,
            inserted,
        )
        return ended, inserted

    async def _offers_read(
        self,
        config: ArchiveConfig,
        offers: Dict[str, OfferVersions],
        start: datetime,
        done: Dict[str, int],
        merged: Dict[Tuple[str, str], List[str]],
        pool: Optional[ProcessPoolExecutor],
    ) -> Tuple[int, int]:
        """Read the versions of the AWS offers not read yet, the oldest first, offer by offer.

        Args:
            config (ArchiveConfig): The configuration.
            offers (Dict[str, OfferVersions]): The versions of each surveyed offer.
            start (datetime): When the live crawls started.
            done (Dict[str, int]): The AWS price sources read (completed as the versions are read).
            merged (Dict[Tuple[str, str], List[str]]): The versions merged by offer and region (completed too).
            pool (Optional[ProcessPoolExecutor]): The worker processes, `None` to read in this process.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            ArchiveError: If a version stopped.
            StorageError: If the storage cannot be read or written.

        Notes:
            The next version of an offer is staged while the current one is merged: the merges stay one at a time
            and in order (each bounded by the versions merged before it), the staging never touches the history. A
            version staged but never merged (an error, the disk full) is discarded.
        """
        ended = inserted = 0
        for offer in self._offers(config, sorted(offers)):
            found = offers.get(offer)
            if found is None or not found.history:
                self.logger.warning("No version list of the AWS offer %s: run the aws-versions survey first.", offer)
                continue
            versions = self._steps(found.history, config.aws_backfill_step_months, start)
            if not versions:
                self.logger.warning("No AWS %s version before the live crawls.", offer)
                continue
            self.logger.info("Backfilling AWS %s: %d versions from %s.", offer, len(versions), versions[0].begins)
            begins = {item.version: item.begins for item in found.history}
            queue: List[Tuple[OfferVersion, List[str], str, asyncio.Task[List[AwsFileShare]]]] = []
            full = False
            try:
                for version in versions:
                    index = urljoin(
                        AwsArchivePriceCrawler.PRICE_HOST,
                        AwsArchivePriceCrawler.REGION_INDEX.format(offer=offer, version=version.version),
                    )
                    regions = config.aws_backfill_regions
                    remaining = [
                        region
                        for region in regions
                        if self.URL_TEMPLATE.format(offer=offer, version=version.version, region=region) not in done
                    ]
                    if index in done or (regions and not remaining):
                        self.logger.debug("AWS %s %s already read.", offer, version.version)
                        continue
                    if self._disk_full(config):
                        full = True
                        break
                    staging = self._stage_version(offer, version, remaining, done, config, pool)
                    queue.append((version, remaining, index, asyncio.create_task(staging)))
                    if len(queue) > 1:
                        current, current_regions, current_index, task = queue.pop(0)
                        done_now = await self._merge_version(
                            offer,
                            current,
                            current_regions,
                            await task,
                            start,
                            done,
                            merged,
                            begins,
                            config,
                            current_index,
                        )
                        ended, inserted = ended + done_now[0], inserted + done_now[1]
                while queue:
                    current, current_regions, current_index, task = queue.pop(0)
                    done_now = await self._merge_version(
                        offer, current, current_regions, await task, start, done, merged, begins, config, current_index
                    )
                    ended, inserted = ended + done_now[0], inserted + done_now[1]
            finally:
                for _, _, _, task in queue:
                    left = await asyncio.gather(task, return_exceptions=True)
                    if isinstance(left[0], list):
                        await self._discard(left[0])
            if full:
                return ended, inserted
        return ended, inserted

    ############################
    # Publicly Exposed Methods #
    ############################

    async def aws(self) -> Tuple[int, int]:
        """Backfill the AWS offers and regions not read yet from the AWS Price List archive.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read.
            StorageError: If the storage cannot be read or written.
        """
        config = self.files.config()
        offers = {row.offer: row for row in self.files.survey().offers}
        live = await self.storage.prices.live_start(CloudProvider.AWS.value, self.BACKFILL_KINDS)
        start = live if live else datetime.now(UTC)
        done = await self._done(CloudProvider.AWS, AwsArchivePriceCrawler.PRICE_HOST)
        merged = self._merged_versions(done)
        self.logger.info("%d AWS price files already read.", len(done))
        ended = inserted = 0
        pool = (
            ProcessPoolExecutor(max_workers=config.aws_workers, initializer=init_worker)
            if config.aws_workers > 1
            else None
        )
        try:
            ended, inserted = await self._offers_read(config, offers, start, done, merged, pool)
        finally:
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)
        self.logger.info("AWS backfill over: %d rows ended, %d inserted.", ended, inserted)
        return ended, inserted

    async def wayback(self, providers: Optional[List[CloudProvider]] = None) -> Tuple[int, int]:
        """Backfill the providers' pricing pages from their Internet Archive captures not read yet.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every surveyed one by default.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read.
            StorageError: If the storage cannot be read or written.
        """
        config = self.files.config()
        ended = inserted = 0
        for provider in self._ordered(providers or self.files.survey().providers()):
            pages = self._pages(provider, config)
            if not pages:
                self.logger.debug("No captured pricing page of %s.", provider.value)
                continue
            done = await self._done(provider, WaybackPriceCrawler.catalogue_url)
            self.logger.info("%s: %d targets, %d captures already read.", provider.value, len(pages), len(done))
            for target in pages:
                if self._disk_full(config):
                    return ended, inserted
                done_now = await self._wayback_target(provider, target, config, done)
                ended, inserted = ended + done_now[0], inserted + done_now[1]
        self.logger.info("Internet Archive backfill over: %d rows ended, %d inserted.", ended, inserted)
        return ended, inserted

    async def sources(self, providers: Optional[List[CloudProvider]] = None) -> Tuple[int, int]:
        """Backfill the providers' live price sources from their Internet Archive captures not read yet.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every surveyed one by default.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read.
            StorageError: If the storage cannot be read or written.
        """
        config = self.files.config()
        ended = inserted = 0
        for provider in self._ordered(providers or self.files.survey().providers()):
            targets = self._archived(provider, config, ArchiveName.WAYBACK)
            live = self._live(provider, config) if targets else None
            if live is None:
                self.logger.debug("No archived source of %s to replay.", provider.value)
                continue
            done = await self._done(provider, ArchivedSourceCrawler.catalogue_url)
            self.logger.info(
                "%s: %d archived sources, %d captures already read.", provider.value, len(targets), len(done)
            )
            for target in targets:
                if self._disk_full(config):
                    return ended, inserted
                crawler = ArchivedSourceCrawler(provider, [target], config, live, done)
                done_now = await self._replay_target(provider, target, crawler, done)
                ended, inserted = ended + done_now[0], inserted + done_now[1]
        self.logger.info("Archived sources backfill over: %d rows ended, %d inserted.", ended, inserted)
        return ended, inserted

    async def common_crawl(self, providers: Optional[List[CloudProvider]] = None) -> Tuple[int, int]:
        """Backfill the Common Crawl providers' pricing pages and price sources from their captures not read yet.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every Common Crawl one by default.

        Returns:
            Tuple[int, int]: The archived rows ended, then the rows inserted.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read.
            StorageError: If the storage cannot be read or written.
        """
        config = self.files.config()
        ended = inserted = 0
        for provider in self._ordered(list(config.common_crawl.providers)):
            if providers and provider not in providers:
                continue
            targets = self._archived(provider, config, ArchiveName.COMMON_CRAWL)
            if not targets:
                self.logger.debug("No Common Crawl capture of %s to read.", provider.value)
                continue
            sourced = any(target.kind is ArchiveKind.SOURCE for target in targets)
            live = self._live(provider, config) if sourced else None
            done = await self._done(provider, CommonCrawlPriceCrawler.catalogue_url)
            self.logger.info(
                "%s: %d Common Crawl targets, %d captures already read.", provider.value, len(targets), len(done)
            )
            for target in targets:
                if self._disk_full(config):
                    return ended, inserted
                crawler = CommonCrawlPriceCrawler(provider, [target], config, live, done)
                done_now = await self._replay_target(provider, target, crawler, done)
                ended, inserted = ended + done_now[0], inserted + done_now[1]
        self.logger.info("Common Crawl backfill over: %d rows ended, %d inserted.", ended, inserted)
        return ended, inserted
