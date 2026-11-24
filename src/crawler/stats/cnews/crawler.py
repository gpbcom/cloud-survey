from __future__ import annotations

# Standard Library Imports.
import re
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, Iterator, List, Optional, Pattern, Tuple, Union

# Third Party Imports.
from scrapling.parser import Selector
from scrapling.spiders import Request, Response

# First Party Imports.
from conf import STATS_DIR
from crawler.stats.base import BaseStatsCrawler
from crawler.stats.home.catalog_loader import StatsCatalogLoader
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.cnews.revenue_catalog import RevenueCatalog
from models.stats.cnews.revenue_edition import RevenueEdition
from models.stats.market_report import MarketReport
from models.stats.provider_revenue import ProviderRevenue

type Column = Tuple[int, str, float]


class CnewsIaasCrawler(BaseStatsCrawler):
    """Read the IaaS revenues of the Russian providers from the yearly rankings of CNews Analytics.

    Attributes:
        REVENUE (ClassVar[Pattern[str]]): The header of a revenue column, giving its year.
        MILLIONS (ClassVar[Pattern[str]]): The unit of a column in millions.
        THOUSANDS (ClassVar[Pattern[str]]): The unit of a column in thousands.
        NAME (ClassVar[Pattern[str]]): The header of the column of the names.
        NOT_DIGITS (ClassVar[Pattern[str]]): What is not a digit of an amount.
        CATALOGUE_FILE (ClassVar[str]): The catalogue of the editions and the names.
        PER_BILLION_MILLIONS (ClassVar[float]): The millions in a billion.
        PER_BILLION_THOUSANDS (ClassVar[float]): The thousands in a billion.
        catalog (RevenueCatalog): The editions and the names to read.
        revenues (Dict[Tuple[str, MarketPlayer], Tuple[Tuple[bool, int], ProviderRevenue]]): The revenue kept per year
            and player, with its rank: its own edition first, then the earliest edition.

    Notes:
        - These are revenues, not shares: no share is computed from them, since the table does not cover the market.
        - The columns differ per edition, so they are read by their headers. A year keeps its first published figure, a
          prior-year column only filling a gap (`restated`): later editions restate earlier years.
        - `robots.txt` is not obeyed (the user's choice), one request at a time.
    """

    REVENUE: ClassVar[Pattern[str]] = re.compile(r"^Выручка.*IaaS.*\b(20\d\d)\s?г")  # noqa: RUF001
    MILLIONS: ClassVar[Pattern[str]] = re.compile(r"\bмлн\b")
    THOUSANDS: ClassVar[Pattern[str]] = re.compile(r"\bтыс\b")  # noqa: RUF001
    NAME: ClassVar[Pattern[str]] = re.compile(r"^(?:Название|Компания)")
    NOT_DIGITS: ClassVar[Pattern[str]] = re.compile(r"[^\d]")
    CATALOGUE_FILE: ClassVar[str] = "cnews-russia.yaml"
    PER_BILLION_MILLIONS: ClassVar[float] = 1e3
    PER_BILLION_THOUSANDS: ClassVar[float] = 1e6

    name = "cnews-russia"
    source: ClassVar[str] = "CNews Analytics, IaaS revenue rankings"
    catalogue_url: ClassVar[str] = "https://www.cnews.ru/reviews/"
    STREAM_EVERY_CHANGE: ClassVar[bool] = True
    robots_txt_obey: bool = False
    download_delay: float = 2.0

    def __init__(
        self,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
        catalog: Optional[RevenueCatalog] = None,
    ) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
            catalog (Optional[RevenueCatalog]): What to read, `conf/stats/cnews-russia.yaml` by default.

        Raises:
            StatsCatalogFileError: If the default catalogue cannot be loaded.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.catalog = (
            catalog
            if catalog
            else StatsCatalogLoader(self.logger).load(STATS_DIR / self.CATALOGUE_FILE, RevenueCatalog)
        )
        self.revenues: Dict[Tuple[str, MarketPlayer], Tuple[Tuple[bool, int], ProviderRevenue]] = {}
        self.logger.debug("CNews crawler ready: %d editions.", len(self.catalog.editions))

    ############################
    # Internal Helpers Methods #
    ############################

    def _cells(self, row: Selector) -> List[str]:
        """Read the cells of a table row.

        Args:
            row (Selector): The row.

        Returns:
            List[str]: The text of each cell.
        """
        return [self._clean_text(cell.get_all_text(separator=" ", strip=True)) for cell in row.css("td, th")]

    def _columns(self, header: List[str]) -> Tuple[Optional[int], List[Column]]:
        """Find the columns of the names and of the revenues.

        Args:
            header (List[str]): The cells of the header.

        Returns:
            Tuple[Optional[int], List[Column]]: The position of the names, and the position, the year and the divisor to
                billions of each revenue column, the edition's own year first.
        """
        names: Optional[int] = None
        columns: List[Column] = []
        for position, cell in enumerate(header):
            found = self.REVENUE.search(cell)
            if names is None and self.NAME.search(cell):
                names = position
            elif found is not None and self.MILLIONS.search(cell):
                columns.append((position, found.group(1), self.PER_BILLION_MILLIONS))
            elif found is not None and self.THOUSANDS.search(cell):
                columns.append((position, found.group(1), self.PER_BILLION_THOUSANDS))
            elif found is not None:
                self.logger.warning("The revenue column %r has no unit: left out.", cell)
        self.logger.debug("Names at %s, %d revenue columns.", names, len(columns))
        return names, columns

    def _keep(self, year: str, player: MarketPlayer, amount: float, restated: bool, rank: int) -> bool:
        """Keep a revenue unless a better one is known.

        Args:
            year (str): The year.
            player (MarketPlayer): The player.
            amount (float): The revenue, in billions.
            restated (bool): Whether it comes from a prior-year column.
            rank (int): The position of its edition: the earliest wins.

        Returns:
            bool: Whether it was kept.
        """
        order = (restated, rank)
        known = self.revenues.get((year, player))
        if known is not None and known[0] <= order:
            self.logger.debug("%s in %s: %s kept over %s.", player, year, known[0], order)
            return False
        self.revenues[(year, player)] = (order, ProviderRevenue(player=player, amount_bn=amount, restated=restated))
        return True

    def _report(self, year: str, url: str, edition: RevenueEdition) -> MarketReport:
        """Build the report of a year from what is kept.

        Args:
            year (str): The year.
            url (str): The page reported as its source.
            edition (RevenueEdition): The edition reported as its source.

        Returns:
            MarketReport: The report of the Russian IaaS revenues of the year.
        """
        return MarketReport(
            period=year,
            region=MarketRegion.RUSSIA,
            segment=MarketSegment.PUBLIC_IAAS,
            currency="RUB",
            revenues=[kept[1] for key, kept in self.revenues.items() if key[0] == year],
            source_url=url,
            title=edition.title,
            published=edition.published,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the ranking of each edition.

        Yields:
            Request: Each edition, the oldest first.
        """
        self.logger.info("Reading %d CNews rankings.", len(self.catalog.editions))
        for position, edition in enumerate(self.catalog.editions):
            yield Request(edition.url, meta={"edition": position})

    def extract_reports(self, response: Response) -> Iterator[MarketReport]:
        """Extract the revenues of the followed providers from a ranking.

        Args:
            response (Response): The ranking page.

        Yields:
            MarketReport: The report of each year holding a revenue of this ranking.
        """
        position = int(response.meta.get("edition", -1))
        if not 0 <= position < len(self.catalog.editions):
            self.logger.warning("The page %s is not an edition of the catalogue.", response.url)
            return
        edition = self.catalog.editions[position]
        rows = [cells for row in response.css("tr") if (cells := self._cells(row))]
        if not rows:
            self.logger.warning("No table on the ranking %s (HTTP %s).", response.url, response.status)
            return
        names, columns = self._columns(rows[0])
        if names is None or not columns:
            self.logger.warning("The ranking %s has no IaaS revenue columns: %r.", response.url, rows[0])
            return
        changed: Dict[str, None] = {}
        newest = max(column[1] for column in columns)
        for cells in rows[1:]:
            player = self.catalog.player_of(cells[names]) if names < len(cells) else None
            if player is None:
                continue
            for place, year, divisor in columns:
                digits = self.NOT_DIGITS.sub("", cells[place]) if place < len(cells) else ""
                if digits and int(digits) and self._keep(year, player, int(digits) / divisor, year != newest, position):
                    changed[year] = None
        self.logger.info("CNews ranking %s: years changed %s.", edition.title, list(changed))
        for year in changed:
            yield self._report(year, response.url, edition)
