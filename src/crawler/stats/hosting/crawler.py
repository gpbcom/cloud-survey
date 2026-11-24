from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, Iterator, List, Optional, Pattern, Tuple, Union
from urllib.parse import urlparse

# Third Party Imports.
from pydantic import JsonValue
from scrapling.spiders import Request, Response

# First Party Imports.
from conf import STATS_DIR
from crawler.exception import CatalogueFormatError
from crawler.stats.base import BaseStatsCrawler
from crawler.stats.home.catalog_loader import StatsCatalogLoader
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.hosting.hosting_catalog import HostingCatalog
from models.stats.market_report import MarketReport
from models.stats.market_share import MarketShare

type QuarterKey = Tuple[str, MarketRegion]
type CaptureKey = Tuple[str, str]


class WebhostingInfoCrawler(BaseStatsCrawler):
    """Read the shares of the domains hosted per country on Webhosting.info, as archived from 2004 to 2015.

    Attributes:
        ARCHIVE (ClassVar[str]): The Wayback Machine.
        CDX_URL (ClassVar[str]): The listing of the archived tables of a country.
        CAPTURE_URL (ClassVar[str]): An archived table, as it was served.
        TABLE_PATH (ClassVar[Pattern[str]]): The address of the table of a country, its page and sort read apart.
        NEXT_PAGE (ClassVar[Pattern[str]]): The query of the second page of a table.
        OTHER_SORT (ClassVar[Pattern[str]]): The query of a table sorted another way than by rank.
        ROW (ClassVar[Pattern[str]]): A row of a table: its host, its share and its domains.
        TAG (ClassVar[Pattern[str]]): A tag of a page.
        SPACES (ClassVar[Pattern[str]]): Any white space.
        CATALOGUE_FILE (ClassVar[str]): The catalogue of the countries and the hosts.
        catalog (HostingCatalog): The countries and the hosts to read.
        rows (Dict[QuarterKey, Dict[str, Tuple[MarketPlayer, float]]]): The rows read per quarter and market, by host.

    Notes:
        - The site closed in 2015: this is its archive, read once per quarter (the last capture of the quarter, for each
          of the two pages of a table). `robots.txt` is not obeyed (the user's choice), one request at a time.
        - A share counts domains by their name servers: it is not a share of the cloud market, and these reports have
          their own segment, never compared with a cloud share.
        - A player holding several name-server domains (Deutsche Telekom) sums them, the two pages counting a host once.
    """

    ARCHIVE: ClassVar[str] = "https://web.archive.org"
    CDX_URL: ClassVar[str] = (
        "https://web.archive.org/cdx/search/cdx?url=webhosting.info/webhosts/tophosts/Country/{code}&matchType=prefix"
        "&output=json&fl=timestamp,original&filter=statuscode:200&collapse=timestamp:8"
    )
    CAPTURE_URL: ClassVar[str] = "https://web.archive.org/web/{timestamp}id_/{original}"
    TABLE_PATH: ClassVar[Pattern[str]] = re.compile(r"/webhosts/tophosts/Country/([A-Z]{2})$")
    NEXT_PAGE: ClassVar[Pattern[str]] = re.compile(r"(?:^|&)pi=2(?:&|$)")
    OTHER_SORT: ClassVar[Pattern[str]] = re.compile(r"(?:^|&)(?:ob=(?!RANK)|oo=DESC|pi=(?![12]\b))")
    ROW: ClassVar[Pattern[str]] = re.compile(r"\b([A-Z0-9][A-Z0-9.-]*\.[A-Z]{2,}) ([\d.]+) % [\d,]+")
    TAG: ClassVar[Pattern[str]] = re.compile(r"<[^>]+>")
    SPACES: ClassVar[Pattern[str]] = re.compile(r"\s+")
    CATALOGUE_FILE: ClassVar[str] = "webhosting-info.yaml"

    name = "webhosting-info"
    source: ClassVar[str] = "Webhosting.info, read from the Wayback Machine"
    catalogue_url: ClassVar[str] = ARCHIVE
    STREAM_EVERY_CHANGE: ClassVar[bool] = True
    robots_txt_obey: bool = False
    download_delay: float = 1.5

    def __init__(
        self,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
        catalog: Optional[HostingCatalog] = None,
    ) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
            catalog (Optional[HostingCatalog]): What to read, `conf/stats/webhosting-info.yaml` by default.

        Raises:
            StatsCatalogFileError: If the default catalogue cannot be loaded.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.catalog = (
            catalog
            if catalog
            else StatsCatalogLoader(self.logger).load(STATS_DIR / self.CATALOGUE_FILE, HostingCatalog)
        )
        self.rows: Dict[QuarterKey, Dict[str, Tuple[MarketPlayer, float]]] = {}
        self.logger.debug("Webhosting.info crawler ready: %d countries.", len(self.catalog.countries))

    ############################
    # Internal Helpers Methods #
    ############################

    def _quarter(self, day: date) -> str:
        """Write the quarter of a day.

        Args:
            day (date): The day.

        Returns:
            str: The quarter, written `YYYYQn`.
        """
        return f"{day.year}Q{(day.month - 1) // 3 + 1}"

    def _capture_requests(self, response: Response) -> Iterator[Request]:
        """Request the last capture of each quarter of a table, for each of its pages.

        Args:
            response (Response): The CDX listing of a country, a JSON array whose first row names the columns.

        Yields:
            Request: One request per quarter and page.

        Raises:
            CatalogueFormatError: If the listing is not a JSON array.
        """
        rows = self._json_body(response)
        if not isinstance(rows, list):
            self.logger.error("The Wayback Machine listing %s is not a JSON array.", response.url)
            raise CatalogueFormatError(self.name, response.url, "the Wayback Machine listing is not a JSON array")
        kept: Dict[CaptureKey, Tuple[str, str, str]] = {}
        for row in rows[1:]:
            timestamp = self._as_text(row[0]) if isinstance(row, list) and len(row) == 2 else None
            original = self._as_text(row[1]) if isinstance(row, list) and len(row) == 2 else None
            if timestamp is None or original is None:
                self.logger.debug("Row %r of the Wayback Machine listing left out.", row)
                continue
            link = urlparse(original)
            table = self.TABLE_PATH.search(link.path)
            if table is None or self.OTHER_SORT.search(link.query):
                continue
            day = datetime.strptime(timestamp[:8], "%Y%m%d").date()
            page = "2" if self.NEXT_PAGE.search(link.query) else "1"
            kept[(self._quarter(day), page)] = (timestamp, original, table.group(1))
        self.logger.info("Wayback Machine listing %s: %d quarterly captures.", response.url, len(kept))
        for timestamp, original, code in kept.values():
            url = self.CAPTURE_URL.format(timestamp=timestamp, original=original)
            yield Request(url, meta={"code": code, "timestamp": timestamp})

    def _archived_rows(self, response: Response) -> List[Tuple[str, float]]:
        """Read the rows of an archived table.

        Args:
            response (Response): The archived page.

        Returns:
            List[Tuple[str, float]]: The host and the share of each row, empty for a page without a table.
        """
        text = self.SPACES.sub(" ", self.TAG.sub(" ", response.body.decode("utf-8", "ignore")))
        rows = [(host, float(share)) for host, share in self.ROW.findall(text) if float(share) <= 100]
        self.logger.debug("%d rows on %s.", len(rows), response.url)
        return rows

    ############################
    # Publicly Exposed Methods #
    ############################

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the listing of the archived tables of each country.

        Yields:
            Request: The CDX listing of a country.
        """
        self.logger.info("Listing the archived Webhosting.info tables of %d countries.", len(self.catalog.countries))
        for code in self.catalog.countries:
            yield Request(self.CDX_URL.format(code=code))

    def extract_reports(self, response: Response) -> Iterator[MarketReport]:
        """Extract the shares of the crawled providers from an archived table.

        Args:
            response (Response): The archived page.

        Yields:
            MarketReport: The report of the quarter of the capture, gathering its pages, when a provider is listed.
        """
        code, timestamp = str(response.meta.get("code", "")), str(response.meta.get("timestamp", ""))
        region = self.catalog.countries.get(code)
        if region is None or not timestamp:
            self.logger.warning("The page %s is not a table of the catalogue.", response.url)
            return
        rows = self._archived_rows(response)
        if not rows:
            self.logger.warning(
                "No row on the capture %s (HTTP %s): its quarter may stay empty.", response.url, response.status
            )
            return
        day = datetime.strptime(timestamp[:8], "%Y%m%d").date()
        key = (self._quarter(day), region)
        known = self.rows.setdefault(key, {})
        for host, share in rows:
            mapping = self.catalog.mapping_of(host)
            if mapping is not None:
                known[host] = (mapping.player_on(day), share)
        if not known:
            self.logger.debug("No crawled provider in the %s table of %s.", code, key[0])
            return
        totals: Dict[MarketPlayer, float] = {}
        for player, share in known.values():
            totals[player] = totals.get(player, 0.0) + share
        yield MarketReport(
            period=key[0],
            region=region,
            segment=MarketSegment.HOSTED_DOMAINS,
            shares=[MarketShare(player=player, share_pct=round(share, 4)) for player, share in totals.items()],
            source_url=response.url,
            title=f"Webhosting.info, top hosting companies ({code})",
            published=day,
        )

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Follow a listing, or read an archived table.

        Args:
            response (Response): A CDX listing or an archived table.

        Yields:
            Union[Dict[str, JsonValue], Request]: The requests of a listing, or the report of a table.
        """
        if urlparse(response.url).path.startswith("/cdx/"):
            self.logger.debug("Reading the Wayback Machine listing %s.", response.url)
            for request in self._capture_requests(response):
                yield request
            return
        async for item in super().parse(response):
            yield item
