from __future__ import annotations

# Standard Library Imports.
import html
import re
from io import BytesIO
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, Iterator, List, Optional, Pattern, Tuple, Union

# Third Party Imports.
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from scrapling.spiders import Request, Response

# First Party Imports.
from conf import HOME_MARKETS_DIR
from crawler.stats.base import BaseStatsCrawler, ReportKey
from crawler.stats.home.catalog_loader import StatsCatalogLoader
from models.cloud.enums import MarketPlayer
from models.stats.home.quoted_catalog import QuotedCatalog
from models.stats.home.quoted_figure import QuotedFigure
from models.stats.market_report import MarketReport
from models.stats.market_share import MarketShare


class BaseQuotedMarketCrawler(BaseStatsCrawler):
    """Read the shares of a home market that the press or a regulator states, while the page still says them.

    Attributes:
        PDF_MAGIC (ClassVar[bytes]): How a PDF file starts.
        ENCODINGS (ClassVar[Tuple[str, ...]]): The encodings tried on a page: the Chinese press often writes gb18030.
        NOT_TEXT (ClassVar[Pattern[str]]): The scripts and styles of a page.
        TAG (ClassVar[Pattern[str]]): A tag of a page.
        SPACES (ClassVar[Pattern[str]]): Any white space.
        CATALOGUE (ClassVar[str]): The catalogue file of the crawler, in `conf/stats/home-markets/`.
        catalog (QuotedCatalog): The figures to read.
        kept (Dict[ReportKey, MarketReport]): The report of each period, region and segment, built so far.

    Notes:
        - The market firms sell these figures: what is public is what the press quotes of them. So each figure is typed
          in the catalogue with the words stating it, and these words are checked at each crawl: a page which no longer
          says them gives nothing and a warning, and nothing is guessed.
        - `robots.txt` is not obeyed (the user's choice, as for the price sources), and the user chose to read the hosts
          refusing plain requests: through the Chrome-impersonating session of the crawl, or the visible browser for a
          page marked `browser`, which solves a Cloudflare challenge. It starts only when such a page is requested. No
          login is used: a page under a subscriber wall gives what it shows a visitor. The pages are read one at a time.
        - White space is ignored when comparing: a PDF breaks its lines anywhere, and Chinese pages space their figures.
        - A period stated by several pages keeps the first page's figures, the next ones only add the missing players.
    """

    PDF_MAGIC: ClassVar[bytes] = b"%PDF"
    ENCODINGS: ClassVar[Tuple[str, ...]] = ("utf-8", "gb18030")
    NOT_TEXT: ClassVar[Pattern[str]] = re.compile(r"(?s)<(script|style)\b.*?</\1>")
    TAG: ClassVar[Pattern[str]] = re.compile(r"<[^>]+>")
    SPACES: ClassVar[Pattern[str]] = re.compile(r"\s+")
    CATALOGUE: ClassVar[str] = ""

    STREAM_EVERY_CHANGE: ClassVar[bool] = True
    solve_cloudflare: ClassVar[bool] = True
    robots_txt_obey: bool = False
    download_delay: float = 2.0

    def __init__(
        self,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
        catalog: Optional[QuotedCatalog] = None,
    ) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
            catalog (Optional[QuotedCatalog]): What to read, the file `CATALOGUE` by default.

        Raises:
            StatsCatalogFileError: If the default catalogue cannot be loaded.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.catalog = (
            catalog
            if catalog
            else StatsCatalogLoader(self.logger).load(HOME_MARKETS_DIR / self.CATALOGUE, QuotedCatalog)
        )
        self.allowed_domains = set()
        self.kept: Dict[ReportKey, MarketReport] = {}
        self.logger.debug("%s crawler ready: %d quoted figures.", self.name, len(self.catalog.figures))

    ############################
    # Internal Helpers Methods #
    ############################

    def _squeezed(self, text: str) -> str:
        """Put a text in the form its comparison uses.

        Args:
            text (str): The text.

        Returns:
            str: The text without any white space.
        """
        return self.SPACES.sub("", text)

    def _pdf_text(self, content: bytes, url: str) -> str:
        """Extract the text of a PDF.

        Args:
            content (bytes): The file.
            url (str): Its address, for the logs.

        Returns:
            str: The text of its pages, empty when the file cannot be read.
        """
        try:
            pages: List[str] = [page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages]
        except (PyPdfError, ValueError, KeyError, OSError) as e:
            self.logger.error("The PDF %s cannot be read: %r", url, e)
            return ""
        self.logger.debug("PDF %s: %d pages.", url, len(pages))
        return " ".join(pages)

    def _readable_text(self, content: bytes, url: str) -> str:
        """Extract the text of a page or a PDF.

        Args:
            content (bytes): The body.
            url (str): Its address, for the logs.

        Returns:
            str: The text, without markup.
        """
        if content.startswith(self.PDF_MAGIC):
            self.logger.debug("%s is a PDF.", url)
            return self._pdf_text(content, url)
        decoded = ""
        for encoding in self.ENCODINGS:
            try:
                decoded = content.decode(encoding)
                break
            except UnicodeDecodeError:
                self.logger.debug("%s is not %s.", url, encoding)
        if not decoded:
            self.logger.warning("The encoding of %s is unknown: its undecodable bytes are dropped.", url)
            decoded = content.decode(self.ENCODINGS[0], "ignore")
        return html.unescape(self.TAG.sub(" ", self.NOT_TEXT.sub(" ", decoded)))

    def _shares(self, figure: QuotedFigure, source_url: str) -> Dict[MarketPlayer, MarketShare]:
        """Build the shares a figure states.

        Args:
            figure (QuotedFigure): The figure.
            source_url (str): The page of the report: a share of another page is marked with its own.

        Returns:
            Dict[MarketPlayer, MarketShare]: The shares, by player.
        """
        marked = None if figure.url == source_url else figure.url
        shares = {
            player: MarketShare(
                player=player,
                share_pct=value,
                approximate=figure.approximate,
                part_of=figure.part_of,
                source_url=marked,
            )
            for player, value in figure.shares.items()
        }
        for player, (low, high) in figure.bands.items():
            shares[player] = MarketShare(
                player=player,
                share_pct=(low + high) / 2,
                share_low_pct=low,
                share_high_pct=high,
                approximate=True,
                source_url=marked,
            )
        self.logger.debug("%d shares stated for %s by %s.", len(shares), figure.period, figure.url)
        return shares

    def _report(self, figure: QuotedFigure) -> MarketReport:
        """Add a figure to the report of its period, region and segment.

        Args:
            figure (QuotedFigure): The figure, whose page still states it.

        Returns:
            MarketReport: The report with the figure's shares and the ones known before, the earlier winning.
        """
        key = (figure.period, figure.region, figure.segment)
        known = self.kept.get(key)
        if known is None:
            report = MarketReport(
                period=figure.period,
                region=figure.region,
                segment=figure.segment,
                currency=figure.currency,
                market_size_bn=figure.market_bn,
                shares=list(self._shares(figure, figure.url).values()),
                methodology_break=figure.methodology_break,
                source_url=figure.url,
                title=figure.title,
                published=figure.published,
            )
        else:
            players = {share.player for share in known.shares}
            added = [share for player, share in self._shares(figure, known.source_url).items() if player not in players]
            size = known.market_size_bn if known.market_size_bn is not None else figure.market_bn
            report = MarketReport.model_validate(
                {**known.model_dump(), "shares": [*known.shares, *added], "market_size_bn": size}
            )
            self.logger.debug("%d players added to the %s report by %s.", len(added), figure.period, figure.url)
        self.kept[key] = report
        return report

    ############################
    # Publicly Exposed Methods #
    ############################

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the pages of the catalogue.

        Yields:
            Request: Each page, once.
        """
        pages = self.catalog.pages()
        in_browser = {figure.url for figure in self.catalog.figures if figure.browser}
        self.logger.info(
            "Reading %d pages for the %s figures, %d in a browser.", len(pages), self.name, len(in_browser)
        )
        for page in pages:
            if page in in_browser:
                yield Request(page, sid=self._browser_session_id(), meta={"page": page})
            else:
                yield Request(page, meta={"page": page})

    def extract_reports(self, response: Response) -> Iterator[MarketReport]:
        """Keep the figures a page states, while it still says them.

        Args:
            response (Response): The page.

        Yields:
            MarketReport: The report of each period holding a figure of this page.
        """
        page = str(response.meta.get("page", response.url))
        figures = [figure for figure in self.catalog.figures if figure.url == page]
        if not figures:
            self.logger.warning("The page %s is not in the %s catalogue.", response.url, self.name)
            return
        text = self._squeezed(self._readable_text(response.body, page))
        for figure in figures:
            missing = [quote for quote in figure.quotes if self._squeezed(quote) not in text]
            if missing:
                self.logger.warning(
                    "%s (HTTP %s) no longer says %r: its %s figures are left out.",
                    page,
                    response.status,
                    missing[0],
                    figure.period,
                )
                continue
            yield self._report(figure)
