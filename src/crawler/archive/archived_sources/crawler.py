from __future__ import annotations

# Standard Library Imports.
import logging
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, Callable, ClassVar, Dict, List, Optional, Set, Tuple, Union
from urllib.parse import parse_qsl, urlsplit

# Third Party Imports.
from pydantic import JsonValue
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.archive.archived_sources.enums import ArchivedSourceMeta
from crawler.archive.wayback_prices.crawler import WaybackPriceCrawler
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from crawler.cloud.base import BaseCloudCrawler, PriceItem
from crawler.exception import CrawlerError
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.enums import ArchiveKind, ArchiveMatch
from models.cloud.enums import CloudProvider, PriceSourceKind
from models.cloud.prices.facts.service_price import ServicePrice

type PriceReader = Callable[[Response], AsyncGenerator[Union[PriceItem, Request]]]


class ArchivedSourceCrawler(WaybackPriceCrawler):
    """Replay the Internet Archive captures of a provider's live price sources through its live crawler's readers.

    Attributes:
        FOLLOW_PRIORITY (ClassVar[int]): The priority of the pages a capture leads to, above the captures: each
            capture is replayed whole (its pages too) before the next one.
        REPLAY_KIND (ClassVar[PriceSourceKind]): The source kind of the replayed prices.
        READER (ClassVar[str]): The live crawler's method reading a price source, when its request names none.
        LIVE_LOG_LEVEL (ClassVar[int]): The level of the live crawler's logger during the replays: its own lines per
            source read are left out, this crawler logs one line per capture.
        name (str): The crawler name.
        live (Optional[BaseCloudCrawler]): The provider's live crawler, in price mode, never run: its readers read
            the captures (`None` when it has none, the captures then left unread).
        templates (List[Request]): The live crawler's own price requests (URL, meta and reader of each source).
        snapshots (Dict[str, Tuple[str, str]]): The snapshot of each capture replayed, by capture: its target (the
            name of the snapshot) and its day.
        whole (Set[Tuple[str, str]]): The snapshots (target and day) listing every price of their services and
            regions: a complete capture of the very URL the live crawler starts from, its target flagged `whole`.
        complete (int): The captures replayed whole so far (every page they lead to found).
        chain_facts (Dict[str, List[ServicePrice]]): The prices of each capture being replayed, its pages included.
        chain_pending (Dict[str, int]): The pages each capture being replayed still waits for.
        chain_pages (Dict[str, int]): The pages each capture being replayed read, its own included.
        chain_roots (Dict[str, Tuple[str, str, bool]]): The timestamp, the captured URL and whether the capture may
            list every price (see `whole`) of each capture being replayed.
        chain_broken (Set[str]): The captures being replayed one of whose pages was not found.
        stalled (List[str]): The captures whose last page failed to download, replayed with the next answer.

    Notes:
        - It is the Internet Archive page crawler (`WaybackPriceCrawler`): the same capture index, one capture a
          day at most, every capture whose content changed, the days already read skipped. A capture is read by the
          live crawler's own reader of the source (the one its live request names, picked by path and query), so
          the prices have the keys of the live crawl and their history joins the live one.
        - The pages a capture leads to (the next page of an API, the files a page names) are looked up in the
          archive too, at the capture's time: the archive answers with its nearest capture, kept when it is at most
          `source_window_days` away. A page asked by POST cannot be archived: the capture is then incomplete, its
          prices merged without ending the others.
        - A captured URL listed under a prefix is replayed only when it is one of the live crawler's sources (same
          path), each of its query parameters equal to the live request's, but those of `source_free_parameters`
          (pages, cache busters, API versions): a capture of another currency or subsidiary is left out.
        - The prices are marked `archived-src`, their source the capture, `captured` its day. Each capture read is
          recorded as a price source (with the prices it gave), which is how an interrupted backfill resumes.
        - The free offers a reader gives are left out: the history is the prices'.
    """

    FOLLOW_PRIORITY: ClassVar[int] = 30
    REPLAY_KIND: ClassVar[PriceSourceKind] = PriceSourceKind.ARCHIVED_SOURCE
    READER: ClassVar[str] = "_parse_prices"
    LIVE_LOG_LEVEL: ClassVar[int] = logging.WARNING
    name = "archived-sources"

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
            provider (CloudProvider): The provider of the sources.
            targets (List[ArchiveTarget]): Its `source` targets.
            config (ArchiveConfig): The capture index, the politeness and the pages followed.
            live (Optional[BaseCloudCrawler]): The provider's live crawler, in price mode (`use_prices`).
            done (Optional[Dict[str, int]]): The captures already read, with the prices each gave (skipped).
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(provider, targets, config, done, crawldir=crawldir, interval=interval)
        self.live = live
        self.templates: List[Request] = []
        self.snapshots: Dict[str, Tuple[str, str]] = {}
        self.whole: Set[Tuple[str, str]] = set()
        self.complete = 0
        self.chain_facts: Dict[str, List[ServicePrice]] = {}
        self.chain_pending: Dict[str, int] = {}
        self.chain_pages: Dict[str, int] = {}
        self.chain_roots: Dict[str, Tuple[str, str, bool]] = {}
        self.chain_broken: Set[str] = set()
        self.stalled: List[str] = []
        self.concurrent_requests = 1
        if live is None:
            self.logger.warning("No live crawler for %s: its archived sources cannot be replayed.", provider.value)
        else:
            live.logger.setLevel(max(self.PRICE_LOG_LEVEL, self.LIVE_LOG_LEVEL))
            self.logger.debug("The live %s crawler logs at %s.", live.name, logging.getLevelName(live.logger.level))

    ############################
    # Internal Helpers Methods #
    ############################

    def _absolute(self, url: str) -> str:
        """Give a URL its scheme when it has none (the targets are written without).

        Args:
            url (str): The URL.

        Returns:
            str: The URL, `https://` added when it has no scheme.
        """
        return url if self.SCHEME.match(url) else f"https://{url}"

    def _query(self, url: str) -> Dict[str, str]:
        """Read the query parameters of a URL, their names in lower case.

        Args:
            url (str): The URL.

        Returns:
            Dict[str, str]: The value of each parameter (the last one when repeated).
        """
        return {name.lower(): value for name, value in parse_qsl(urlsplit(url).query, keep_blank_values=True)}

    def _path(self, url: str) -> str:
        """Read the path of a URL, without its closing slash.

        Args:
            url (str): The URL.

        Returns:
            str: The path, `/` for the root.
        """
        return urlsplit(url).path.rstrip("/") or "/"

    def _template(self, url: str, strict: bool) -> Optional[Tuple[Request, bool]]:
        """Find the live request a captured URL is a copy of.

        Args:
            url (str): The captured URL, with or without scheme.
            strict (bool): Whether a query parameter differing from the live request's (but the free ones) rules
                the request out (a URL listed under a prefix), else the closest request is taken (a URL configured
                by hand).

        Returns:
            Optional[Tuple[Request, bool]]: The live request of the same path whose query is the closest, and whether
                the captured URL is that very request, `None` when none matches.
        """
        absolute = self._absolute(url)
        path, query, host = self._path(absolute), self._query(absolute), urlsplit(absolute).netloc.lower()
        free = set(self.config.source_free_parameters)
        best: Optional[Tuple[Request, bool]] = None
        best_score = -1
        for request in self.templates:
            if self._path(request.url) != path:
                continue
            live = self._query(request.url)
            if strict and any(name not in free and live.get(name) != value for name, value in query.items()):
                continue
            same_host = urlsplit(request.url).netloc.lower().removeprefix("www.") == host.removeprefix("www.")
            score = sum(1 for name, value in query.items() if live.get(name) == value) + (100 if same_host else 0)
            if score > best_score:
                best_score = score
                best = (request, self._page_key(request.url) == self._page_key(absolute))
        self.logger.debug("Live request of %s: %s.", url, best[0].url if best else None)
        return best

    def _target_of(self, service: str) -> Optional[ArchiveTarget]:
        """Find the target a capture belongs to.

        Args:
            service (str): The snapshot name of the capture: its target's service or URL, or its URL without
                scheme for a URL listed under a prefix.

        Returns:
            Optional[ArchiveTarget]: The target, `None` when none matches.
        """
        for target in self.targets:
            if service in (target.service, target.url):
                return target
        return next(
            (
                target
                for target in self.targets
                if target.match is ArchiveMatch.PREFIX
                and self._page_key(service).startswith(self._page_key(target.url))
            ),
            None,
        )

    def _listed_pages(self, response: Response) -> List[Request]:
        """Request the capture index of each URL listed under a prefix that copies a live price request.

        Args:
            response (Response): The listing of the prefix.

        Returns:
            List[Request]: One capture index request per distinct URL replayable.
        """
        listed = super()._listed_pages(response)
        kept = [
            request
            for request in listed
            if self._template(str(request.meta.get(WaybackPriceMeta.SERVICE) or ""), strict=True) is not None
        ]
        self.logger.info(
            "%d of the %d URLs listed under %s copy a live %s price request.",
            len(kept),
            len(listed),
            response.url,
            self.price_provider.value,
        )
        return kept

    def _day(self, timestamp: str) -> Optional[date]:
        """Read the day of a capture timestamp.

        Args:
            timestamp (str): The timestamp, `YYYYMMDD...`.

        Returns:
            Optional[date]: The day, `None` when the timestamp is malformed.
        """
        try:
            return datetime.strptime(timestamp[:8], self.TIMESTAMP_FORMAT).date()
        except ValueError:
            self.logger.warning("The capture timestamp %r is malformed.", timestamp)
            return None

    def _reader(self, name: str) -> Optional[PriceReader]:
        """Get the live crawler's method reading a source.

        Args:
            name (str): The method name, the default price reader when empty.

        Returns:
            Optional[PriceReader]: The bound method, `None` without live crawler.
        """
        if self.live is None:
            self.logger.debug("No live crawler to read with %s.", name)
            return None
        reader: Optional[PriceReader] = getattr(self.live, name or self.READER, None)
        if reader is None:
            self.logger.warning("The live %s crawler has no reader %s: its price reader is used.", self.live.name, name)
            return self.live._parse_prices
        return reader

    def _follow_request(self, follow: Request, chain: str, timestamp: str) -> Optional[Request]:
        """Request the capture of a page a capture leads to, nearest to the capture's time.

        Args:
            follow (Request): The live crawler's request of the page.
            chain (str): The capture it was reached from.
            timestamp (str): The timestamp of that capture.

        Returns:
            Optional[Request]: The request of its nearest capture, `None` for a page asked by POST (never archived).
        """
        options: Dict[str, JsonValue] = getattr(follow, "_session_kwargs", {})
        if options.get("json") is not None or str(options.get("method") or self.GET_METHOD) != self.GET_METHOD:
            self.logger.debug("The page %s is asked by POST: it cannot be archived.", follow.url)
            return None
        meta: Dict[str, JsonValue] = {
            WaybackPriceMeta.STAGE: ArchivedSourceMeta.FOLLOW.value,
            ArchivedSourceMeta.CHAIN: chain,
            WaybackPriceMeta.TIMESTAMP: timestamp,
            WaybackPriceMeta.ORIGINAL: follow.url,
            ArchivedSourceMeta.LIVE_META: dict(follow.meta),
            ArchivedSourceMeta.CALLBACK: getattr(follow.callback, "__name__", self.READER),
        }
        return Request(
            self.CAPTURE_URL.format(timestamp=timestamp, url=follow.url),
            sid=self._http_session_id(),
            callback=self._read_follow_up,
            priority=self.FOLLOW_PRIORITY,
            meta=meta,
            dont_filter=True,
        )

    def _follow(self, chain: str, follows: List[Request]) -> List[Request]:
        """Request the pages a capture leads to, up to the configured number.

        Args:
            chain (str): The capture being replayed.
            follows (List[Request]): The live crawler's requests of the pages.

        Returns:
            List[Request]: The requests of their captures (a page that cannot be requested breaks the chain).
        """
        timestamp = self.chain_roots[chain][0]
        requests: List[Request] = []
        for follow in follows:
            if self.chain_pages[chain] + self.chain_pending[chain] >= self.config.source_follow_ups:
                self.logger.warning(
                    "The capture %s leads to more than %d pages: the rest is left.", chain, len(follows)
                )
                self.chain_broken.add(chain)
                break
            request = self._follow_request(follow, chain, timestamp)
            if request is None:
                self.chain_broken.add(chain)
                continue
            self.chain_pending[chain] += 1
            requests.append(request)
        return requests

    def _finish(self, chain: str) -> List[PriceItem]:
        """End the replay of a capture: mark its prices and record it as read.

        Args:
            chain (str): The capture.

        Returns:
            List[PriceItem]: Its prices, marked as an archived source captured on its day.
        """
        timestamp, original, may_be_whole = self.chain_roots.pop(chain)
        facts = self.chain_facts.pop(chain, [])
        pages = self.chain_pages.pop(chain, 0)
        self.chain_pending.pop(chain, None)
        broken = chain in self.chain_broken
        self.chain_broken.discard(chain)
        day = self._day(timestamp)
        if day is None:
            return []
        marked = [
            fact.model_copy(update={"source_kind": self.REPLAY_KIND, "source_url": chain, "captured": day})
            for fact in facts
        ]
        self._record_price_source(chain, len(marked), version=timestamp)
        if not broken:
            self.complete += 1
            if may_be_whole and chain in self.snapshots:
                self.whole.add(self.snapshots[chain])
        self.logger.info(
            "%s %s captured %s: %d prices over %d pages, %s.",
            self.price_provider.value,
            original,
            day.isoformat(),
            len(marked),
            pages,
            "incomplete" if broken else "complete",
        )
        return [self._price_item(fact) for fact in marked]

    def _flush(self) -> List[PriceItem]:
        """End the replays left waiting by a page whose download failed.

        Returns:
            List[PriceItem]: Their prices.
        """
        items: List[PriceItem] = []
        while self.stalled:
            chain = self.stalled.pop()
            if chain in self.chain_roots:
                items.extend(self._finish(chain))
        return items

    async def _load_templates(self) -> None:
        """Ask the live crawler for its price requests: the sources it reads, and its state reset for a new read."""
        if self.live is None:
            self.logger.debug("No live crawler: no price request to load.")
            return
        try:
            self.templates = [request async for request in self.live._price_requests()]
        except CrawlerError as e:
            self.logger.error("The live %s crawler cannot list its price sources: %s", self.live.name, e)
            self.templates = []
        self.logger.debug("%d live %s price requests loaded.", len(self.templates), self.price_provider.value)

    async def _replay(
        self, url: str, body: bytes, meta: Dict[str, JsonValue], reader: str
    ) -> Tuple[List[ServicePrice], List[Request]]:
        """Read a captured body with the live crawler's reader, as if the live crawl had just downloaded it.

        Args:
            url (str): The URL captured (the live crawl's own URL: the reader may read it).
            body (bytes): The captured body.
            meta (Dict[str, JsonValue]): The meta of the live request of the source.
            reader (str): The name of the live crawler's method reading it.

        Returns:
            Tuple[List[ServicePrice], List[Request]]: The prices read, and the live requests of the pages it leads to.
        """
        method = self._reader(reader)
        if method is None:
            return [], []
        page = Response(
            url=self._absolute(url),
            content=body,
            status=200,
            reason="OK",
            cookies={},
            headers={},
            request_headers={},
            meta=dict(meta),
        )
        facts: List[ServicePrice] = []
        follows: List[Request] = []
        try:
            async for result in method(page):
                if isinstance(result, Request):
                    follows.append(result)
                elif isinstance(model := result.get(self.PRICE_MODEL_KEY), ServicePrice):
                    facts.append(model)
        except CrawlerError as e:
            self.logger.warning("The capture of %s is not readable by the live reader: %s", url, e)
        self.logger.debug("%d prices and %d pages in the capture of %s.", len(facts), len(follows), url)
        return facts, follows

    async def _replay_capture(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Replay a capture of a source: its prices, then the requests of the pages it leads to.

        Args:
            response (Response): The raw capture.

        Yields:
            Union[PriceItem, Request]: The prices of the capture once every page it leads to is read, or the requests
                of those pages first.
        """
        timestamp = str(response.meta.get(WaybackPriceMeta.TIMESTAMP) or "")
        original = str(response.meta.get(WaybackPriceMeta.ORIGINAL) or "")
        service = str(response.meta.get(WaybackPriceMeta.SERVICE) or original)
        day = self._day(timestamp)
        if day is None:
            return
        chain = str(response.url)
        self.captures += 1
        await self._load_templates()
        found = self._template(original, strict=False)
        target = self._target_of(service)
        meta: Dict[str, JsonValue] = dict(found[0].meta) if found else {}
        reader = getattr(found[0].callback, "__name__", self.READER) if found else self.READER
        self.snapshots[chain] = (service, day.isoformat())
        self.chain_roots[chain] = (timestamp, original, bool(found and found[1] and target and target.whole))
        self.chain_pending[chain] = 0
        self.chain_pages[chain] = 1
        facts, follows = await self._replay(original, response.body, meta, reader)
        self.chain_facts[chain] = facts
        for request in self._follow(chain, follows):
            yield request
        if not self.chain_pending[chain]:
            for item in self._finish(chain):
                yield item

    async def _read_capture(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Replay a capture of a source, or read a capture of a page with the page reader.

        Args:
            response (Response): The raw capture.

        Yields:
            Union[PriceItem, Request]: The prices of the capture, and the requests of the pages it leads to.
        """
        for item in self._flush():
            yield item
        if str(response.meta.get(ArchivedSourceMeta.KIND) or ArchiveKind.SOURCE.value) != ArchiveKind.SOURCE.value:
            async for page_item in super()._read_capture(response):
                yield page_item
            return
        if response.status != 200:
            self.logger.warning("The archive answered %s for the capture %s: skipped.", response.status, response.url)
            return
        async for result in self._replay_capture(response):
            yield result

    async def _read_follow_up(self, response: Response) -> AsyncGenerator[Union[PriceItem, Request]]:
        """Replay the capture of a page a capture leads to, then end that capture's replay with its last page.

        Args:
            response (Response): The raw capture of the page.

        Yields:
            Union[PriceItem, Request]: The requests of the pages it leads to, then the prices of the capture it was
                reached from once its last page is read.
        """
        for item in self._flush():
            yield item
        chain = str(response.meta.get(ArchivedSourceMeta.CHAIN) or "")
        if chain not in self.chain_roots:
            self.logger.warning("The page %s belongs to no capture being replayed: skipped.", response.url)
            return
        self.chain_pending[chain] -= 1
        found = self.CAPTURE_KEY.search(str(response.url))
        wanted, captured = self._day(self.chain_roots[chain][0]), self._day(found.group(1)) if found else None
        if response.status != 200:
            self.logger.debug("The archive has no capture of %s (HTTP %s).", response.url, response.status)
            self.chain_broken.add(chain)
        elif wanted and captured and abs((captured - wanted).days) > self.config.source_window_days:
            self.logger.debug("The nearest capture of %s is %s, too far from %s.", response.url, captured, wanted)
            self.chain_broken.add(chain)
        else:
            live_meta = response.meta.get(ArchivedSourceMeta.LIVE_META)
            facts, follows = await self._replay(
                str(response.meta.get(WaybackPriceMeta.ORIGINAL) or response.url),
                response.body,
                live_meta if isinstance(live_meta, dict) else {},
                str(response.meta.get(ArchivedSourceMeta.CALLBACK) or self.READER),
            )
            self.chain_pages[chain] += 1
            self.chain_facts[chain].extend(facts)
            for request in self._follow(chain, follows):
                yield request
        if not self.chain_pending[chain]:
            for item in self._finish(chain):
                yield item

    ############################
    # Publicly Exposed Methods #
    ############################

    async def on_error(self, request: Request, error: Exception) -> None:
        """Count a page of a capture whose download failed as missing (the capture is then incomplete).

        Args:
            request (Request): The failed request.
            error (Exception): The error.
        """
        await super().on_error(request, error)
        chain = str(request.meta.get(ArchivedSourceMeta.CHAIN) or "")
        if chain in self.chain_pending:
            self.logger.warning("The page %s of the capture %s failed: the capture is incomplete.", request.url, chain)
            self.chain_pending[chain] -= 1
            self.chain_broken.add(chain)
            if not self.chain_pending[chain]:
                self.stalled.append(chain)

    async def on_close(self) -> None:
        """Log the summary, and the captures left unread."""
        await super().on_close()
        left = len(self.chain_roots)
        if left:
            self.logger.warning("%d captures of %s were left unread: the next run reads them.", left, self.name)
        self.logger.info(
            "%d %s source captures replayed, %d complete.", self.captures, self.price_provider.value, self.complete
        )

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Load the live crawler's price requests, then request the capture index of every source.

        Yields:
            Request: One capture index request per exact target, one listing request per prefix target.
        """
        await self._load_templates()
        async for request in super().start_requests():
            yield request
