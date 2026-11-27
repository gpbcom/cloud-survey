from __future__ import annotations

# Standard Library Imports.
import asyncio
import json
import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Set, Tuple, Union
from urllib.parse import urlencode

# Third Party Imports.
from pydantic import JsonValue
from scrapling.fetchers import FetcherSession
from scrapling.spiders import Request, Response
from scrapling.spiders.session import SessionManager

# First Party Imports.
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from crawler.archive.wayback_survey.enums import CdxField, CdxParameter
from crawler.cloud.base import BaseCloudCrawler, PriceItem
from crawler.tls.ca_bundle import CaBundle
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveMatch, ArchiveParser
from models.cloud.enums import CloudProvider, PriceFactKind, PriceModel, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice


class WaybackPriceCrawler(BaseCloudCrawler):
    """Read the past prices of a provider's pricing pages from their Internet Archive captures.

    Attributes:
        CALLBACK (ClassVar[str]): The call wrapping the data of a price script.
        UNQUOTED_KEY (ClassVar[re.Pattern[str]]): An unquoted object key of a price script, quoted to read it as JSON.
        CAPTURE_URL (ClassVar[str]): The raw capture of a URL at a time (`id_`: the page as archived, no banner).
        CAPTURE_KEY (ClassVar[re.Pattern[str]]): The timestamp and the URL of a capture, read from its address.
        PAGE_PREFIX (ClassVar[re.Pattern[str]]): The scheme and `www.` of a URL, left out of the key of its page.
        TRACKING (ClassVar[re.Pattern[str]]): The tracking parameters of a query (`utm_source`, `gclid`...), left out
            of the key of its page: a page captured under such variants is read once.
        SCHEME (ClassVar[re.Pattern[str]]): The scheme of a URL, left out of the service of a listed page.
        SERVICE_LENGTH (ClassVar[int]): The longest service name stored: a page with a longer URL is not read.
        TIMESTAMP_FORMAT (ClassVar[str]): The format of the day of a capture timestamp.
        SOURCE_KIND (ClassVar[PriceSourceKind]): The source kind of the prices read from a page capture.
        SETTLED_SERVICE_KEY, SETTLED_DAY_KEY (ClassVar[str]): The item keys of the service and day of a settled
            snapshot (an item of kind `settled`).
        name (str): The crawler name.
        catalogue_url (ClassVar[str]): The Internet Archive host.
        lazy_browser (ClassVar[bool]): The stealth browser is only started when a request uses it (never here).
        config (ArchiveConfig): The capture index, the politeness and the step between captures.
        targets (List[ArchiveTarget]): The pricing pages read (exact targets, and prefix targets whose pages are
            listed first).
        done (Dict[str, int]): The captures already read, with the prices each gave (skipped).
        bounds (Dict[Tuple[str, str], Optional[date]]): For each capture requested, by service and day, the day of
            the next capture of its page already merged (where its snapshot stops changing the history).
        read_days (Dict[str, Set[str]]): The days (`YYYYMMDD`) already read of each page, by page key.
        merged_days (Dict[str, List[str]]): The days already read of each page that gave prices, in order.
        pending_captures (Dict[Tuple[str, str], int]): The captures requested of each snapshot (service and day) and
            not read yet.
        snapshot_sources (Dict[Tuple[str, str], List[str]]): The captures read of each snapshot, by their key in
            `price_reads`.
        captures (int): The captures read so far.

    Notes:
        - Per page, with `wayback_step_months` 0, every successful capture whose content changed is read, at most
          one a day (the first). Otherwise the capture index gives one capture per month, and one per step is read
          (the first of each step). A day already read for the page is never read again.
        - A prefix target lists its pages first (up to `max_urls`, those containing its `contains` text), each
          then read as a page of its own, its service its URL without scheme.
        - A capture is read by the page reader of the live crawls (`_product_page_prices`, its text when it has no
          price table) under the page's own URL, so its keys are those a live read of the page gives. Each price is
          marked `wayback`, its source the capture, `captured` its day.
        - A page whose prices load from scripts gives none: its price files are other targets (`files`).
        - The captures are read one at a time, `request_delay_ms` apart: the archive answers a faster pace with `429`
          (too many requests), each one costing a `retry_wait_s` wait.
        - Once the last capture requested of a snapshot is read, a `settled` item follows its prices in the stream
          (one callback sends its items in order), so the backfill merges it and records its captures at once: an
          interrupted run loses only the snapshots still being read. A snapshot whose capture failed never settles,
          and is merged when the target ends.
    """

    CALLBACK: ClassVar[str] = "callback("
    UNQUOTED_KEY: ClassVar[re.Pattern[str]] = re.compile(r"([{,])\s*([A-Za-z_][A-Za-z0-9_]*)\s*:")
    CAPTURE_URL: ClassVar[str] = "https://web.archive.org/web/{timestamp}id_/{url}"
    CAPTURE_KEY: ClassVar[re.Pattern[str]] = re.compile(r"/web/(\d{8,14})id_/(.+)$")
    PAGE_PREFIX: ClassVar[re.Pattern[str]] = re.compile(r"^(?:[a-z]+://)?(?:www\.)?")
    TRACKING: ClassVar[re.Pattern[str]] = re.compile(r"^(?:utm_[a-z_]*|gclid|fbclid|msclkid|mc_cid|mc_eid|_ga|ref)=")
    SCHEME: ClassVar[re.Pattern[str]] = re.compile(r"^[a-z]+://", re.IGNORECASE)
    SERVICE_LENGTH: ClassVar[int] = 300
    TIMESTAMP_FORMAT: ClassVar[str] = "%Y%m%d"
    SOURCE_KIND: ClassVar[PriceSourceKind] = PriceSourceKind.WAYBACK
    SETTLED_SERVICE_KEY: ClassVar[str] = "service"
    SETTLED_DAY_KEY: ClassVar[str] = "day"
    name = "wayback-prices"
    catalogue_url: ClassVar[str] = "https://web.archive.org/"
    lazy_browser: ClassVar[bool] = True

    def __init__(
        self,
        provider: CloudProvider,
        targets: List[ArchiveTarget],
        config: ArchiveConfig,
        done: Optional[Dict[str, int]] = None,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
    ) -> None:
        """Initialize the crawler.

        Args:
            provider (CloudProvider): The provider of the pages.
            targets (List[ArchiveTarget]): The pricing pages read.
            config (ArchiveConfig): The capture index, the politeness and the step between captures.
            done (Optional[Dict[str, int]]): The captures already read, with the prices each gave (skipped).
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.config = config
        self.targets = targets
        self.done = done if done is not None else {}
        self.bounds: Dict[Tuple[str, str], Optional[date]] = {}
        self.read_days: Dict[str, Set[str]] = {}
        self.merged_days: Dict[str, List[str]] = {}
        self.pending_captures: Dict[Tuple[str, str], int] = {}
        self.snapshot_sources: Dict[Tuple[str, str], List[str]] = {}
        self.price_provider = provider
        self.download_delay = config.request_delay_ms / 1000
        self.concurrent_requests = 1
        self.max_blocked_retries = config.max_retries
        self.captures = 0
        self.logger.setLevel(self.PRICE_LOG_LEVEL)
        self.logger.info(
            "The %s archive crawl logs at %s and above.", self.name, logging.getLevelName(self.PRICE_LOG_LEVEL)
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _http_session_id(self) -> str:
        """Get the identifier of the HTTP session.

        Returns:
            str: The session identifier.
        """
        return f"{self.name}-http"

    def _page_key(self, url: str) -> str:
        """Get the key of a page: its lower-case URL without scheme, `www.`, port, closing slash or tracking parameters.

        Args:
            url (str): The URL, with or without scheme.

        Returns:
            str: The key shared by every capture of the page.
        """
        key = self.PAGE_PREFIX.sub("", url.strip().lower()).replace("&amp;", "&")
        key, _, query = key.partition("?")
        kept = "&".join(part for part in query.split("&") if part and not self.TRACKING.match(part))
        host, _, path = key.partition("/")
        page = f"{host.split(':')[0]}/{path}".rstrip("/")
        return f"{page}?{kept}" if kept else page

    def _index_done(self) -> None:
        """Sort the captures already read by page: the days read, and those which gave prices."""
        for key, prices in self.done.items():
            found = self.CAPTURE_KEY.search(key)
            if found is None:
                continue
            page, day = self._page_key(found.group(2)), found.group(1)[:8]
            self.read_days.setdefault(page, set()).add(day)
            if prices:
                self.merged_days.setdefault(page, []).append(day)
        for days in self.merged_days.values():
            days.sort()
        self.logger.debug("%d captures already read over %d pages.", len(self.done), len(self.read_days))

    def _index_query(self, url: str) -> str:
        """Build the capture index query of a page: its successful captures, every changed one or one a month.

        Args:
            url (str): The page.

        Returns:
            str: The CDX request URL.
        """
        self.logger.debug("Building the CDX index query of %s.", url)
        collapse = CdxField.DIGEST if self.config.wayback_step_months == 0 else CdxField.MONTH
        parameters: List[Tuple[str, str]] = [
            (CdxParameter.URL, url),
            (CdxParameter.OUTPUT, CdxField.JSON),
            (CdxParameter.FILTER, CdxField.STATUS_OK),
            (CdxParameter.FIELDS, f"{CdxField.TIMESTAMP},{CdxField.ORIGINAL}"),
            (CdxParameter.COLLAPSE, collapse),
        ]
        return f"{self.config.cdx_url}?{urlencode(parameters)}"

    def _listing_query(self, target: ArchiveTarget) -> str:
        """Build the query listing the pages under a prefix: one row per distinct URL successfully captured.

        Args:
            target (ArchiveTarget): The prefix target.

        Returns:
            str: The CDX request URL.
        """
        self.logger.debug("Building the CDX listing query of %s (match %s).", target.url, target.match)
        parameters: List[Tuple[str, str]] = [
            (CdxParameter.URL, target.url),
            (CdxParameter.MATCH_TYPE, ArchiveMatch.PREFIX.value),
            (CdxParameter.OUTPUT, CdxField.JSON),
            (CdxParameter.FILTER, CdxField.STATUS_OK),
            (CdxParameter.FIELDS, f"{CdxField.URLKEY},{CdxField.TIMESTAMP},{CdxField.ORIGINAL}"),
            (CdxParameter.COLLAPSE, CdxField.URLKEY),
            (CdxParameter.LIMIT, str(self.config.max_urls)),
        ]
        if target.contains:
            parameters.append((CdxParameter.FILTER, CdxField.ORIGINAL_CONTAINS.format(text=target.contains)))
        return f"{self.config.cdx_url}?{urlencode(parameters)}"

    def _index_request(self, url: str, service: str, parser: str, until: Optional[str]) -> Request:
        """Request the capture index of a page.

        Args:
            url (str): The page.
            service (str): The service of its prices.
            parser (str): How its captures are read.
            until (Optional[str]): The last day of its captures read (`YYYYMMDD`), `None` for every one.

        Returns:
            Request: The capture index request.
        """
        meta: Dict[str, JsonValue] = {
            WaybackPriceMeta.STAGE: WaybackPriceMeta.INDEX.value,
            WaybackPriceMeta.SERVICE: service,
            WaybackPriceMeta.PARSER: parser,
            WaybackPriceMeta.UNTIL: until,
        }
        return Request(self._index_query(url), sid=self._http_session_id(), priority=self.PRIMARY_PRIORITY, meta=meta)

    def _picked(self, rows: List[List[JsonValue]]) -> List[Tuple[str, str]]:
        """Pick the captures read: the first of each day, or the first of each step of months.

        Args:
            rows (List[List[JsonValue]]): The captures (timestamp, original URL), the oldest first.

        Returns:
            List[Tuple[str, str]]: The captures read, as (timestamp, original URL).
        """
        captures = [(str(row[0]), str(row[1])) for row in rows if len(row) > 1 and str(row[0])[:8].isdigit()]
        if not captures:
            self.logger.warning("None of the %d CDX rows is a dated capture.", len(rows))
            return []
        origin = int(captures[0][0][:4]) * 12 + int(captures[0][0][4:6])
        months = self.config.wayback_step_months
        picked: Dict[int, Tuple[str, str]] = {}
        for timestamp, original in captures:
            step = (
                int(timestamp[:8])
                if months == 0
                else (int(timestamp[:4]) * 12 + int(timestamp[4:6]) - origin) // months
            )
            picked.setdefault(step, (timestamp, original))
        self.logger.debug("Picked %d of %d captures with a %d-month step.", len(picked), len(captures), months)
        return [picked[step] for step in sorted(picked)]

    def _next_merged(self, page: str, day: str) -> Optional[date]:
        """Find the next day of a page already merged after a day.

        Args:
            page (str): The page key.
            day (str): The day (`YYYYMMDD`).

        Returns:
            Optional[date]: The first later day whose capture gave prices, `None` when there is none.
        """
        later = next((merged for merged in self.merged_days.get(page, []) if merged > day), None)
        return datetime.strptime(later, self.TIMESTAMP_FORMAT).date() if later else None

    def _capture_requests(self, response: Response) -> List[Request]:
        """Request the captures of a page picked from its capture index.

        Args:
            response (Response): The capture index of the page.

        Returns:
            List[Request]: One request per capture of a day not read yet.
        """
        body = response.body.decode("utf-8", errors="replace").strip()
        document = self._json_body(response) if body else []
        rows = [row for row in document[1:] if isinstance(row, list)] if isinstance(document, list) else []
        service = str(response.meta.get(WaybackPriceMeta.SERVICE) or "")
        requests: List[Request] = []
        until = str(response.meta.get(WaybackPriceMeta.UNTIL) or "")
        for timestamp, original in self._picked(rows):
            day, page = timestamp[:8], self._page_key(original)
            url = self.CAPTURE_URL.format(timestamp=timestamp, url=original)
            if (until and day > until) or url in self.done or day in self.read_days.get(page, set()):
                continue
            self.read_days.setdefault(page, set()).add(day)
            snapshot = (service, datetime.strptime(day, self.TIMESTAMP_FORMAT).date().isoformat())
            self.bounds[snapshot] = self._next_merged(page, day)
            self.pending_captures[snapshot] = self.pending_captures.get(snapshot, 0) + 1
            if self.pending_captures[snapshot] > 1:
                self.logger.debug("%d captures of %s on %s requested.", self.pending_captures[snapshot], *snapshot)
            meta: Dict[str, JsonValue] = {
                WaybackPriceMeta.STAGE: WaybackPriceMeta.CAPTURE.value,
                WaybackPriceMeta.TIMESTAMP: timestamp,
                WaybackPriceMeta.ORIGINAL: original,
                WaybackPriceMeta.SERVICE: service,
                WaybackPriceMeta.PARSER: response.meta.get(WaybackPriceMeta.PARSER),
            }
            requests.append(
                Request(
                    url,
                    sid=self._http_session_id(),
                    callback=self._read_capture,
                    priority=self.PRIMARY_PRIORITY,
                    meta=meta,
                )
            )
        self.logger.info("%d %s captures of %s to read.", len(requests), self.price_provider.value, service)
        return requests

    def _listed_pages(self, response: Response) -> List[Request]:
        """Request the capture index of each page listed under a prefix.

        Args:
            response (Response): The listing of the prefix.

        Returns:
            List[Request]: One capture index request per distinct page.
        """
        body = response.body.decode("utf-8", errors="replace").strip()
        document = self._json_body(response) if body else []
        rows = [row for row in document[1:] if isinstance(row, list)] if isinstance(document, list) else []
        parser = str(response.meta.get(WaybackPriceMeta.PARSER) or ArchiveParser.PAGE.value)
        until = response.meta.get(WaybackPriceMeta.UNTIL)
        seen: Set[str] = set()
        requests: List[Request] = []
        for row in rows:
            original = str(row[2]) if len(row) > 2 else ""
            page = self._page_key(original)
            service = self.SCHEME.sub("", original.split("#")[0])
            if not original or page in seen:
                continue
            seen.add(page)
            if len(service) > self.SERVICE_LENGTH:
                self.logger.warning("The page %s has too long a URL to name its service: not read.", original)
                continue
            requests.append(self._index_request(original, service, parser, str(until) if until else None))
        self.logger.info("%d %s pages listed under %s.", len(requests), self.price_provider.value, response.url)
        return requests

    def _list(self, value: JsonValue) -> List[JsonValue]:
        """Read a JSON value as a list.

        Args:
            value (JsonValue): The value.

        Returns:
            List[JsonValue]: The value, an empty list when it is not a list.
        """
        return value if isinstance(value, list) else []

    def _script_prices(self, script: str, meta: Dict[str, JsonValue]) -> List[ServicePrice]:
        """Read the EC2 price script of the former AWS pricing pages: one price per region, size and system.

        Args:
            script (str): The script, `callback({vers:..., config:{regions:[...]}})` with unquoted keys.
            meta (Dict[str, JsonValue]): The meta of the capture read as a page (its service).

        Returns:
            List[ServicePrice]: The hourly on-demand prices, keyed `legacy/ec2/{region}/{size}/{system}`, with their
                vCPU and memory, marked as a `RunInstances` price of a shared tenancy (the plain machines of the
                compute index).
        """
        start, end = script.find(self.CALLBACK), script.rfind(")")
        if start < 0 or end <= start:
            self.logger.warning("The AWS price script holds no callback: no price read.")
            return []
        try:
            data: JsonValue = json.loads(self.UNQUOTED_KEY.sub(r'\1"\2":', script[start + len(self.CALLBACK) : end]))
        except json.JSONDecodeError as e:
            self.logger.warning("The AWS price script is not readable: %s", e)
            return []
        prices: List[ServicePrice] = []
        config = self._as_object(self._as_object(data).get("config"))
        for region_entry in self._list(config.get("regions")):
            region_object = self._as_object(region_entry)
            name = str(region_object.get("region") or "")
            region = self.config.legacy_regions.get(name, name)
            for family in self._list(region_object.get("instanceTypes")):
                for size in self._list(self._as_object(family).get("sizes")):
                    entry = self._as_object(size)
                    for column in self._list(entry.get("valueColumns")):
                        value = self._as_object(column)
                        system = str(value.get("name") or "")
                        fact = self._price_fact(
                            {
                                "sku_key": f"legacy/ec2/{region}/{entry.get('size')}/{system}",
                                "service": meta.get(self.PRODUCT_PAGE_META),
                                "family": "Compute Instance",
                                "region": region,
                                "instance_type": entry.get("size"),
                                "vcpu": entry.get("vCPU"),
                                "memory_gib": entry.get("memoryGiB"),
                                "os": "Linux" if system == "linux" else system,
                                "attributes": {
                                    "operation": "RunInstances",
                                    "Tenancy": "Shared",
                                    "legacy": "ec2-script",
                                },
                                "unit": PriceUnit.HOUR,
                                "unit_raw": "perhr",
                                "price": self._as_object(value.get("prices")).get("USD"),
                                "currency": "USD",
                                "model": PriceModel.ON_DEMAND,
                                "term": PriceTerm.NONE,
                                "source_url": self.catalogue_url,
                                "source_kind": self.SOURCE_KIND,
                            }
                        )
                        if fact is not None:
                            prices.append(fact)
        self.logger.debug("%d prices in the AWS price script.", len(prices))
        return prices

    def _capture_prices(self, response: Response) -> List[ServicePrice]:
        """Read the prices of a capture, as the live page reader reads the page.

        Args:
            response (Response): The raw capture.

        Returns:
            List[ServicePrice]: Its prices, marked as read from the capture.
        """
        timestamp = str(response.meta.get(WaybackPriceMeta.TIMESTAMP) or "")
        original = str(response.meta.get(WaybackPriceMeta.ORIGINAL) or "")
        try:
            day = datetime.strptime(timestamp[:8], self.TIMESTAMP_FORMAT).date()
        except ValueError:
            self.logger.warning("The capture %s has a malformed timestamp %r: skipped.", response.url, timestamp)
            return []
        page = Response(
            url=original,
            content=response.body,
            status=response.status,
            reason="OK",
            cookies={},
            headers={},
            request_headers={},
            meta={self.PRODUCT_PAGE_META: response.meta.get(WaybackPriceMeta.SERVICE)},
        )
        match ArchiveParser(str(response.meta.get(WaybackPriceMeta.PARSER) or ArchiveParser.PAGE.value)):
            case ArchiveParser.AWS_EC2_SCRIPT:
                facts = self._script_prices(response.body.decode("utf-8", errors="replace"), page.meta)
            case _:
                facts = list(self._product_page_prices(page)) or list(self._page_text_prices(page))
        return [
            fact.model_copy(update={"source_kind": self.SOURCE_KIND, "source_url": str(response.url), "captured": day})
            for fact in facts
        ]

    def _settled(self, snapshot: Tuple[str, str]) -> List[PriceItem]:
        """Count a capture of a snapshot as read, and settle the snapshot once its last capture is.

        Args:
            snapshot (Tuple[str, str]): The service and day (ISO) of the capture.

        Returns:
            List[PriceItem]: The `settled` item of the snapshot when no capture of it is left to read, else none (and
                none for a snapshot whose captures were not counted: it is merged when the target ends).
        """
        if snapshot not in self.pending_captures:
            self.logger.debug(
                "The snapshot %s of %s was not counted: merged with its target.", snapshot[1], snapshot[0]
            )
            return []
        left = self.pending_captures[snapshot] - 1
        if left > 0:
            self.pending_captures[snapshot] = left
            self.logger.debug("%d captures of %s on %s left to read.", left, snapshot[0], snapshot[1])
            return []
        del self.pending_captures[snapshot]
        self.logger.debug("The snapshot of %s on %s is settled.", snapshot[0], snapshot[1])
        return [
            {
                self.PRICE_KIND_KEY: PriceFactKind.SETTLED.value,
                self.SETTLED_SERVICE_KEY: snapshot[0],
                self.SETTLED_DAY_KEY: snapshot[1],
            }
        ]

    async def _read_capture(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Stream the prices of a capture, as price items, and record the capture as read.

        Args:
            response (Response): The raw capture.

        Yields:
            Union[PriceItem, Request]: Each price of the capture, then the `settled` item of its snapshot when it was
                the last capture of it to read.
        """
        timestamp = str(response.meta.get(WaybackPriceMeta.TIMESTAMP) or "")
        service = str(response.meta.get(WaybackPriceMeta.SERVICE) or "")
        try:
            snapshot = (service, datetime.strptime(timestamp[:8], self.TIMESTAMP_FORMAT).date().isoformat())
        except ValueError:
            self.logger.debug("The capture timestamp %r is not a date.", timestamp)
            snapshot = (service, "")
        if not snapshot[1]:
            self.logger.warning(
                "The capture %s has a malformed timestamp %r: it never settles.", response.url, timestamp
            )
        if response.status != 200:
            self.logger.warning("The archive answered %s for the capture %s: skipped.", response.status, response.url)
            for item in self._settled(snapshot):
                yield item
            return
        prices = self._capture_prices(response)
        self.captures += 1
        self._record_price_source(str(response.url), len(prices), version=timestamp)
        self.snapshot_sources.setdefault(snapshot, []).append(str(response.url))
        self.logger.debug("%d prices in the capture %s.", len(prices), response.url)
        for fact in prices:
            yield self._price_item(fact)
        for item in self._settled(snapshot):
            yield item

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
        CaBundle(logger=self.logger).install()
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

    async def on_close(self) -> None:
        """Log the summary."""
        await super().on_close()
        self.logger.info("%s captures read for %s.", self.captures, self.price_provider.value)

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the capture index of every page, and the listing of every prefix.

        Yields:
            Request: One capture index request per exact target, one listing request per prefix target.
        """
        self._index_done()
        self.logger.info("Requesting the archive indexes of %d targets.", len(self.targets))
        for target in self.targets:
            until = target.until.strftime(self.TIMESTAMP_FORMAT) if target.until else None
            if target.match is ArchiveMatch.PREFIX:
                meta: Dict[str, JsonValue] = {
                    WaybackPriceMeta.STAGE: WaybackPriceMeta.LISTING.value,
                    WaybackPriceMeta.PARSER: target.parser.value,
                    WaybackPriceMeta.UNTIL: until,
                }
                yield Request(
                    self._listing_query(target), sid=self._http_session_id(), priority=self.PRIMARY_PRIORITY, meta=meta
                )
            else:
                yield self._index_request(target.url, target.service or target.url, target.parser.value, until)

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Follow a prefix listing or the capture index of a page (its captures are read by `_read_capture`).

        Args:
            response (Response): The listing or the capture index.

        Yields:
            Union[Dict[str, JsonValue], Request]: The capture index requests of the pages listed, or the capture
                requests.
        """
        if response.status != 200:
            self.logger.warning("The archive answered %s for %s: skipped.", response.status, response.url)
            return
        listing = response.meta.get(WaybackPriceMeta.STAGE) == WaybackPriceMeta.LISTING.value
        for request in self._listed_pages(response) if listing else self._capture_requests(response):
            yield request
