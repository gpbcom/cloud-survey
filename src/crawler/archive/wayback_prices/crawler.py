from __future__ import annotations

# Standard Library Imports.
import ast
import asyncio
import html
import json
import logging
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, FrozenSet, List, Optional, Set, Tuple, Union
from urllib.parse import unquote, urlencode, urljoin

# Third Party Imports.
from pydantic import JsonValue
from scrapling.fetchers import AsyncFetcher, FetcherSession
from scrapling.spiders import Request, Response
from scrapling.spiders.session import SessionManager

# First Party Imports.
from crawler.archive.wayback_prices.aliyun_detail import AliyunDetailReader
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from crawler.archive.wayback_survey.enums import CdxField, CdxParameter
from crawler.cloud.base import BaseCloudCrawler, PriceItem
from crawler.tls.ca_bundle import CaBundle
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveKind, ArchiveMatch, ArchiveParser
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
        TRACKING (ClassVar[re.Pattern[str]]): The tracking parameters of a query (`utm_source`, `gclid`, Alibaba's
            `spm`, `scm`, `aly_as` and `usercode`, Tencent's `from_qcintl`, Volcano Engine's `_vtm_`...), left out of
            the key and of the service of its page: the captures of every such variant are its page's, read once a
            day.
        SCHEME (ClassVar[re.Pattern[str]]): The scheme of a URL, left out of the service of a listed page.
        SERVICE_LENGTH (ClassVar[int]): The longest service name stored: a page with a longer URL is not read.
        TIMESTAMP_FORMAT (ClassVar[str]): The format of the day of a capture timestamp.
        SOURCE_KIND (ClassVar[PriceSourceKind]): The source kind of the prices read from a page capture.
        SETTLED_SERVICE_KEY, SETTLED_DAY_KEY (ClassVar[str]): The item keys of the service and day of a settled
            snapshot (an item of kind `settled`).
        FRAME_ELEMENT (ClassVar[re.Pattern[str]]): A frame of a page (`<devsite-iframe>`, the Google pricing pages of
            2020 to 2022), holding a price table served apart.
        FRAME_SOURCE (ClassVar[re.Pattern[str]]): The address of a frame.
        FRAME_BODY (ClassVar[re.Pattern[str]]): The body of a frame, spliced into its page.
        FRAME_DRIFT_DAYS (ClassVar[int]): The most days between the capture of a page and the capture of a frame the
            archive gives for it (its nearest): a farther one is another time's table, not read.
        FRAME_TIMEOUT_S (ClassVar[int]): How long a frame capture may take.
        FRAME_INDEX_LIMIT (ClassVar[int]): The most frame addresses a frame index lists: a longer one is cut, so not
            trusted (every frame is then asked).
        BUSY_STATUSES (ClassVar[FrozenSet[int]]): The answers of a busy archive, asked again after `retry_wait_s`.
        PRICING_TABLE (ClassVar[re.Pattern[str]]): A pricing table drawn by a page script from its `layout` (a Python
            literal of rows and cells: the Google pricing pages of 2023 and 2024), rendered as a table to read it.
        PRICING_REGIONS (ClassVar[Tuple[str, ...]]): The regions of such a table read first (Iowa, the pages'
            default), else the first stated.
        PRICING_PRICE (ClassVar[re.Pattern[str]]): The price placeholder of a cell format, with its divisor if any
            (`%{price/730}%`, a monthly price shown per hour).
        PRICING_RATE (ClassVar[str]): The rate placeholder of a cell format, shown as `PRICING_RATE_SHOWN`.
        PRICING_RATE_SHOWN (ClassVar[str]): The rate the pages show by default (their prices are hourly).
        PRICING_CURRENCY (ClassVar[str]): The currency sign written before a price (the tables are in US dollars).
        PRICING_FORMAT (ClassVar[str]): The format of a price cell stating none: the page shows it at its rate (the
            instance and commitment columns of 2024, per hour, as the later captures write them).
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
        frame_indexes (Dict[str, FrozenSet[str]]): The frame addresses the archive holds, by the prefix their page's
            frames share (asked once a run).
        listed_services (Set[str]): The services of the pages listed under the prefix targets and read, each also
            under its URL without scheme (the name a variant's prices had before its tracking parameters were left
            out): the backfill ends their rows at a target's `until`.

    Notes:
        - Per page, with `wayback_step_months` 0, every successful capture whose content changed is read, at most
          one a day (the first). Otherwise the capture index gives one capture per month, and one per step is read
          (the first of each step). A day already read for the page is never read again.
        - A prefix target lists its pages first (up to `max_urls`, those containing its `contains` text), each
          then read as a page of its own, its service its URL without scheme nor tracking parameters. Each spelling
          listed (one per URL key of the archive) has its capture index read, so that the days captured under a
          variant only are read too, under the page's service and key. The pages its `exclude` patterns find
          are left out, and so are, under a `page` target, the static assets (`asset_extensions`: scripts, styles,
          fonts, images), which hold no price.
        - A page key is read with its escapes decoded (`%5C`, `%D1%82`), so that a capture recorded under its
          escaped address (as the archive answered it) is the capture listed under the raw one.
        - A capture is read by the page reader of the live crawls (`_product_page_prices`, its text when it has no
          price table) under the page's own URL, so its keys are those a live read of the page gives. Each price is
          marked `wayback`, its source the capture, `captured` its day.
        - A page whose prices load from scripts gives none: its price files are other targets (`files`).
        - A page holding frames is read with their tables spliced in place, each frame fetched from the archive at the
          page's capture time (its nearest capture, `FRAME_DRIFT_DAYS` at most away), so its prices have the page's
          keys and headings. A pricing table drawn from a script layout is rendered as a table first. A frame the
          archive cannot give leaves the page's own prices. Only the frames the capture index lists are asked (one
          index query per folder of frames and run): the archive answers `404` for the others whatever the time, and
          asking them would only slow the crawl.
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
    TRACKING: ClassVar[re.Pattern[str]] = re.compile(
        r"^(?:utm_[a-z_]*|gclid|fbclid|msclkid|mc_cid|mc_eid|_ga|ref|spm|scm|aly_as|usercode|from_qcintl|_vtm_)="
    )
    SCHEME: ClassVar[re.Pattern[str]] = re.compile(r"^[a-z]+://", re.IGNORECASE)
    SERVICE_LENGTH: ClassVar[int] = 300
    TIMESTAMP_FORMAT: ClassVar[str] = "%Y%m%d"
    SOURCE_KIND: ClassVar[PriceSourceKind] = PriceSourceKind.WAYBACK
    SETTLED_SERVICE_KEY: ClassVar[str] = "service"
    SETTLED_DAY_KEY: ClassVar[str] = "day"
    FRAME_ELEMENT: ClassVar[re.Pattern[str]] = re.compile(r"<devsite-iframe\b[^>]*>.*?</devsite-iframe>", re.S | re.I)
    FRAME_SOURCE: ClassVar[re.Pattern[str]] = re.compile(r"<iframe\b[^>]*\bsrc=[\"']([^\"']+)[\"']", re.I)
    FRAME_BODY: ClassVar[re.Pattern[str]] = re.compile(r"<body\b[^>]*>(.*)</body>", re.S | re.I)
    FRAME_DRIFT_DAYS: ClassVar[int] = 31
    FRAME_TIMEOUT_S: ClassVar[int] = 180
    FRAME_INDEX_LIMIT: ClassVar[int] = 20000
    BUSY_STATUSES: ClassVar[FrozenSet[int]] = frozenset({429, 500, 502, 503, 504})
    PRICING_TABLE: ClassVar[re.Pattern[str]] = re.compile(
        r"<cloudx-pricing-table\b[^>]*\blayout=\"([^\"]*)\"[^>]*>.*?</cloudx-pricing-table>", re.S | re.I
    )
    PRICING_REGIONS: ClassVar[Tuple[str, ...]] = ("uscentral1",)
    PRICING_PRICE: ClassVar[re.Pattern[str]] = re.compile(r"%\{price(?:/(\d+(?:\.\d+)?))?\}%")
    PRICING_RATE: ClassVar[str] = "%{rate}%"
    PRICING_RATE_SHOWN: ClassVar[str] = "hour"
    PRICING_CURRENCY: ClassVar[str] = "$"
    PRICING_FORMAT: ClassVar[str] = "%{price}% / %{rate}%"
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
        self.frame_indexes: Dict[str, FrozenSet[str]] = {}
        self.listed_services: Set[str] = set()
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
            url (str): The URL, with or without scheme, escaped or not.

        Returns:
            str: The key shared by every capture of the page, its path and each query parameter unescaped (one at a
                time, so that an escaped `&` or `=` stays in its parameter).
        """
        key = self.PAGE_PREFIX.sub("", url.strip().lower()).replace("&amp;", "&")
        key, _, query = key.partition("?")
        parts = (unquote(part).lower() for part in query.split("&"))
        kept = "&".join(part for part in parts if part and not self.TRACKING.match(part))
        host, _, path = key.partition("/")
        page = f"{host.split(':')[0]}/{unquote(path).lower()}".rstrip("/")
        return f"{page}?{kept}" if kept else page

    def _service(self, url: str) -> str:
        """Name the service of a page listed under a prefix: its URL without scheme, fragment or tracking parameters.

        Args:
            url (str): The URL listed.

        Returns:
            str: The service: the URL as listed when it has no tracking parameter, else without them, its case and
                other parameters kept (an HTML-escaped ampersand read as `&` to find the tracking parameters only).
        """
        listed = self.SCHEME.sub("", url.split("#")[0])
        address, _, query = listed.partition("?")
        parts = [part for part in query.split("&") if part]
        kept = [part for part in parts if not self.TRACKING.match(unquote(part).lower().removeprefix("amp;"))]
        if len(kept) == len(parts):
            return listed
        return f"{address}?{'&'.join(kept)}" if kept else address

    def _asset(self, page: str) -> bool:
        """Tell whether a page is a static asset: its file has an extension of `asset_extensions`.

        Args:
            page (str): The page key.

        Returns:
            bool: Whether the last part of its path ends with an asset extension (never for a site's root).
        """
        name = page.partition("?")[0].partition("/")[2].rpartition("/")[2]
        return "." in name and name.rpartition(".")[2] in self.config.asset_extensions

    def _skipped(self, page: str, target: Optional[ArchiveTarget]) -> bool:
        """Tell whether a page listed under a prefix target is never read.

        Args:
            page (str): The page key.
            target (Optional[ArchiveTarget]): The target listing it, `None` when unknown (every page read).

        Returns:
            bool: Whether the target excludes it, or it is a static asset listed under a `page` target.
        """
        if target is None:
            return False
        return target.excluded(page) or (target.kind is ArchiveKind.PAGE and self._asset(page))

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
            List[Request]: One capture index request per URL key listed (each spelling of a page), named by its page's
                service.
        """
        body = response.body.decode("utf-8", errors="replace").strip()
        document = self._json_body(response) if body else []
        rows = [row for row in document[1:] if isinstance(row, list)] if isinstance(document, list) else []
        parser = str(response.meta.get(WaybackPriceMeta.PARSER) or ArchiveParser.PAGE.value)
        until = response.meta.get(WaybackPriceMeta.UNTIL)
        key = response.meta.get(WaybackPriceMeta.TARGET)
        target = next((target for target in self.targets if target.key() == key), None)
        seen: Set[str] = set()
        requests: List[Request] = []
        skipped = 0
        for row in rows:
            original = str(row[2]) if len(row) > 2 else ""
            spelling = str(row[0]) if len(row) > 2 else original
            page, service = self._page_key(original), self._service(original)
            if not original or spelling in seen:
                continue
            seen.add(spelling)
            if self._skipped(page, target):
                skipped += 1
                continue
            if len(service) > self.SERVICE_LENGTH:
                self.logger.warning("The page %s has too long a URL to name its service: not read.", original)
                continue
            self.listed_services.update({service, self.SCHEME.sub("", original.split("#")[0])})
            requests.append(self._index_request(original, service, parser, str(until) if until else None))
        self.logger.info(
            "%d %s pages listed under %s, %d assets or excluded pages left out.",
            len(requests),
            self.price_provider.value,
            response.url,
            skipped,
        )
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
            List[ServicePrice]: Its prices, marked as read from the capture: those of the price tables it embeds as
                JSON (the Alibaba Cloud China site's detail pages, `AliyunDetailReader`), else those of its page.
        """
        self.logger.debug("Reading the prices of the capture %s.", response.url)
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
                facts = (
                    AliyunDetailReader(self._price_fact, self.logger).prices(
                        response.body.decode("utf-8", errors="replace"),
                        str(page.meta.get(self.PRODUCT_PAGE_META)),
                        original,
                    )
                    or list(self._product_page_prices(page))
                    or list(self._page_text_prices(page))
                )
        return [
            fact.model_copy(update={"source_kind": self.SOURCE_KIND, "source_url": str(response.url), "captured": day})
            for fact in facts
        ]

    def _drifted(self, url: str, timestamp: str) -> bool:
        """Tell whether the frame capture the archive gave is too far in time from its page's capture.

        Args:
            url (str): The address of the frame capture, after the archive's redirects.
            timestamp (str): The timestamp of the page's capture.

        Returns:
            bool: Whether the two captures are more than `FRAME_DRIFT_DAYS` apart (`False` when the address holds
                no timestamp).
        """
        self.logger.debug("Check the time of the frame capture %s against %s.", url, timestamp)
        found = self.CAPTURE_KEY.search(url)
        if found is None:
            return False
        try:
            frame = datetime.strptime(found.group(1)[:8], self.TIMESTAMP_FORMAT).date()
            page = datetime.strptime(timestamp[:8], self.TIMESTAMP_FORMAT).date()
        except ValueError:
            return False
        return abs((frame - page).days) > self.FRAME_DRIFT_DAYS

    async def _ask(self, url: str) -> Optional[Tuple[str, str]]:
        """Ask the archive for an address outside the crawl queue, at its pace, asking again while it is busy.

        Args:
            url (str): The address asked.

        Returns:
            Optional[Tuple[str, str]]: The answer's final address (after the archive's redirects) and body, `None`
                when the archive cannot give it (failed, missing or busy past the retries).
        """
        self.logger.debug("Asking the archive for %s.", url)
        for attempt in range(self.config.max_retries + 1):
            await asyncio.sleep(self.download_delay)
            try:
                answer = await AsyncFetcher.get(
                    url, timeout=self.FRAME_TIMEOUT_S, retries=self.fetch_retries, stealthy_headers=False
                )
            except OSError as e:  # The HTTP client errors (`CurlError`), timeouts included, once the retries are spent.
                self.logger.warning("The archive address %s cannot be fetched: %r", url, e)
                return None
            if answer.status in self.BUSY_STATUSES and attempt < self.config.max_retries:
                self.logger.info("The archive answered %s for %s: asking again.", answer.status, url)
                await asyncio.sleep(self.config.retry_wait_s)
                continue
            if answer.status != 200:
                self.logger.warning("The archive answered %s for %s: not read.", answer.status, url)
                return None
            return str(answer.url), answer.body.decode("utf-8", errors="replace")
        return None

    async def _fetch_frame(self, url: str, timestamp: str) -> Optional[str]:
        """Fetch a frame capture, outside the crawl queue, at the archive's pace.

        Args:
            url (str): The frame capture asked (the frame at its page's capture time).
            timestamp (str): The timestamp of the page's capture.

        Returns:
            Optional[str]: The frame, `None` when the archive cannot give it (failed, missing, busy past the retries,
                or captured too far from the page).
        """
        self.logger.debug("Fetching the frame capture %s.", url)
        answer = await self._ask(url)
        if answer is None:
            return None
        final, frame = answer
        if self._drifted(final, timestamp):
            self.logger.warning("The frame %s was captured too far from its page (%s): not read.", final, url)
            return None
        return frame

    def _frame_key(self, url: str) -> str:
        """Get the key of a frame address: its page key without its query (a frame is captured under several).

        Args:
            url (str): The frame address, with or without scheme.

        Returns:
            str: The key shared by every capture of the frame.
        """
        self.logger.debug("Getting the key of the frame %s.", url)
        return self._page_key(url).partition("?")[0]

    async def _frame_index(self, frames: List[str]) -> Optional[FrozenSet[str]]:
        """Get the frame addresses the archive holds among those sharing the prefix of a folder's frames.

        Args:
            frames (List[str]): The frame addresses of a page capture in one folder.

        Returns:
            Optional[FrozenSet[str]]: Their keys the capture index lists, `None` when it cannot tell (no frame, the
                index failed or was cut at `FRAME_INDEX_LIMIT`).
        """
        self.logger.debug("Getting the frame index of %d frames.", len(frames))
        if not frames:
            return None
        low, high = min(frames), max(frames)  # The text the first and last address share, every address shares.
        size = next((at for at, (one, other) in enumerate(zip(low, high, strict=False)) if one != other), len(low))
        prefix = self.PAGE_PREFIX.sub("", low[:size].partition("?")[0])
        if prefix in self.frame_indexes:
            return self.frame_indexes[prefix]
        parameters: List[Tuple[str, str]] = [
            (CdxParameter.URL, prefix),
            (CdxParameter.MATCH_TYPE, ArchiveMatch.PREFIX.value),
            (CdxParameter.OUTPUT, CdxField.JSON),
            (CdxParameter.FIELDS, CdxField.ORIGINAL),
            (CdxParameter.COLLAPSE, CdxField.URLKEY),
            (CdxParameter.LIMIT, str(self.FRAME_INDEX_LIMIT)),
        ]
        answer = await self._ask(f"{self.config.cdx_url}?{urlencode(parameters)}")
        try:
            rows = json.loads(answer[1]) if answer is not None else None
        except json.JSONDecodeError as e:
            self.logger.warning("The frame index of %s cannot be read: %r", prefix, e)
            return None
        if not isinstance(rows, list) or len(rows) > self.FRAME_INDEX_LIMIT:
            self.logger.warning("The frame index of %s is missing or cut: every frame is asked.", prefix)
            return None
        index = frozenset(self._frame_key(str(row[0])) for row in rows[1:] if isinstance(row, list) and row)
        self.frame_indexes[prefix] = index
        self.logger.info("The archive holds %d frame addresses under %s.", len(index), prefix)
        return index

    async def _spliced(self, page: str, original: str, timestamp: str) -> str:
        """Splice the frames of a page capture in place, each fetched at the capture's time.

        Args:
            page (str): The page capture.
            original (str): The URL captured (the base of the frames' addresses).
            timestamp (str): The timestamp of the capture.

        Returns:
            str: The page, each frame replaced by the body of its capture (left out when the archive cannot give it).
        """
        self.logger.debug("Splicing the frames of the capture of %s at %s.", original, timestamp)
        sources = [self.FRAME_SOURCE.search(element.group(0)) for element in self.FRAME_ELEMENT.finditer(page)]
        frames = [urljoin(original, source.group(1)) if source else "" for source in sources]
        folders: Dict[str, List[str]] = {}
        for address in frames:
            if address:
                folders.setdefault(address.rpartition("/")[0], []).append(address)
        indexes = {folder: await self._frame_index(addresses) for folder, addresses in folders.items()}
        bodies: List[str] = []
        for address in frames:
            index = indexes.get(address.rpartition("/")[0]) if address else None
            held = bool(address) and (index is None or self._frame_key(address) in index)
            url = self.CAPTURE_URL.format(timestamp=timestamp, url=address) if held else ""
            frame = await self._fetch_frame(url, timestamp) if url else None
            body = self.FRAME_BODY.search(frame) if frame else None
            bodies.append(body.group(1) if body else (frame or ""))
        self.logger.info("%d frames of the capture of %s read, %d missing.", len(bodies), original, bodies.count(""))
        parts = iter(bodies)
        return self.FRAME_ELEMENT.sub(lambda _: next(parts, ""), page)

    def _pricing_cell(self, cell: JsonValue) -> str:
        """Write a cell of a pricing table layout as the page shows it.

        Args:
            cell (JsonValue): The cell: a text, or a price by region with its format and decimals.

        Returns:
            str: The text, else the price of the first of `PRICING_REGIONS` stated (else of the first region) in its
                format (`PRICING_FORMAT` when it states none), in US dollars and per hour, "" for a cell stating no
                price (a catalogue reference).
        """
        self.logger.debug("Write a pricing table cell.")
        if isinstance(cell, str):
            return cell
        entry = self._as_object(cell)
        regions = self._as_object(entry.get("priceByRegion"))
        region = next((name for name in self.PRICING_REGIONS if regions.get(name) is not None), None)
        raw = regions.get(region) if region else next((value for value in regions.values() if value is not None), None)
        try:
            price = Decimal(str(raw)) if raw is not None else None
        except InvalidOperation:
            price = None
        if price is None:
            return ""
        places = entry.get("decimalPlaces")
        written = str(entry.get("format") or self.PRICING_FORMAT).replace(self.PRICING_RATE, self.PRICING_RATE_SHOWN)

        def shown(found: re.Match[str]) -> str:
            value = price / Decimal(found.group(1)) if found.group(1) else price
            exact = value.quantize(Decimal(1).scaleb(-places)) if isinstance(places, int) and found.group(1) else value
            return f"{self.PRICING_CURRENCY}{exact}"

        return self.PRICING_PRICE.sub(shown, written)

    def _rendered(self, page: str) -> str:
        """Render the pricing tables a page script draws from their layout as plain tables.

        Args:
            page (str): The page capture.

        Returns:
            str: The page, each readable `cloudx-pricing-table` replaced by a table of its header and rows.
        """
        self.logger.debug("Rendering the pricing tables of a capture.")

        def table(found: re.Match[str]) -> str:
            try:
                layout: JsonValue = ast.literal_eval(html.unescape(found.group(1)))
            except (ValueError, SyntaxError, TypeError, RecursionError) as e:
                self.logger.warning("A pricing table layout is unreadable (%r): left as it is.", e)
                return found.group(0)
            rows: List[str] = []
            for row in self._list(self._as_object(layout).get("rows")):
                entry = self._as_object(row)
                tag = "th" if entry.get("header") else "td"
                cells = "".join(
                    f"<{tag}>{html.escape(self._pricing_cell(cell))}</{tag}>" for cell in self._list(entry.get("cells"))
                )
                rows.append(f"<tr>{cells}</tr>")
            return f"<table>{''.join(rows)}</table>"

        return self.PRICING_TABLE.sub(table, page)

    async def _assembled(self, response: Response) -> Response:
        """Assemble a page capture as its page showed it: its frames spliced in, its drawn pricing tables rendered.

        Args:
            response (Response): The raw capture.

        Returns:
            Response: The capture assembled, the same one when it holds neither.
        """
        self.logger.debug("Assembling the capture %s.", response.url)
        page = response.body.decode("utf-8", errors="replace")
        framed = self.FRAME_ELEMENT.search(page) is not None
        drawn = self.PRICING_TABLE.search(page) is not None
        if not framed and not drawn:
            return response
        timestamp = str(response.meta.get(WaybackPriceMeta.TIMESTAMP) or "")
        original = str(response.meta.get(WaybackPriceMeta.ORIGINAL) or "")
        if framed:
            page = await self._spliced(page, original, timestamp)
        if drawn:
            page = self._rendered(page)
        return Response(
            url=str(response.url),
            content=page.encode("utf-8"),
            status=response.status,
            reason="OK",
            cookies={},
            headers={},
            request_headers={},
            meta=dict(response.meta),
        )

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
        parser = ArchiveParser(str(response.meta.get(WaybackPriceMeta.PARSER) or ArchiveParser.PAGE.value))
        if parser is ArchiveParser.PAGE:
            response = await self._assembled(response)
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
                    WaybackPriceMeta.TARGET: target.key(),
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
