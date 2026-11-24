from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, Iterator, List, Optional, Pattern, Set, Tuple, Union
from urllib.parse import urlparse

# Third Party Imports.
from pydantic import JsonValue
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.stats.base import BaseStatsCrawler
from crawler.stats.charts.chart_catalog_loader import ChartCatalogLoader
from crawler.stats.charts.chart_reader import ChartReader
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.charts.chart_catalog import ChartCatalog
from models.stats.charts.chart_spec import ChartSpec
from models.stats.charts.enums import ChartKind
from models.stats.charts.stated_share import StatedShare
from models.stats.market_report import MarketReport
from models.stats.market_share import MarketShare

type ShareKey = Tuple[str, MarketRegion, MarketSegment, MarketPlayer]
type ReportScope = Tuple[str, MarketRegion, MarketSegment]


class SynergyChartCrawler(BaseStatsCrawler):
    """Read the shares Synergy Research Group only publishes in its charts, and in the wordings of its older releases.

    Attributes:
        ARTICLES_URL (ClassVar[str]): The address of the articles.
        IMAGES_HOST (ClassVar[str]): The host of the chart images.
        DATELINE (ClassVar[Pattern[str]]): The dateline of a release, giving its publication date.
        IMAGE_FILE (ClassVar[Pattern[str]]): The address of an image.
        STATED_RANK (ClassVar[int]): The rank of a figure stated in words, the best one.
        CHART_RANK (ClassVar[int]): The rank of a reading of a chart of the later perimeter.
        PERIMETER_RANK (ClassVar[int]): The rank of a reading of a chart of an earlier perimeter.
        catalog (ChartCatalog): The charts and the stated figures to read.
        reader (ChartReader): Measures the charts.
        requested (Set[str]): The images already requested.
        shares (Dict[ShareKey, MarketShare]): The shares kept, by period, region, segment and player.
        ranks (Dict[ShareKey, Tuple[int, str]]): The rank and vintage of each share kept: the lowest wins.
        sizes (Dict[ReportScope, float]): The market sizes read, in billions.
        perimeters (Set[ReportScope]): The reports holding a share of an earlier perimeter.
        articles (Dict[str, Tuple[str, date]]): The title and publication date of each article read, by slug.

    Notes:
        - What this reads is listed in `conf/stats/synergy-charts.yaml`. These are past figures: a chart is read with
          its own calibration, and a chart of another size is left out rather than misread.
        - A stated figure is only kept while the article still says it: its quote is checked at each crawl.
        - A quarter given by several charts takes the earliest one, the way it was first published: Synergy restated
          its history at its reclassification of Q3 2024, so a later chart does not compare with the reports of the
          time.
        - Every reading is marked approximate, and carries the image it was measured on.
    """

    ARTICLES_URL: ClassVar[str] = "https://www.srgresearch.com/articles"
    IMAGES_HOST: ClassVar[str] = "https://srgresearch-public.s3.amazonaws.com/uploads"
    DATELINE: ClassVar[Pattern[str]] = re.compile(r"(?i:RENO, ?NV),? ([A-Z][a-z]+ \d{1,2},? \d{4})")
    IMAGE_FILE: ClassVar[Pattern[str]] = re.compile(r"\.(?:jpe?g|png)$", re.IGNORECASE)
    STATED_RANK: ClassVar[int] = 0
    CHART_RANK: ClassVar[int] = 1
    PERIMETER_RANK: ClassVar[int] = 2

    name = "synergy-charts"
    source: ClassVar[str] = "Synergy Research Group, read from its charts and older releases"
    catalogue_url: ClassVar[str] = ARTICLES_URL
    complement_urls: ClassVar[Tuple[str, ...]] = (IMAGES_HOST,)
    STREAM_EVERY_CHANGE: ClassVar[bool] = True
    download_delay: float = 1.5

    def __init__(
        self,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
        catalog: Optional[ChartCatalog] = None,
    ) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
            catalog (Optional[ChartCatalog]): What to read, `conf/stats/synergy-charts.yaml` by default.

        Raises:
            ChartCatalogFileError: If the default catalogue cannot be loaded.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.catalog = catalog if catalog else ChartCatalogLoader(self.logger).load()
        self.reader = ChartReader(self.logger)
        self.requested: Set[str] = set()
        self.shares: Dict[ShareKey, MarketShare] = {}
        self.ranks: Dict[ShareKey, Tuple[int, str]] = {}
        self.sizes: Dict[ReportScope, float] = {}
        self.perimeters: Set[ReportScope] = set()
        self.articles: Dict[str, Tuple[str, date]] = {}

    ############################
    # Internal Helpers Methods #
    ############################

    def _slug(self, url: str) -> str:
        """Get the slug of an article address.

        Args:
            url (str): The address.

        Returns:
            str: Its last path part.
        """
        return urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]

    def _keep(self, key: ShareKey, share: MarketShare, rank: Tuple[int, str]) -> bool:
        """Keep a share unless a better one is known.

        Args:
            key (ShareKey): Its period, region, segment and player.
            share (MarketShare): The share.
            rank (Tuple[int, str]): How it was read and its vintage: the lowest wins.

        Returns:
            bool: Whether it was kept.
        """
        known = self.ranks.get(key)
        if known is not None and known <= rank:
            self.logger.debug("%s in %s: %s kept over %s.", key[3], key[0], known, rank)
            return False
        self.shares[key] = share
        self.ranks[key] = rank
        return True

    def _report(self, scope: ReportScope, url: str, slug: str) -> MarketReport:
        """Build the report of a period from everything read so far.

        Args:
            scope (ReportScope): The period, the region and the market.
            url (str): The address reported as its source.
            slug (str): The article the figures come from.

        Returns:
            MarketReport: The report, in euros for Europe.
        """
        period, region, segment = scope
        title, published = self.articles.get(slug, (slug, date(int(period[:4]), 12, 31)))
        return MarketReport(
            period=period,
            region=region,
            segment=segment,
            currency="EUR" if region is MarketRegion.EUROPE else "USD",
            market_size_bn=self.sizes.get(scope),
            shares=[share for key, share in self.shares.items() if key[:3] == scope],
            methodology_break=scope in self.perimeters,
            source_url=url,
            title=title,
            published=published,
        )

    def _normalized(self, text: str) -> str:
        """Put a text in the form its comparison uses.

        Args:
            text (str): The text.

        Returns:
            str: The text with plain quotes and single spaces.
        """
        return re.sub(r"\s+", " ", re.sub(r"[\u2018\u2019]", "'", text)).strip()

    def _stated_reports(self, response: Response, text: str, slug: str) -> Iterator[MarketReport]:
        """Keep the figures an article states, while it still says them.

        Args:
            response (Response): The article.
            text (str): Its text.
            slug (str): Its slug.

        Yields:
            MarketReport: The report of each period holding a figure of this article.
        """
        entries: List[StatedShare] = [entry for entry in self.catalog.stated if entry.article == slug]
        for entry in entries:
            if self._normalized(entry.quote) not in text:
                self.logger.warning("The article %s no longer says %r: its figures are left out.", slug, entry.quote)
                continue
            scope = (entry.period, MarketRegion.WORLDWIDE, entry.segment)
            if entry.market_bn is not None:
                self.sizes[scope] = entry.market_bn
            for player, value in entry.shares.items():
                share = MarketShare(
                    player=player, share_pct=value, approximate=entry.approximate, source_url=response.url
                )
                self._keep((*scope, player), share, (self.STATED_RANK, entry.period))
            yield self._report(scope, response.url, slug)

    def _chart_reports(self, spec: ChartSpec, response: Response) -> Iterator[MarketReport]:
        """Measure a chart.

        Args:
            spec (ChartSpec): The chart.
            response (Response): The image.

        Yields:
            MarketReport: The report of each period holding a share or a size read from it.
        """
        periods: Set[str] = set()
        if spec.kind is ChartKind.MARKET_LINE:
            for period, size in self.reader.market(response.body, spec).items():
                self.sizes.setdefault((period, spec.region, spec.segment), round(size, 2))
                periods.add(period)
        else:
            rank = (self.PERIMETER_RANK if spec.perimeter else self.CHART_RANK, spec.vintage)
            for (period, player), value in self.reader.read(response.body, spec).items():
                share = MarketShare(player=player, share_pct=round(value, 1), approximate=True, source_url=response.url)
                scope = (period, spec.region, spec.segment)
                if self._keep((*scope, player), share, rank):
                    periods.add(period)
                    if spec.perimeter:
                        self.perimeters.add(scope)
                    else:
                        self.perimeters.discard(scope)
                if spec.market_bn is not None:
                    self.sizes.setdefault(scope, spec.market_bn)
        self.logger.info("Chart %s: %d periods hold a reading.", spec.image, len(periods))
        for period in sorted(periods):
            yield self._report((period, spec.region, spec.segment), response.url, spec.article)

    def _article_requests(self, response: Response) -> Iterator[Request]:
        """Request the chart images of an article.

        Args:
            response (Response): The article.

        Yields:
            Request: Each image of the catalogue the article shows, once.
        """
        slug = self._slug(response.url)
        wanted = {spec.image for spec in self.catalog.charts if spec.article == slug}
        sources = [str(source) for source in response.css("img::attr(src)").getall()]
        for image in sorted(wanted):
            found = next((source for source in sources if source.rsplit("/", 1)[-1].split("?")[0] == image), None)
            if found is None:
                self.logger.warning("The article %s no longer shows the chart %s.", slug, image)
            elif found not in self.requested:
                self.requested.add(found)
                yield Request(found)
        self.logger.debug("Article %s: %d chart images wanted.", slug, len(wanted))

    ############################
    # Publicly Exposed Methods #
    ############################

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the articles of the catalogue.

        Yields:
            Request: Each article.
        """
        slugs = self.catalog.articles()
        self.logger.info("Reading %d Synergy articles for their charts and stated figures.", len(slugs))
        for slug in slugs:
            yield Request(f"{self.ARTICLES_URL}/{slug}")

    def extract_reports(self, response: Response) -> Iterator[MarketReport]:
        """Extract the reports of an article (its stated figures) or of a chart image (its readings).

        Args:
            response (Response): The article or the image.

        Yields:
            MarketReport: The report of each period holding a figure of it.
        """
        if self.IMAGE_FILE.search(urlparse(response.url).path):
            image = self._slug(response.url)
            for spec in self.catalog.charts:
                if spec.image == image:
                    yield from self._chart_reports(spec, response)
            return
        slug = self._slug(response.url)
        body = response.css("div.article").first
        raw = " ".join(str(part) for part in body.xpath(".//text()").getall()) if body is not None else ""
        text = self._normalized(raw)
        heading = response.css("div.article h2").first
        title = self._clean_text(heading.get_all_text(separator=" ", strip=True)) if heading is not None else ""
        dateline = self.DATELINE.search(text)
        if dateline is None:
            self.logger.warning("The article %s has no dateline: its figures are dated by their period.", slug)
        else:
            day = datetime.strptime(dateline.group(1).replace(",", ""), "%B %d %Y").date()
            self.articles[slug] = (title or slug, day)
        yield from self._stated_reports(response, text, slug)

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Request the images of an article and stream its stated figures, or stream the readings of an image.

        Args:
            response (Response): An article or an image.

        Yields:
            Union[Dict[str, JsonValue], Request]: The image requests and the reports.
        """
        if not self.IMAGE_FILE.search(urlparse(response.url).path):
            for request in self._article_requests(response):
                yield request
        async for item in super().parse(response):
            yield item
