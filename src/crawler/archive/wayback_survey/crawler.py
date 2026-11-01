from __future__ import annotations

# Standard Library Imports.
import asyncio
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Tuple, Union
from urllib.parse import urlencode

# Third Party Imports.
from pydantic import JsonValue, ValidationError
from scrapling.fetchers import FetcherSession
from scrapling.spiders import Request, Response
from scrapling.spiders.session import SessionManager

# First Party Imports.
from crawler.archive.wayback_survey.enums import CdxField, CdxParameter, SurveyMeta
from crawler.cloud.base import BaseCloudCrawler
from crawler.enums import TextEncoding
from crawler.tls.ca_bundle import CaBundle
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveMatch
from models.archive.survey.archive_survey_row import ArchiveSurveyRow
from models.cloud.enums import CloudProvider


class WaybackSurveyCrawler(BaseCloudCrawler):
    """Survey what the Internet Archive captured of each provider's price pages, APIs and price files.

    Attributes:
        USER_AGENT (ClassVar[str]): The user agent of the requests, naming the project.
        TIMESTAMP_FORMAT (ClassVar[str]): The format of the CDX timestamps.
        name (str): The crawler name.
        catalogue_url (ClassVar[str]): The Internet Archive host.
        lazy_browser (ClassVar[bool]): The stealth browser is only started when a request uses it (never here).
        config (ArchiveConfig): The targets of each provider, and how politely the archive is read.
        providers (List[CloudProvider]): The providers surveyed.
        rows (int): The targets surveyed so far.

    Notes:
        - One CDX request per target. An exact target asks for its successful captures collapsed to one per month:
          their number is the months covered. A prefix target asks for its distinct URLs (collapsed by URL key,
          each with its earliest capture), up to `max_urls`.
        - It only reads the capture index, never the captures themselves: that is the backfill's job.
        - The archive's host has no `robots.txt`. The requests go one at a time, `request_delay_ms` apart.
        - The capture index often answers 503 ("temporarily offline") to the heavier prefix queries: a busy answer is
          asked again `max_retries` times, `retry_wait_s` apart.
    """

    USER_AGENT: ClassVar[str] = "poc-crawler price-history survey (research; contact via the project repository)"
    TIMESTAMP_FORMAT: ClassVar[str] = "%Y%m%d"
    name = "wayback-survey"
    catalogue_url: ClassVar[str] = "https://web.archive.org/"
    lazy_browser: ClassVar[bool] = True

    def __init__(
        self,
        config: ArchiveConfig,
        providers: Optional[List[CloudProvider]] = None,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
    ) -> None:
        """Initialize the crawler.

        Args:
            config (ArchiveConfig): The targets of each provider.
            providers (Optional[List[CloudProvider]]): Only these providers, every configured one by default.
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.config = config
        self.providers = providers if providers else list(config.providers)
        self.download_delay = config.request_delay_ms / 1000
        self.max_blocked_retries = config.max_retries
        self.rows = 0

    ############################
    # Internal Helpers Methods #
    ############################

    def _http_session_id(self) -> str:
        """Get the identifier of the HTTP session.

        Returns:
            str: The session identifier.
        """
        return f"{self.name}-http"

    def _query(self, target: ArchiveTarget) -> str:
        """Build the CDX query of a target.

        Args:
            target (ArchiveTarget): The target.

        Returns:
            str: The CDX request URL.
        """
        parameters: List[Tuple[str, str]] = [
            (CdxParameter.URL, target.url),
            (CdxParameter.OUTPUT, CdxField.JSON),
            (CdxParameter.FILTER, CdxField.STATUS_OK),
        ]
        match target.match:
            case ArchiveMatch.PREFIX:
                parameters.extend(
                    [
                        (CdxParameter.MATCH_TYPE, ArchiveMatch.PREFIX.value),
                        (CdxParameter.FIELDS, f"{CdxField.URLKEY},{CdxField.TIMESTAMP},{CdxField.ORIGINAL}"),
                        (CdxParameter.COLLAPSE, CdxField.URLKEY),
                        (CdxParameter.LIMIT, str(self.config.max_urls)),
                    ]
                )
                if target.contains:
                    parameters.append((CdxParameter.FILTER, CdxField.ORIGINAL_CONTAINS.format(text=target.contains)))
            case _:
                parameters.extend(
                    [
                        (CdxParameter.FIELDS, f"{CdxField.TIMESTAMP},{CdxField.ORIGINAL}"),
                        (CdxParameter.COLLAPSE, CdxField.MONTH),
                    ]
                )
        self.logger.debug(
            "CDX query of %s built (%s match, %d parameters).", target.url, target.match.value, len(parameters)
        )
        return f"{self.config.cdx_url}?{urlencode(parameters)}"

    def _day(self, timestamp: JsonValue) -> Optional[date]:
        """Read the day of a CDX timestamp.

        Args:
            timestamp (JsonValue): The timestamp, `YYYYMMDDhhmmss`.

        Returns:
            Optional[date]: The day, `None` when the timestamp is malformed.
        """
        if not isinstance(timestamp, str) or len(timestamp) < 8:
            return None
        try:
            return datetime.strptime(timestamp[:8], self.TIMESTAMP_FORMAT).date()
        except ValueError:
            self.logger.debug("Malformed CDX timestamp %r ignored.", timestamp)
            return None

    def _captures(self, response: Response) -> List[List[JsonValue]]:
        """Read the captures of a CDX answer, its header row left out.

        Args:
            response (Response): The CDX answer.

        Returns:
            List[List[JsonValue]]: The captures, each a list of the fields asked for, empty when none.
        """
        body = response.body.decode(TextEncoding.UTF_8, errors=TextEncoding.REPLACE).strip()
        if not body:
            self.logger.debug("The CDX answer %s is empty: no capture.", response.url)
            return []
        document = self._json_body(response)
        if not isinstance(document, list):
            self.logger.warning("The CDX answer %s is not a list: no capture read.", response.url)
            return []
        return [row for row in document[1:] if isinstance(row, list)]

    def _row(self, response: Response) -> Optional[ArchiveSurveyRow]:
        """Summarize the captures of a target.

        Args:
            response (Response): The CDX answer of the target.

        Returns:
            Optional[ArchiveSurveyRow]: The summary, `None` when the request meta is invalid.
        """
        captures = self._captures(response)
        match = ArchiveMatch(str(response.meta.get(SurveyMeta.MATCH, ArchiveMatch.EXACT.value)))
        stamp = 1 if match is ArchiveMatch.PREFIX else 0
        days = [day for row in captures if len(row) > stamp and (day := self._day(row[stamp])) is not None]
        sample: List[str] = []
        if match is ArchiveMatch.PREFIX:
            ordered = sorted((row for row in captures if len(row) > 2), key=lambda row: str(row[1]))
            sample = [str(row[2]) for row in ordered[: self.config.sample]]
        try:
            return ArchiveSurveyRow(
                provider=response.meta.get(SurveyMeta.PROVIDER),
                url=response.meta.get(SurveyMeta.URL),
                match=match,
                kind=response.meta.get(SurveyMeta.KIND),
                contains=response.meta.get(SurveyMeta.CONTAINS),
                captures=len(captures),
                first=min(days) if days else None,
                last=max(days) if days and match is ArchiveMatch.EXACT else None,
                truncated=match is ArchiveMatch.PREFIX and len(captures) >= self.config.max_urls,
                sample=sample,
                years=sorted({day.year for day in days}),
            )
        except ValidationError as e:
            self.logger.warning("Invalid survey row for %s: %s", response.url, e.errors()[0]["msg"])
            return None

    ############################
    # Publicly Exposed Methods #
    ############################

    def configure_sessions(self, manager: SessionManager) -> None:
        """Configure the HTTP session, the default one, and the stealth browser session, never started.

        Args:
            manager (SessionManager): Consistent scrapling session mechanism.
        """
        super().configure_sessions(manager)
        self.logger.debug("Configuring the HTTP session %s.", self._http_session_id())
        CaBundle().install()
        manager.add(
            self._http_session_id(),
            FetcherSession(
                impersonate="chrome",
                stealthy_headers=False,
                timeout=180,
                retries=self.fetch_retries,
                retry_delay=round(self.retry_delay),
            ),
            default=True,
        )

    async def on_start(self, resuming: bool = False) -> None:
        """Count the targets from zero, unless the crawl is resumed.

        Args:
            resuming (bool): Whether the crawl is resumed from a checkpoint.
        """
        await super().on_start(resuming=resuming)
        if not resuming:
            self.rows = 0
        self.logger.debug(
            "Archive survey of %d providers started (resuming: %s, %d targets so far).",
            len(self.providers),
            resuming,
            self.rows,
        )

    async def on_close(self) -> None:
        """Log the survey summary."""
        await super().on_close()
        self.logger.info("The archive survey is over: %d targets surveyed.", self.rows)

    async def retry_blocked_request(self, request: Request, response: Response) -> Request:
        """Wait before asking again a request the archive answered it was busy.

        Args:
            request (Request): The request to send again.
            response (Response): The busy answer.

        Returns:
            Request: The same request.
        """
        self.logger.info(
            "The archive answered %s for %s: asking again in %d s.",
            response.status,
            request.url,
            self.config.retry_wait_s,
        )
        await asyncio.sleep(self.config.retry_wait_s)
        return request

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the capture index of every target of the providers surveyed.

        Yields:
            AsyncGenerator[Request]: One CDX request per target.
        """
        headers = {"User-Agent": self.USER_AGENT, "Accept": "application/json"}
        for provider in self.providers:
            targets = self.config.providers.get(provider, [])
            if not targets:
                self.logger.warning("No archive target configured for %s.", provider.value)
                continue
            self.logger.debug("Surveying %d archive targets of %s.", len(targets), provider.value)
            for target in targets:
                meta: Dict[str, JsonValue] = {
                    SurveyMeta.PROVIDER: provider.value,
                    SurveyMeta.URL: target.url,
                    SurveyMeta.MATCH: target.match.value,
                    SurveyMeta.KIND: target.kind.value,
                    SurveyMeta.CONTAINS: target.contains,
                }
                yield Request(
                    self._query(target),
                    sid=self._http_session_id(),
                    priority=self.PRIMARY_PRIORITY,
                    meta=meta,
                    headers=headers,
                )

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Stream the summary of a target's captures.

        Args:
            response (Response): The CDX answer of the target.

        Yields:
            AsyncGenerator[Union[Dict[str, JsonValue], Request]]: The summary, as a dictionary.
        """
        if response.status != 200:
            self.logger.warning("The archive answered %s for %s: the target is skipped.", response.status, response.url)
            return
        row = self._row(response)
        if row is None:
            return
        self.rows += 1
        self.logger.info(
            "%s %s (%s): %d %s over %d years, first %s.",
            row.provider.value,
            row.url,
            row.kind.value,
            row.captures,
            "URLs" if row.match is ArchiveMatch.PREFIX else "months",
            len(row.years),
            row.first.isoformat() if row.first else "never",
        )
        yield row.model_dump(mode="json")
