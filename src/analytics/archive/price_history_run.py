from __future__ import annotations

# Standard Library Imports.
import asyncio
from logging import Logger, getLogger
from typing import AbstractSet, ClassVar, List, Optional, Tuple

# First Party Imports.
from analytics.archive.backfill_run import ArchiveBackfillRun
from analytics.archive.exception import ArchiveError
from analytics.archive.survey_run import ArchiveSurveyRun
from analytics.pricing.comparison.comparison_fill import ComparisonFill
from analytics.pricing.exception import PricingError
from crawler.exception import CrawlerError
from crawler.runner import CatalogueRunner
from llm.exception import LLMError
from llm.settings_loader import LLMSettingsLoader
from llm.tasks.correspondence.service_matcher import ServiceMatcher
from models.archive.enums import BackfillArchive
from models.archive.history.price_history_fill import PriceHistoryFill
from models.cloud.enums import CloudProvider
from storage.exception import StorageError


class PriceHistoryRun:
    """Fill the price history: survey the archives, read the archived past prices, then match the services.

    The matched services file the concepts the usage profiles are priced from.

    Attributes:
        LANES (ClassVar[List[List[BackfillArchive]]]): The archives read at the same time, one lane per host: the
            archives of a lane are read one after the other, so that a host never gets two backfills at once.
        runner (CatalogueRunner): The crawl runner (its storage is open).
        logger (Logger): The run logger.

    Notes:
        - The survey reads only the targets without a row in `conf/prices/archive-survey.yaml` (as
          `CRAWLER_SOURCE=price-history-survey` with `CRAWLER_TARGET=missing`): the backfill reads the survey.
        - The backfill resumes where it stopped (`ArchiveBackfillRun`): after the first fill, a fill reads only what
          was archived since.
        - The matching files the services still waiting (as `CRAWLER_SOURCE=correspond`): nothing is sent without
          the API key of the model.
        - The lanes of the backfill (the AWS Price List archive, the Internet Archive, Common Crawl) and the
          matching run at the same time, after the survey. Their merges are safe together: a merge holds the
          advisory lock of its provider, the snapshots may come in any order, and a snapshot only delists the rows of
          its own archive (`HistoryMerge`).
        - Each step runs even when another failed: a failure is returned in the outcome, never raised. An
          unexpected error cancels the other lanes.
    """

    LANES: ClassVar[List[List[BackfillArchive]]] = [
        [BackfillArchive.AWS],
        [BackfillArchive.WAYBACK, BackfillArchive.SOURCES],
        [BackfillArchive.COMMON_CRAWL],
    ]

    def __init__(self, runner: CatalogueRunner, logger: Optional[Logger] = None) -> None:
        """Initialize the run.

        Args:
            runner (CatalogueRunner): The crawl runner (its storage is open).
            logger (Optional[Logger]): The run logger.
        """
        self.runner = runner
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _survey(self, providers: Optional[List[CloudProvider]]) -> Optional[str]:
        """Survey the archive targets of the providers not surveyed yet.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every configured one when `None`.

        Returns:
            Optional[str]: Why the survey failed, `None` when it did not.
        """
        try:
            survey = await ArchiveSurveyRun().run(providers, missing=True)
        except (ArchiveError, CrawlerError) as e:
            self.logger.error("The archive survey failed: %s", e)
            return f"The archive survey failed: {e}"
        self.logger.info("Archive survey up to date: %d targets.", len(survey.rows))
        return None

    async def _match(self) -> Tuple[int, bool, Optional[str]]:
        """Match the services waiting with the language model.

        Returns:
            Tuple[int, bool, Optional[str]]: The services matched, whether a model matches them, and why the
                matching failed (`None` when it did not).
        """
        try:
            settings = self.runner.llm_settings or LLMSettingsLoader().load()
            if not ServiceMatcher(self.runner.storage, settings).is_configured():
                self.logger.warning("No language model matches the services: its API key is not set.")
                return 0, False, None
            matched = await self.runner.correspond()
        except (LLMError, StorageError) as e:
            self.logger.error("The service matching failed: %s", e)
            return 0, True, f"The service matching failed: {e}"
        return matched, True, None

    async def _lane(
        self, run: ArchiveBackfillRun, archives: List[BackfillArchive], providers: Optional[List[CloudProvider]]
    ) -> Tuple[int, int, List[str]]:
        """Read some archives one after the other, the next one even when one fails.

        Args:
            run (ArchiveBackfillRun): The backfill.
            archives (List[BackfillArchive]): The archives, in order.
            providers (Optional[List[CloudProvider]]): Only these providers, every one when `None`.

        Returns:
            Tuple[int, int, List[str]]: The rows ended, the rows inserted, and why the archives that failed did.
        """
        ended = inserted = 0
        failures: List[str] = []
        for archive in archives:
            try:
                match archive:
                    case BackfillArchive.AWS:
                        done = await run.aws()
                    case BackfillArchive.WAYBACK:
                        done = await run.wayback(providers)
                    case BackfillArchive.SOURCES:
                        done = await run.sources(providers)
                    case BackfillArchive.COMMON_CRAWL:
                        done = await run.common_crawl(providers)
            except (ArchiveError, CrawlerError, StorageError, PricingError) as e:
                self.logger.error("The %s backfill failed: %s", archive.value, e)
                failures.append(f"The {archive.value} backfill failed: {e}")
                continue
            self.logger.info("%s price history: %d rows ended, %d inserted.", archive.value, *done)
            ended, inserted = ended + done[0], inserted + done[1]
        return ended, inserted, failures

    ############################
    # Publicly Exposed Methods #
    ############################

    async def backfill(
        self, providers: Optional[List[CloudProvider]], archives: AbstractSet[BackfillArchive]
    ) -> PriceHistoryFill:
        """Read the archived past prices of the providers into the price history, a lane per host at once.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every one when `None` or empty.
            archives (AbstractSet[BackfillArchive]): The archives read.

        Returns:
            PriceHistoryFill: The rows ended and inserted, the prices compared, and why the archives that failed did.
        """
        run = ArchiveBackfillRun(self.runner.storage)
        lanes = [[archive for archive in lane if archive in archives] for lane in self.LANES]
        lanes = [lane for lane in lanes if lane]
        self.logger.info(
            "Backfilling %d lanes at once: %s.",
            len(lanes),
            "; ".join(", ".join(a.value for a in lane) for lane in lanes),
        )
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(self._lane(run, lane, providers or None)) for lane in lanes]
        ended = sum(task.result()[0] for task in tasks)
        inserted = sum(task.result()[1] for task in tasks)
        failures = [failure for task in tasks for failure in task.result()[2]]
        compared = 0
        try:
            compared = await ComparisonFill(self.runner.storage).fill(changed=ended + inserted)
        except (StorageError, PricingError) as e:
            self.logger.error("The backfilled prices cannot be compared: %s", e)
            failures.append(f"The backfilled prices cannot be compared: {e}")
        self.logger.info("%d prices compared after the backfill.", compared)
        return PriceHistoryFill(ended=ended, inserted=inserted, compared=compared, failures=failures)

    async def run(self, providers: Optional[List[CloudProvider]] = None) -> PriceHistoryFill:
        """Survey the archives, then read the archived past prices (a lane per host) while matching the services.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers (e.g. those whose prices were just
                crawled), every one when `None`. The AWS Price List archive is read only when AWS is one of them.

        Returns:
            PriceHistoryFill: What each step did, and why the failed ones failed.
        """
        self.logger.info("Filling the price history of %s.", f"{len(providers)} providers" if providers else "all")
        failures: List[str] = []
        surveyed = await self._survey(providers)
        failures += [surveyed] if surveyed else []
        archives = set(BackfillArchive)
        if providers and CloudProvider.AWS not in providers:
            archives.discard(BackfillArchive.AWS)
        async with asyncio.TaskGroup() as group:
            backfilling = group.create_task(self.backfill(providers, archives))
            matching = group.create_task(self._match())
        backfilled = backfilling.result()
        matched, language_model, unmatched = matching.result()
        failures += backfilled.failures + ([unmatched] if unmatched else [])
        fill = backfilled.model_copy(
            update={"matched": matched, "language_model": language_model, "failures": failures}
        )
        self.logger.info(
            "Price history filled: %d rows ended, %d inserted, %d services matched, %d failures.",
            fill.ended,
            fill.inserted,
            matched,
            len(failures),
        )
        return fill
