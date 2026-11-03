from __future__ import annotations

# Standard Library Imports.
import asyncio
import gzip
import json
import re
import zlib
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Tuple, Union
from urllib.parse import urlencode, urlsplit

# Third Party Imports.
from pydantic import JsonValue
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.archive.archived_sources.crawler import ArchivedSourceCrawler
from crawler.archive.archived_sources.enums import ArchivedSourceMeta
from crawler.archive.common_crawl.enums import CommonCrawlField, CommonCrawlMeta, CommonCrawlParameter, WarcHeader
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from crawler.cloud.base import BaseCloudCrawler, PriceItem
from crawler.enums import TextEncoding
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveKind, ArchiveMatch
from models.cloud.enums import CloudProvider, PriceSourceKind


class CommonCrawlPriceCrawler(ArchivedSourceCrawler):
    """Read the past prices of a provider's pricing pages and price sources from their Common Crawl captures.

    Attributes:
        CAPTURE_KEY (ClassVar[re.Pattern[str]]): The timestamp and the URL of a capture, read from its key.
        RECORD_KEY (ClassVar[str]): The key of a capture: its crawl's URL index asked for the capture alone.
        CAPTURE_PRIORITY (ClassVar[int]): The priority of the WARC records, above the URL indexes.
        SOURCE_KIND (ClassVar[PriceSourceKind]): The source kind of the prices read from a page capture.
        WARC_START (ClassVar[bytes]): The first bytes of a WARC record.
        HEADER_END (ClassVar[bytes]): The blank line ending a block of headers.
        LINE_END (ClassVar[bytes]): The end of a header line.
        name (str): The crawler name.
        catalogue_url (ClassVar[str]): The Common Crawl index host (the prefix of every capture key).
        digests (Dict[str, str]): The content digest of the last capture picked of each page, by page key.

    Notes:
        - The crawl list (`collinfo.json`) gives each crawl's URL index: every target is looked up in the first
          `backfill_per_year` crawls of each year (every crawl when 0), the oldest first. A capture is read from
          its WARC file by byte range (`Range: bytes=offset-end`), unzipped, its WARC and HTTP headers read and its
          body un-chunked and decompressed when the crawl kept it so.
        - Per page, one capture a day at most is read, and none whose content (digest) equals the last one picked,
          nor a day already read. A payload Common Crawl cut at its size limit (`WARC-Truncated`) is not read.
        - A `page` target is read by the live page reader (the prices marked `commoncrawl`), a `source` target is
          replayed through the live crawler's reader as for the Internet Archive (marked `archived-src`): the pages
          a capture leads to are looked up in the same crawl.
        - Common Crawl asks for low request rates: one request at a time, `request_delay_ms` apart, a busy answer
          (HTTP 503 "Slow Down") asked again `max_retries` times, `retry_wait_s` apart. An index without capture of
          a URL answers 404.
        - Both Common Crawl hosts disallow every robot in their `robots.txt` (but the crawl list): nothing else is
          read while `common_crawl.obey_robots` is true, the default.
    """

    CAPTURE_KEY: ClassVar[re.Pattern[str]] = re.compile(r"-index\?from=(\d{8,14})&to=\d{8,14}&url=(.+)$")
    RECORD_KEY: ClassVar[str] = "{api}?from={timestamp}&to={timestamp}&url={url}"
    CAPTURE_PRIORITY: ClassVar[int] = 20
    SOURCE_KIND: ClassVar[PriceSourceKind] = PriceSourceKind.COMMONCRAWL
    WARC_START: ClassVar[bytes] = b"WARC/"
    HEADER_END: ClassVar[bytes] = b"\r\n\r\n"
    LINE_END: ClassVar[bytes] = b"\r\n"
    name = "commoncrawl-prices"
    catalogue_url: ClassVar[str] = "https://index.commoncrawl.org/"

    def __init__(
        self,
        provider: CloudProvider,
        targets: List[ArchiveTarget],
        config: ArchiveConfig,
        live: Optional[BaseCloudCrawler],
        done: Optional[Dict[str, int]] = None,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
    ) -> None:
        """Initialize the crawler.

        Args:
            provider (CloudProvider): The provider of the targets.
            targets (List[ArchiveTarget]): Its `page` and `source` targets.
            config (ArchiveConfig): The configuration, Common Crawl's politeness and crawls included.
            live (Optional[BaseCloudCrawler]): The provider's live crawler, in price mode, for the `source` targets.
            done (Optional[Dict[str, int]]): The captures already read, with the prices each gave (skipped).
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(provider, targets, config, live, done, crawldir=crawldir, interval=interval)
        self.download_delay = config.common_crawl.request_delay_ms / 1000
        self.max_blocked_retries = config.common_crawl.max_retries
        self.digests: Dict[str, str] = {}
        self.allowed_domains = {urlsplit(self.catalogue_url).netloc, urlsplit(config.common_crawl.data_url).netloc}
        self.robots_txt_obey = config.common_crawl.obey_robots
        if self.robots_txt_obey:
            self.logger.warning(
                "Common Crawl's robots.txt disallows its index and WARC files to robots: set "
                "`common_crawl.obey_robots: false` in conf/prices/archive.yaml to read them."
            )

    ############################
    # Internal Helpers Methods #
    ############################

    def _index_url(self, api: str, url: str, match: ArchiveMatch, contains: Optional[str], limit: int) -> str:
        """Build the query of a crawl's URL index: the successful captures of a URL, or of a URL prefix.

        Args:
            api (str): The URL index of the crawl.
            url (str): The URL or the prefix.
            match (ArchiveMatch): Whether the URL alone or every URL starting with it is looked up.
            contains (Optional[str]): For a prefix, the text the URLs must contain.
            limit (int): The most captures returned.

        Returns:
            str: The index request URL.
        """
        fields = [
            CommonCrawlField.TIMESTAMP,
            CommonCrawlField.URL,
            CommonCrawlField.STATUS,
            CommonCrawlField.DIGEST,
            CommonCrawlField.LENGTH,
            CommonCrawlField.OFFSET,
            CommonCrawlField.FILENAME,
        ]
        parameters: List[Tuple[str, str]] = [
            (CommonCrawlParameter.URL, url),
            (CommonCrawlParameter.MATCH_TYPE, match.value),
            (CommonCrawlParameter.OUTPUT, CommonCrawlField.JSON),
            (CommonCrawlParameter.FILTER, CommonCrawlField.STATUS_OK),
            (CommonCrawlParameter.FIELDS, ",".join(fields)),
            (CommonCrawlParameter.LIMIT, str(limit)),
        ]
        if contains and match is ArchiveMatch.PREFIX:
            parameters.append((CommonCrawlParameter.FILTER, CommonCrawlField.URL_CONTAINS.format(text=contains)))
        self.logger.debug("Common Crawl index query of %s in %s built.", url, api)
        return f"{api}?{urlencode(parameters)}"

    def _crawl_apis(self, response: Response) -> Dict[str, str]:
        """Read the crawl list: the URL index of each crawl.

        Args:
            response (Response): The crawl list (`collinfo.json`).

        Returns:
            Dict[str, str]: The URL index of each crawl, by crawl identifier.
        """
        document = self._json_body(response)
        apis: Dict[str, str] = {}
        for entry in document if isinstance(document, list) else []:
            crawl = self._as_object(entry)
            identifier, api = (
                self._as_text(crawl.get(CommonCrawlField.ID)),
                self._as_text(crawl.get(CommonCrawlField.CDX_API)),
            )
            if identifier and api:
                apis[identifier] = api
        if not apis:
            self.logger.warning("The Common Crawl crawl list %s names no crawl.", response.url)
        return apis

    def _index_requests(self, response: Response) -> List[Request]:
        """Request the URL index of every target in every crawl read.

        Args:
            response (Response): The crawl list.

        Returns:
            List[Request]: One index request per target and crawl, crawl after crawl for each target.
        """
        apis = self._crawl_apis(response)
        crawls = self.config.common_crawl.pick(list(apis), self.config.common_crawl.backfill_per_year)
        self.logger.info(
            "%d Common Crawl crawls of %d read for %d %s targets.",
            len(crawls),
            len(apis),
            len(self.targets),
            self.price_provider.value,
        )
        requests: List[Request] = []
        for target in self.targets:
            until = target.until.strftime(self.TIMESTAMP_FORMAT) if target.until else None
            for crawl in crawls:
                meta: Dict[str, JsonValue] = {
                    CommonCrawlMeta.STAGE: CommonCrawlMeta.INDEX.value,
                    CommonCrawlMeta.CRAWL: crawl,
                    CommonCrawlMeta.API: apis[crawl],
                    CommonCrawlMeta.MATCH: target.match.value,
                    WaybackPriceMeta.SERVICE: target.service or target.url,
                    WaybackPriceMeta.PARSER: target.parser.value,
                    WaybackPriceMeta.UNTIL: until,
                    ArchivedSourceMeta.KIND: target.kind.value,
                }
                index = self._index_url(
                    apis[crawl], target.url, target.match, target.contains, self.config.common_crawl.max_captures
                )
                requests.append(Request(index, sid=self._http_session_id(), priority=self.PRIMARY_PRIORITY, meta=meta))
        return requests

    def _rows(self, response: Response) -> List[Dict[str, JsonValue]]:
        """Read the captures of a URL index answer, one JSON object a line, the oldest first.

        Args:
            response (Response): The index answer.

        Returns:
            List[Dict[str, JsonValue]]: The captures, malformed lines left out.
        """
        rows: List[Dict[str, JsonValue]] = []
        for line in response.body.decode(TextEncoding.UTF_8, errors=TextEncoding.REPLACE).splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                self.logger.debug("A malformed Common Crawl index line is skipped: %.80s", line)
                continue
            if isinstance(row, dict):
                rows.append(row)
        return sorted(rows, key=lambda row: str(row.get(CommonCrawlField.TIMESTAMP) or ""))

    def _record_request(self, row: Dict[str, JsonValue], meta: Dict[str, JsonValue], follow: bool) -> Optional[Request]:
        """Request the WARC record of a capture by byte range.

        Args:
            row (Dict[str, JsonValue]): The capture, as the URL index lists it.
            meta (Dict[str, JsonValue]): The request meta (the capture's timestamp and URL are added).
            follow (bool): Whether the capture is of a page a capture leads to, else of a target.

        Returns:
            Optional[Request]: The request, `None` when the capture has no file, offset or length.
        """
        filename = str(row.get(CommonCrawlField.FILENAME) or "")
        offset, length = str(row.get(CommonCrawlField.OFFSET) or ""), str(row.get(CommonCrawlField.LENGTH) or "")
        if not filename or not offset.isdigit() or not length.isdigit() or not int(length):
            self.logger.debug("The Common Crawl capture %s has no record position.", row.get(CommonCrawlField.URL))
            return None
        start = int(offset)
        record_meta: Dict[str, JsonValue] = {
            **meta,
            WaybackPriceMeta.TIMESTAMP: str(row.get(CommonCrawlField.TIMESTAMP) or ""),
            WaybackPriceMeta.ORIGINAL: str(row.get(CommonCrawlField.URL) or ""),
        }
        return Request(
            f"{self.config.common_crawl.data_url}{filename}",
            sid=self._http_session_id(),
            callback=self._read_follow_up if follow else self._read_capture,
            priority=self.FOLLOW_PRIORITY if follow else self.CAPTURE_PRIORITY,
            meta=record_meta,
            dont_filter=True,
            headers={WarcHeader.RANGE.value: f"bytes={start}-{start + int(length) - 1}"},
        )

    def _record_requests(self, response: Response) -> List[Request]:
        """Request the captures of a target picked from a crawl's URL index.

        Args:
            response (Response): The URL index answer.

        Returns:
            List[Request]: One WARC record request per capture of a day not read yet whose content changed.
        """
        meta = response.meta
        api = str(meta.get(CommonCrawlMeta.API) or "")
        match = ArchiveMatch(str(meta.get(CommonCrawlMeta.MATCH) or ArchiveMatch.EXACT.value))
        kind = ArchiveKind(str(meta.get(ArchivedSourceMeta.KIND) or ArchiveKind.PAGE.value))
        until = str(meta.get(WaybackPriceMeta.UNTIL) or "")
        requests: List[Request] = []
        for row in self._rows(response):
            timestamp, original = (
                str(row.get(CommonCrawlField.TIMESTAMP) or ""),
                str(row.get(CommonCrawlField.URL) or ""),
            )
            day, page = timestamp[:8], self._page_key(original)
            service = (
                str(meta.get(WaybackPriceMeta.SERVICE) or original)
                if match is ArchiveMatch.EXACT
                else self.SCHEME.sub("", original.split("#")[0])
            )
            key = self.RECORD_KEY.format(api=api, timestamp=timestamp, url=original)
            digest = str(row.get(CommonCrawlField.DIGEST) or "")
            if (
                not day.isdigit()
                or len(day) != 8
                or len(service) > self.SERVICE_LENGTH
                or (until and day > until)
                or key in self.done
                or day in self.read_days.get(page, set())
                or (digest and digest == self.digests.get(page))
            ):
                continue
            if kind is ArchiveKind.SOURCE and match is ArchiveMatch.PREFIX and not self._template(service, True):
                continue
            stage_meta: Dict[str, JsonValue] = {
                WaybackPriceMeta.STAGE: WaybackPriceMeta.CAPTURE.value,
                WaybackPriceMeta.SERVICE: service,
                WaybackPriceMeta.PARSER: meta.get(WaybackPriceMeta.PARSER),
                ArchivedSourceMeta.KIND: kind.value,
                CommonCrawlMeta.API: api,
            }
            request = self._record_request(row, stage_meta, follow=False)
            if request is None:
                continue
            self.read_days.setdefault(page, set()).add(day)
            self.digests[page] = digest
            self.bounds[(service, f"{day[:4]}-{day[4:6]}-{day[6:]}")] = self._next_merged(page, day)
            requests.append(request)
        self.logger.info(
            "%d %s captures to read in %s (%s).",
            len(requests),
            self.price_provider.value,
            meta.get(CommonCrawlMeta.CRAWL),
            meta.get(WaybackPriceMeta.SERVICE),
        )
        return requests

    def _headers(self, lines: List[bytes]) -> Dict[str, str]:
        """Read a block of headers.

        Args:
            lines (List[bytes]): The header lines, `Name: value`.

        Returns:
            Dict[str, str]: The value of each header, by name in lower case.
        """
        headers: Dict[str, str] = {}
        for line in lines:
            name, separator, value = line.decode(TextEncoding.LATIN_1, errors=TextEncoding.REPLACE).partition(":")
            if separator:
                headers[name.strip().lower()] = value.strip()
        self.logger.debug("Read %d headers from %d lines.", len(headers), len(lines))
        return headers

    def _dechunk(self, body: bytes) -> bytes:
        """Join the chunks of a body sent with the chunked transfer encoding.

        Args:
            body (bytes): The chunked body.

        Returns:
            bytes: The body, the chunks read up to the last one or the first malformed size.
        """
        joined = bytearray()
        position = 0
        while position < len(body):
            end = body.find(self.LINE_END, position)
            if end < 0:
                break
            try:
                size = int(body[position:end].split(b";")[0].strip(), 16)
            except ValueError:
                self.logger.debug("A malformed chunk size at %d: the body is read up to there.", position)
                break
            if size == 0:
                break
            joined += body[end + 2 : end + 2 + size]
            position = end + 2 + size + 2
        return bytes(joined)

    def _inflated(self, body: bytes) -> bytes:
        """Decompress a body sent gzipped or deflated.

        Args:
            body (bytes): The compressed body.

        Returns:
            bytes: The body decompressed, as it is when it is not compressed after all.
        """
        for bits in (zlib.MAX_WBITS | 32, -zlib.MAX_WBITS):
            try:
                return zlib.decompress(body, bits)
            except zlib.error:
                self.logger.debug("The body is not compressed with the window bits %d, trying the next ones.", bits)
                continue
        self.logger.debug("A body said compressed is not: it is read as it is.")
        return body

    def _warc_payload(self, data: bytes) -> Optional[Tuple[int, bytes]]:
        """Read the HTTP response held by a gzipped WARC record.

        Args:
            data (bytes): The record, as cut from its WARC file.

        Returns:
            Optional[Tuple[int, bytes]]: The HTTP status and the body, `None` when the record is not a whole HTTP
                response.
        """
        try:
            record = gzip.decompress(data)
        except (OSError, EOFError, zlib.error) as e:
            self.logger.warning("A Common Crawl record is not a gzip member: %s", e)
            return None
        head, _, rest = record.partition(self.HEADER_END)
        lines = head.split(self.LINE_END)
        if not lines[0].startswith(self.WARC_START):
            self.logger.warning("A Common Crawl record does not start as a WARC record.")
            return None
        warc = self._headers(lines[1:])
        if warc.get(WarcHeader.WARC_TYPE) != WarcHeader.RESPONSE:
            self.logger.debug("A Common Crawl %s record is not a response.", warc.get(WarcHeader.WARC_TYPE))
            return None
        if warc.get(WarcHeader.TRUNCATED):
            self.logger.warning(
                "A Common Crawl capture was cut at its size limit (%s): not read.", warc[WarcHeader.TRUNCATED]
            )
            return None
        size = warc.get(WarcHeader.CONTENT_LENGTH, "")
        block = rest[: int(size)] if size.isdigit() else rest
        http_head, _, body = block.partition(self.HEADER_END)
        http_lines = http_head.split(self.LINE_END)
        status_line = http_lines[0].split(b" ")
        status = int(status_line[1]) if len(status_line) > 1 and status_line[1].isdigit() else 0
        http = self._headers(http_lines[1:])
        if WarcHeader.CHUNKED in http.get(WarcHeader.TRANSFER_ENCODING, "").lower():
            body = self._dechunk(body)
        encoding = http.get(WarcHeader.CONTENT_ENCODING, "").lower()
        if WarcHeader.GZIP in encoding or WarcHeader.DEFLATE in encoding:
            body = self._inflated(body)
        self.logger.debug("A Common Crawl record read: HTTP %d, %d bytes.", status, len(body))
        return status, body

    def _unwrapped(self, response: Response) -> Response:
        """Turn the WARC record of a capture into the capture itself, its URL the capture key.

        Args:
            response (Response): The record, cut from its WARC file.

        Returns:
            Response: The captured response (HTTP 404 when the record holds no successful response).
        """
        key = self.RECORD_KEY.format(
            api=response.meta.get(CommonCrawlMeta.API),
            timestamp=response.meta.get(WaybackPriceMeta.TIMESTAMP),
            url=response.meta.get(WaybackPriceMeta.ORIGINAL),
        )
        payload = self._warc_payload(response.body) if response.status in (200, 206) else None
        if payload is None or payload[0] != 200:
            self.logger.warning(
                "The Common Crawl record of %s (HTTP %s) holds no successful response.", key, response.status
            )
        status, body = payload if payload and payload[0] == 200 else (404, b"")
        return Response(
            url=key,
            content=body,
            status=status,
            reason="OK",
            cookies={},
            headers={},
            request_headers={},
            meta=dict(response.meta),
        )

    def _nearest(self, rows: List[Dict[str, JsonValue]], timestamp: str) -> Optional[Dict[str, JsonValue]]:
        """Pick the capture nearest in time to a capture.

        Args:
            rows (List[Dict[str, JsonValue]]): The captures of a URL.
            timestamp (str): The timestamp it should be near.

        Returns:
            Optional[Dict[str, JsonValue]]: The nearest capture, `None` without any.
        """
        self.logger.debug("Picking the row nearest to %s among %d rows.", timestamp, len(rows))
        wanted = self._day(timestamp)
        dated: List[Tuple[int, Dict[str, JsonValue]]] = []
        for row in rows:
            day = self._day(str(row.get(CommonCrawlField.TIMESTAMP) or ""))
            if day is not None and wanted is not None:
                dated.append((abs((day - wanted).days), row))
        self.logger.debug("%d of the %d rows are dated.", len(dated), len(rows))
        return min(dated, key=lambda pair: pair[0])[1] if dated else None

    def _follow_request(self, follow: Request, chain: str, timestamp: str) -> Optional[Request]:
        """Request the URL index of a page a capture leads to, in the capture's crawl.

        Args:
            follow (Request): The live crawler's request of the page.
            chain (str): The capture it was reached from (its key names its crawl's URL index).
            timestamp (str): The timestamp of that capture.

        Returns:
            Optional[Request]: The index request, `None` for a page asked by POST (never archived).
        """
        options: Dict[str, JsonValue] = getattr(follow, "_session_kwargs", {})
        if options.get("json") is not None or str(options.get("method") or self.GET_METHOD) != self.GET_METHOD:
            self.logger.debug("The page %s is asked by POST: it cannot be archived.", follow.url)
            return None
        api = chain.split("?")[0]
        meta: Dict[str, JsonValue] = {
            CommonCrawlMeta.STAGE: CommonCrawlMeta.FOLLOW_INDEX.value,
            CommonCrawlMeta.API: api,
            ArchivedSourceMeta.CHAIN: chain,
            ArchivedSourceMeta.LIVE_META: dict(follow.meta),
            ArchivedSourceMeta.CALLBACK: getattr(follow.callback, "__name__", self.READER),
            WaybackPriceMeta.TIMESTAMP: timestamp,
        }
        return Request(
            self._index_url(api, follow.url, ArchiveMatch.EXACT, None, self.config.common_crawl.max_captures),
            sid=self._http_session_id(),
            callback=self._follow_index,
            priority=self.FOLLOW_PRIORITY,
            meta=meta,
            dont_filter=True,
        )

    async def _follow_index(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Request the capture of a page a capture leads to nearest to that capture, or count it missing.

        Args:
            response (Response): The URL index answer of the page (404 without capture).

        Yields:
            AsyncGenerator[Union[PriceItem, Request]]: The WARC record request, or the prices of the capture it was reached from when
                it was its last page and it has no capture.
        """
        chain = str(response.meta.get(ArchivedSourceMeta.CHAIN) or "")
        rows = self._rows(response) if response.status == 200 else []
        nearest = self._nearest(rows, str(response.meta.get(WaybackPriceMeta.TIMESTAMP) or ""))
        meta: Dict[str, JsonValue] = {
            ArchivedSourceMeta.CHAIN: chain,
            ArchivedSourceMeta.LIVE_META: response.meta.get(ArchivedSourceMeta.LIVE_META),
            ArchivedSourceMeta.CALLBACK: response.meta.get(ArchivedSourceMeta.CALLBACK),
            CommonCrawlMeta.API: response.meta.get(CommonCrawlMeta.API),
        }
        request = self._record_request(nearest, meta, follow=True) if nearest else None
        if request is not None:
            yield request
            return
        self.logger.debug("Common Crawl has no capture of a page of %s in its crawl.", chain)
        missing = Response(
            url=str(response.url),
            content=b"",
            status=404,
            reason="Not Found",
            cookies={},
            headers={},
            request_headers={},
            meta=meta,
        )
        async for item in super()._read_follow_up(missing):
            yield item

    async def _read_follow_up(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Replay the WARC record of a page a capture leads to.

        Args:
            response (Response): The record, cut from its WARC file.

        Yields:
           AsyncGenerator[Union[PriceItem, Request]]: The requests of the pages it leads to, then the prices of the capture it was
                reached from once its last page is read.
        """
        async for item in super()._read_follow_up(self._unwrapped(response)):
            yield item

    async def _read_capture(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Read the WARC record of a capture of a page, or replay the one of a source.

        Args:
            response (Response): The record, cut from its WARC file.

        Yields:
            AsyncGenerator[Union[PriceItem, Request]]: The prices of the capture, and the requests of the pages it leads to.
        """
        capture = self._unwrapped(response)
        if capture.status != 200:
            return
        prices = 0
        async for item in super()._read_capture(capture):
            prices += 0 if isinstance(item, Request) else 1
            yield item
        if response.meta.get(ArchivedSourceMeta.KIND) == ArchiveKind.PAGE.value:
            self.logger.info(
                "%s %s captured %s by Common Crawl: %d prices.",
                self.price_provider.value,
                response.meta.get(WaybackPriceMeta.ORIGINAL),
                self._day(str(response.meta.get(WaybackPriceMeta.TIMESTAMP) or "")),
                prices,
            )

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
        """Load the live crawler's price requests, then request the crawl list.

        Yields:
            AsyncGenerator[Request]: The crawl list request.
        """
        self._index_done()
        await self._load_templates()
        meta: Dict[str, JsonValue] = {CommonCrawlMeta.STAGE: CommonCrawlMeta.COLLECTIONS.value}
        self.logger.info("Reading the Common Crawl crawl list for %d %s targets.", len(self.targets), self.name)
        yield Request(
            self.config.common_crawl.collinfo_url,
            sid=self._http_session_id(),
            priority=self.PRIMARY_PRIORITY,
            meta=meta,
        )

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Follow the crawl list or a URL index (the captures are read by `_read_capture`).

        Args:
            response (Response): The crawl list or a URL index answer.

        Yields:
            AsyncGenerator[Union[Dict[str, JsonValue], Request]]: The URL index requests of every target, or the WARC record requests.
        """
        stage = response.meta.get(CommonCrawlMeta.STAGE)
        if response.status == 404 and stage == CommonCrawlMeta.INDEX.value:
            self.logger.debug("No Common Crawl capture of %s.", response.meta.get(WaybackPriceMeta.SERVICE))
            return
        if response.status != 200:
            self.logger.warning("Common Crawl answered %s for %s: skipped.", response.status, response.url)
            return
        requests = (
            self._index_requests(response)
            if stage == CommonCrawlMeta.COLLECTIONS.value
            else self._record_requests(response)
        )
        for request in requests:
            yield request
