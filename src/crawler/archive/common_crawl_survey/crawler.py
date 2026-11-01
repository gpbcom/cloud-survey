from __future__ import annotations

# Standard Library Imports.
import asyncio
import json
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Set, Tuple, Union
from urllib.parse import urlencode

# Third Party Imports.
from pydantic import JsonValue, ValidationError
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.archive.common_crawl.enums import CommonCrawlField, CommonCrawlMeta, CommonCrawlParameter
from crawler.archive.wayback_survey.crawler import WaybackSurveyCrawler
from crawler.archive.wayback_survey.enums import SurveyMeta
from crawler.enums import TextEncoding
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveMatch, ArchiveName
from models.archive.survey.archive_survey_row import ArchiveSurveyRow
from models.cloud.enums import CloudProvider


class CommonCrawlSurveyCrawler(WaybackSurveyCrawler):
    """Survey what Common Crawl captured of the price targets of the providers the Internet Archive barely holds.

    Attributes:
        MONTH (ClassVar[int]): The digits of a timestamp naming its month.
        name (str): The crawler name.
        catalogue_url (ClassVar[str]): The Common Crawl index host.
        remaining (Dict[str, int]): The crawls each target still waits for, by target key.
        units (Dict[str, Dict[str, str]]): The months captured (exact target) or the URLs captured (prefix target)
            of each target, with their earliest timestamp.
        originals (Dict[str, Dict[str, str]]): The URL captured of each URL key of a prefix target.
        stamps (Dict[str, List[str]]): Every capture timestamp of each target.
        truncated (Set[str]): The targets a crawl listed the most captures of.

    Notes:
        - The crawl list gives each crawl's URL index: every target is looked up in the first `survey_per_year`
          crawls of each year (every crawl when 0), one request per target and crawl. Its row is written once every
          crawl answered: the months captured (exact target) or the URLs captured (prefix target), the first and
          last captures, and the years captured.
        - It reads the URL indexes only, never the WARC files: that is the backfill's job.
        - An index without capture of the target answers 404. A busy answer (HTTP 503) is asked again
          `max_retries` times, `retry_wait_s` apart, one request every `request_delay_ms`.
        - The index host disallows every robot in its `robots.txt` (but the crawl list): nothing else is asked while
          `common_crawl.obey_robots` is true, the default.
    """

    MONTH: ClassVar[int] = 6
    name = "commoncrawl-survey"
    catalogue_url: ClassVar[str] = "https://index.commoncrawl.org/"

    def __init__(
        self,
        config: ArchiveConfig,
        providers: Optional[List[CloudProvider]] = None,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
    ) -> None:
        """Initialize the crawler.

        Args:
            config (ArchiveConfig): The targets of each provider, and how Common Crawl is read.
            providers (Optional[List[CloudProvider]]): Only these providers, the Common Crawl ones by default.
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(config, providers or list(config.common_crawl.providers), crawldir, interval)
        self.download_delay = config.common_crawl.request_delay_ms / 1000
        self.max_blocked_retries = config.common_crawl.max_retries
        self.remaining: Dict[str, int] = {}
        self.units: Dict[str, Dict[str, str]] = {}
        self.originals: Dict[str, Dict[str, str]] = {}
        self.stamps: Dict[str, List[str]] = {}
        self.truncated: Set[str] = set()
        self.robots_txt_obey = config.common_crawl.obey_robots
        if self.robots_txt_obey:
            self.logger.warning(
                "Common Crawl's robots.txt disallows its index and WARC files to robots: set "
                "`common_crawl.obey_robots: false` in conf/prices/archive.yaml to read them."
            )

    ############################
    # Internal Helpers Methods #
    ############################

    def _index_url(self, api: str, target: ArchiveTarget) -> str:
        """Build the query of a target in a crawl's URL index.

        Args:
            api (str): The URL index of the crawl.
            target (ArchiveTarget): The target.

        Returns:
            str: The index request URL.
        """
        parameters: List[Tuple[str, str]] = [
            (CommonCrawlParameter.URL, target.url),
            (CommonCrawlParameter.MATCH_TYPE, target.match.value),
            (CommonCrawlParameter.OUTPUT, CommonCrawlField.JSON),
            (CommonCrawlParameter.FILTER, CommonCrawlField.STATUS_OK),
            (CommonCrawlParameter.FIELDS, f"{CommonCrawlField.TIMESTAMP},{CommonCrawlField.URL}"),
            (CommonCrawlParameter.LIMIT, str(self.config.common_crawl.max_captures)),
        ]
        if target.contains and target.match is ArchiveMatch.PREFIX:
            parameters.append((CommonCrawlParameter.FILTER, CommonCrawlField.URL_CONTAINS.format(text=target.contains)))
        self.logger.debug("Common Crawl survey query of %s in %s built.", target.url, api)
        return f"{api}?{urlencode(parameters)}"

    def _index_requests(self, response: Response) -> List[Request]:
        """Request the URL index of every target of the providers surveyed, in every crawl surveyed.

        Args:
            response (Response): The crawl list (`collinfo.json`).

        Returns:
            List[Request]: One index request per target and crawl.
        """
        document = self._json_body(response)
        apis: Dict[str, str] = {}
        for entry in document if isinstance(document, list) else []:
            listed = self._as_object(entry)
            identifier = self._as_text(listed.get(CommonCrawlField.ID))
            api = self._as_text(listed.get(CommonCrawlField.CDX_API))
            if identifier and api:
                apis[identifier] = api
        crawls = self.config.common_crawl.pick(list(apis), self.config.common_crawl.survey_per_year)
        self.logger.info("%d Common Crawl crawls of %d surveyed.", len(crawls), len(apis))
        headers = {"User-Agent": self.USER_AGENT, "Accept": "application/json"}
        requests: List[Request] = []
        for provider in self.providers:
            for target in self.config.providers.get(provider, []):
                key = f"{provider.value}|{target.key()}"
                self.remaining[key] = len(crawls)
                self.units[key], self.originals[key], self.stamps[key] = {}, {}, []
                for crawl in crawls:
                    meta: Dict[str, JsonValue] = {
                        CommonCrawlMeta.STAGE: CommonCrawlMeta.INDEX.value,
                        CommonCrawlMeta.CRAWL: crawl,
                        CommonCrawlMeta.TARGET: key,
                        SurveyMeta.PROVIDER: provider.value,
                        SurveyMeta.URL: target.url,
                        SurveyMeta.MATCH: target.match.value,
                        SurveyMeta.KIND: target.kind.value,
                        SurveyMeta.CONTAINS: target.contains,
                    }
                    requests.append(
                        Request(
                            self._index_url(apis[crawl], target),
                            sid=self._http_session_id(),
                            priority=self.PRIMARY_PRIORITY,
                            meta=meta,
                            headers=headers,
                        )
                    )
        return requests

    def _tally(self, response: Response) -> None:
        """Count the captures of a target in a crawl's answer.

        Args:
            response (Response): The URL index answer of the target (404 without capture).
        """
        key = str(response.meta.get(CommonCrawlMeta.TARGET) or "")
        prefix = str(response.meta.get(SurveyMeta.MATCH)) == ArchiveMatch.PREFIX.value
        if response.status == 404:
            self.logger.debug("No capture of %s in %s.", key, response.meta.get(CommonCrawlMeta.CRAWL))
            return
        if response.status != 200:
            self.logger.warning(
                "Common Crawl answered %s for %s in %s: counted without it.",
                response.status,
                key,
                response.meta.get(CommonCrawlMeta.CRAWL),
            )
            return
        lines = response.body.decode(TextEncoding.UTF_8, errors=TextEncoding.REPLACE).splitlines()
        if len(lines) >= self.config.common_crawl.max_captures:
            self.truncated.add(key)
        for line in lines:
            try:
                row = json.loads(line) if line.strip() else None
            except json.JSONDecodeError:
                self.logger.debug("A malformed Common Crawl index line is skipped: %.80s", line)
                continue
            if not isinstance(row, dict):
                continue
            timestamp, original = (
                str(row.get(CommonCrawlField.TIMESTAMP) or ""),
                str(row.get(CommonCrawlField.URL) or ""),
            )
            if len(timestamp) < 8 or not timestamp[:8].isdigit():
                continue
            unit = original.partition("://")[2].lower().removeprefix("www.") if prefix else timestamp[: self.MONTH]
            known = self.units[key].get(unit)
            if known is None or timestamp < known:
                self.units[key][unit] = timestamp
                self.originals[key][unit] = original
            self.stamps[key].append(timestamp)

    def _summary(self, response: Response) -> Optional[ArchiveSurveyRow]:
        """Summarize the captures of a target once every crawl answered.

        Args:
            response (Response): The last answer of the target (its meta names it).

        Returns:
            Optional[ArchiveSurveyRow]: The summary, `None` when the request meta is invalid.
        """
        key = str(response.meta.get(CommonCrawlMeta.TARGET) or "")
        match = ArchiveMatch(str(response.meta.get(SurveyMeta.MATCH) or ArchiveMatch.EXACT.value))
        days = sorted(day for stamp in self.stamps.pop(key, []) if (day := self._day(stamp)) is not None)
        units, originals = self.units.pop(key, {}), self.originals.pop(key, {})
        sample = [originals[unit] for unit in sorted(units, key=lambda unit: units[unit])][: self.config.sample]
        try:
            return ArchiveSurveyRow(
                provider=response.meta.get(SurveyMeta.PROVIDER),
                url=response.meta.get(SurveyMeta.URL),
                match=match,
                kind=response.meta.get(SurveyMeta.KIND),
                contains=response.meta.get(SurveyMeta.CONTAINS),
                captures=len(units),
                first=days[0] if days else None,
                last=days[-1] if days and match is ArchiveMatch.EXACT else None,
                truncated=key in self.truncated,
                sample=sample if match is ArchiveMatch.PREFIX else [],
                archive=ArchiveName.COMMON_CRAWL,
                years=sorted({day.year for day in days}),
            )
        except ValidationError as e:
            self.logger.warning("Invalid Common Crawl survey row for %s: %s", key, e.errors()[0]["msg"])
            return None

    ############################
    # Publicly Exposed Methods #
    ############################

    async def retry_blocked_request(self, request: Request, response: Response) -> Request:
        """Wait before asking again a request Common Crawl answered it was busy.

        Args:
            request (Request): The request to send again.
            response (Response): The busy answer.

        Returns:
            Request: The same request.
        """
        wait = self.config.common_crawl.retry_wait_s
        self.logger.info("Common Crawl answered %s for %s: asking again in %d s.", response.status, request.url, wait)
        await asyncio.sleep(wait)
        return request

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the crawl list.

        Yields:
            AsyncGenerator[Request]: The crawl list request.
        """
        self.logger.info("Surveying Common Crawl for %d providers.", len(self.providers))
        meta: Dict[str, JsonValue] = {CommonCrawlMeta.STAGE: CommonCrawlMeta.COLLECTIONS.value}
        yield Request(
            self.config.common_crawl.collinfo_url,
            sid=self._http_session_id(),
            priority=self.PRIMARY_PRIORITY,
            meta=meta,
        )

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Follow the crawl list, or count a target's captures in a crawl and stream its summary after the last.

        Args:
            response (Response): The crawl list, or a URL index answer.

        Yields:
            AsyncGenerator[Union[Dict[str, JsonValue], Request]]: The URL index requests, or the summary of a target
                once every crawl answered, as a dictionary.
        """
        if response.meta.get(CommonCrawlMeta.STAGE) == CommonCrawlMeta.COLLECTIONS.value:
            if response.status != 200:
                self.logger.error("Common Crawl answered %s for its crawl list: nothing surveyed.", response.status)
                return
            for request in self._index_requests(response):
                yield request
            return
        key = str(response.meta.get(CommonCrawlMeta.TARGET) or "")
        if key not in self.remaining:
            self.logger.warning("The Common Crawl answer %s names no target surveyed: skipped.", response.url)
            return
        self._tally(response)
        self.remaining[key] -= 1
        if self.remaining[key] > 0:
            return
        del self.remaining[key]
        row = self._summary(response)
        if row is None:
            return
        self.rows += 1
        self.logger.info(
            "Common Crawl %s %s (%s): %d %s over %d years, first %s.",
            row.provider.value,
            row.url,
            row.kind.value,
            row.captures,
            "URLs" if row.match is ArchiveMatch.PREFIX else "months",
            len(row.years),
            row.first.isoformat() if row.first else "never",
        )
        yield row.model_dump(mode="json")
