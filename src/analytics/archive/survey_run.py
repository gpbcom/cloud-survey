from __future__ import annotations

# Standard Library Imports.
from datetime import UTC, datetime
from logging import Logger, getLogger
from typing import Dict, List, Optional, Set

# Third Party Imports.
from pydantic import ValidationError

# First Party Imports.
from analytics.archive.archive_files import ArchiveFiles
from crawler.archive.aws_versions.crawler import AwsVersionSurveyCrawler
from crawler.archive.common_crawl_survey.crawler import CommonCrawlSurveyCrawler
from crawler.archive.wayback_survey.crawler import WaybackSurveyCrawler
from models.archive.config.archive_config import ArchiveConfig
from models.archive.enums import ArchiveKind, ArchiveName
from models.archive.survey.archive_survey import ArchiveSurvey
from models.archive.survey.archive_survey_row import ArchiveSurveyRow
from models.archive.survey.offer_versions import OfferVersions
from models.cloud.enums import CloudProvider


class ArchiveSurveyRun:
    """Survey what the Internet Archive holds of the providers' price targets, and write it down.

    Attributes:
        files (ArchiveFiles): Reads the configuration and reads and writes the survey.
        logger (Logger): The run logger.

    Notes:
        - The survey of the providers not run this time is kept from the last survey, so the providers can be
          surveyed a few at a time. A target the archive did not answer keeps its last row too. The targets no
          longer configured are dropped.
        - The rows follow the order of the configuration.
        - The survey is written after each target answered, so a run stopped midway keeps what it found.
    """

    def __init__(self, files: Optional[ArchiveFiles] = None, logger: Optional[Logger] = None) -> None:
        """Initialize the run.

        Args:
            files (Optional[ArchiveFiles]): Reads and writes the files, the shipped ones by default.
            logger (Optional[Logger]): The run logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.files = files if files else ArchiveFiles()

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, row: ArchiveSurveyRow) -> str:
        """Name the target of a row.

        Args:
            row (ArchiveSurveyRow): The row.

        Returns:
            str: `archive|provider|match:url`, with `~contains` when its URLs were filtered and `#source` for a
                `source` target.
        """
        suffix = (f"~{row.contains}" if row.contains else "") + (
            f"#{row.kind.value}" if row.kind is ArchiveKind.SOURCE else ""
        )
        return f"{row.archive.value}|{row.provider.value}|{row.match.value}:{row.url}{suffix}"

    def _merge(
        self,
        config: ArchiveConfig,
        previous: ArchiveSurvey,
        found: List[ArchiveSurveyRow],
        surveyed: Set[CloudProvider],
        archive: ArchiveName = ArchiveName.WAYBACK,
    ) -> List[ArchiveSurveyRow]:
        """Merge the rows surveyed now with the rows kept from the last survey, in configuration order.

        Args:
            config (ArchiveConfig): The targets of each provider.
            previous (ArchiveSurvey): The last survey.
            found (List[ArchiveSurveyRow]): The rows surveyed now.
            surveyed (Set[CloudProvider]): The providers surveyed now.
            archive (ArchiveName): The archive surveyed now.

        Returns:
            List[ArchiveSurveyRow]: One row per configured target and archive with a survey, now or before: the
                Internet Archive rows, then the Common Crawl rows (of the Common Crawl providers).
        """
        fresh: Dict[str, ArchiveSurveyRow] = {self._key(row): row for row in found}
        kept: Dict[str, ArchiveSurveyRow] = {self._key(row): row for row in previous.rows}
        rows: List[ArchiveSurveyRow] = []
        for name in ArchiveName:
            for provider, targets in config.providers.items():
                if name is ArchiveName.COMMON_CRAWL and provider not in config.common_crawl.providers:
                    continue
                for target in targets:
                    key = f"{name.value}|{provider.value}|{target.key()}"
                    row = fresh.get(key) or kept.get(key)
                    if name is archive and provider in surveyed and key not in fresh:
                        self.logger.warning(
                            "The %s target %s of %s got no answer: %s.",
                            name.value,
                            target.url,
                            provider.value,
                            "its last survey is kept" if row else "it stays unsurveyed",
                        )
                    if row is not None:
                        rows.append(row)
        self.logger.debug(
            "Archive survey merged: %d rows (%d fresh, %d kept before).", len(rows), len(fresh), len(kept)
        )
        return rows

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, providers: Optional[List[CloudProvider]] = None, missing: bool = False) -> ArchiveSurvey:
        """Survey the targets of the providers, then write the survey.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, every configured one by default.
            missing (bool): Only the targets without a row in the last survey (those the archive did not answer).

        Returns:
            ArchiveSurvey: The survey written.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read or written.
        """
        self.logger.debug(
            "Archive survey requested for %s providers (missing targets only: %s).",
            len(providers) if providers else "all",
            missing,
        )
        config = self.files.config()
        previous = self.files.survey()
        chosen = [provider for provider in config.providers if not providers or provider in providers]
        if not chosen:
            self.logger.warning("No configured provider to survey: the survey is left as is.")
            return previous
        full = config
        if missing:
            answered = {self._key(row) for row in previous.rows}
            remaining = {
                provider: [
                    target
                    for target in config.providers[provider]
                    if f"{ArchiveName.WAYBACK.value}|{provider.value}|{target.key()}" not in answered
                ]
                for provider in chosen
            }
            chosen = [provider for provider in chosen if remaining[provider]]
            config = config.model_copy(update={"providers": {**config.providers, **remaining}})
            self.logger.info("%d targets without survey yet.", sum(len(targets) for targets in remaining.values()))
            if not chosen:
                self.logger.info("Every chosen archive target already has a survey: nothing to survey.")
                return previous
        crawler = WaybackSurveyCrawler(config, chosen)
        found: List[ArchiveSurveyRow] = []
        today = datetime.now(UTC).date()
        async for item in crawler.stream():
            try:
                found.append(ArchiveSurveyRow.model_validate(item))
            except ValidationError as e:
                self.logger.warning("An invalid survey row is skipped: %s", e.errors()[0]["msg"])
                continue
            rows = self._merge(full, previous, found, set())
            self.files.write_survey(previous.model_copy(update={"surveyed_on": today, "rows": rows}))
        rows = self._merge(full, previous, found, set(chosen))
        survey = previous.model_copy(update={"surveyed_on": today, "rows": rows})
        self.files.write_survey(survey)
        captured = sum(1 for row in found if row.captures)
        self.logger.info(
            "Archive survey of %d providers: %d targets answered, %d with captures.", len(chosen), len(found), captured
        )
        return survey

    async def common_crawl(self, providers: Optional[List[CloudProvider]] = None) -> ArchiveSurvey:
        """Survey Common Crawl's captures of the targets of the providers, then write the survey.

        Args:
            providers (Optional[List[CloudProvider]]): Only these providers, the Common Crawl ones of the configuration
                (`common_crawl.providers`) by default.

        Returns:
            ArchiveSurvey: The survey written, its Internet Archive rows kept.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read or written.
        """
        config = self.files.config()
        previous = self.files.survey()
        chosen = [
            provider
            for provider in config.common_crawl.providers
            if (not providers or provider in providers) and config.providers.get(provider)
        ]
        if not chosen:
            self.logger.warning("No Common Crawl provider with targets to survey: the survey is left as is.")
            return previous
        self.logger.info("Common Crawl survey of %d providers.", len(chosen))
        found: List[ArchiveSurveyRow] = []
        today = datetime.now(UTC).date()
        async for item in CommonCrawlSurveyCrawler(config, chosen).stream():
            try:
                found.append(ArchiveSurveyRow.model_validate(item))
            except ValidationError as e:
                self.logger.warning("An invalid Common Crawl survey row is skipped: %s", e.errors()[0]["msg"])
                continue
            rows = self._merge(config, previous, found, set(), ArchiveName.COMMON_CRAWL)
            self.files.write_survey(previous.model_copy(update={"surveyed_on": today, "rows": rows}))
        rows = self._merge(config, previous, found, set(chosen), ArchiveName.COMMON_CRAWL)
        survey = previous.model_copy(update={"surveyed_on": today, "rows": rows})
        self.files.write_survey(survey)
        self.logger.info(
            "Common Crawl survey of %d providers: %d targets answered, %d with captures.",
            len(chosen),
            len(found),
            sum(1 for row in found if row.captures),
        )
        return survey

    async def offers(self) -> ArchiveSurvey:
        """Survey the versions of every offer of the AWS Price List archive, then write the survey.

        Returns:
            ArchiveSurvey: The survey written, its Internet Archive rows kept.

        Raises:
            ArchiveFileError: If the configuration or the survey cannot be read or written.
        """
        self.logger.debug("AWS Price List archive survey requested.")
        config = self.files.config()
        previous = self.files.survey()
        found: List[OfferVersions] = []
        async for item in AwsVersionSurveyCrawler(config).stream():
            try:
                found.append(OfferVersions.model_validate(item))
            except ValidationError as e:
                self.logger.warning("An invalid offer summary is skipped: %s", e.errors()[0]["msg"])
        if not found:
            self.logger.warning("No AWS offer surveyed: the survey is left as is.")
            return previous
        survey = previous.model_copy(
            update={"offers_on": datetime.now(UTC).date(), "offers": sorted(found, key=lambda offer: offer.offer)}
        )
        self.files.write_survey(survey)
        self.logger.info(
            "AWS price archive surveyed: %d offers, %d versions.", len(found), sum(row.versions for row in found)
        )
        return survey
