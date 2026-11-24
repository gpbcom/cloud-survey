from __future__ import annotations

# Standard Library Imports.
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, Iterator, List, Optional, Pattern, Set, Tuple, Union
from urllib.parse import urlparse

# Third Party Imports.
from pydantic import JsonValue
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.exception import CatalogueFormatError
from crawler.stats.base import BaseStatsCrawler
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.market_report import LEADERS, MarketReport
from models.stats.market_share import MarketShare

type ShareKey = Tuple[str, MarketPlayer]


class CrnMarketShareCrawler(BaseStatsCrawler):
    """Read the shares of the Synergy Research Group market data that CRN states in its quarterly articles.

    Attributes:
        SITEMAP_URL (ClassVar[str]): The index of CRN's sitemaps.
        ARTICLE_SITEMAP (ClassVar[Pattern[str]]): The sitemaps listing the cloud news.
        LOCATION (ClassVar[Pattern[str]]): An address of a sitemap.
        ARTICLE_PATH (ClassVar[Pattern[str]]): The address of a quarterly cloud market share article.
        PLAYERS (ClassVar[Dict[str, MarketPlayer]]): The players read, by the names CRN writes, the longest first.
        NAME (ClassVar[Pattern[str]]): A name of `PLAYERS`.
        TITLE_QUARTER (ClassVar[Pattern[str]]): The quarter of a title, its year optional.
        QUARTER (ClassVar[Pattern[str]]): A quarter of the text, written `Q2 2025`.
        ORDINAL_QUARTER (ClassVar[Pattern[str]]): A quarter of the text, written `second quarter of 2025`.
        ORDINALS (ClassVar[Dict[str, int]]): The number of each quarter written in words.
        SECTION (ClassVar[Pattern[str]]): The heading of a ranked player, e.g. `No. 5 (Tied): Oracle`.
        OTHERS_HEADING (ClassVar[Pattern[str]]): The heading of the players after the ranked ones.
        SECTION_LINE (ClassVar[Pattern[str]]): A dated share of the player of the section.
        PLAYER_LINE (ClassVar[Pattern[str]]): A line giving the share of a named player.
        CLAIM (ClassVar[Pattern[str]]): A share stated in a sentence.
        OTHER_LIST (ClassVar[Pattern[str]]): The sentence listing the players with 1% of the market.
        NOT_A_QUARTER (ClassVar[Pattern[str]]): The words of a sentence which is not about the share of the quarter.
        SENTENCE (ClassVar[Pattern[str]]): Where a sentence ends.
        MAX_SHARE (ClassVar[int]): The largest plausible share of a player, in percent.
        requested (Set[str]): The addresses already requested.
        shares (Dict[ShareKey, MarketShare]): The shares read so far, by quarter and player.
        own_quarter (Set[ShareKey]): The shares read from the article of their own quarter.

    Notes:
        - Synergy Research Group's press releases rarely state the shares of the smaller players (they are in its chart
          images), while CRN publishes Synergy's figures in words every quarter. These are its figures reported by CRN,
          so they share the definition of the Synergy reports (`MarketStatistics.merged_with` adds them to these).
        - Only what an article states is read, in whole percents as CRN writes them. A sentence about a past level, or
          a pronoun without a name ("All three companies won 2 percent"), gives nothing: a quarter stays empty rather
          than guessed.
        - A share dated in the article is taken at its stated date, even when it looks like a slip of the article
          (`Tencent Market Share Q4 2022` in the article of Q4 2023). The article of a quarter wins over what another
          article says of that quarter.
    """

    SITEMAP_URL: ClassVar[str] = "https://www.crn.com/sitemap-index.xml"
    ARTICLE_SITEMAP: ClassVar[Pattern[str]] = re.compile(r"/cloud-news[\w-]*sitemap\.xml$")
    LOCATION: ClassVar[Pattern[str]] = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
    ARTICLE_PATH: ClassVar[Pattern[str]] = re.compile(r"^/news/cloud/(?:\d{4}/)?[^/]*cloud-market-share[^/]*$")
    PLAYERS: ClassVar[Dict[str, MarketPlayer]] = {
        "Amazon Web Services": MarketPlayer.AMAZON,
        "Microsoft Azure": MarketPlayer.MICROSOFT,
        "Alibaba Cloud": MarketPlayer.ALIBABA,
        "Google Cloud": MarketPlayer.GOOGLE,
        "IBM/Kyndryl": MarketPlayer.IBM,
        "Microsoft": MarketPlayer.MICROSOFT,
        "Alibaba": MarketPlayer.ALIBABA,
        "Tencent": MarketPlayer.TENCENT,
        "Amazon": MarketPlayer.AMAZON,
        "Google": MarketPlayer.GOOGLE,
        "Oracle": MarketPlayer.ORACLE,
        "Huawei": MarketPlayer.HUAWEI,
        "AWS": MarketPlayer.AMAZON,
        "IBM": MarketPlayer.IBM,
    }
    NAME: ClassVar[Pattern[str]] = re.compile(r"\b(" + "|".join(re.escape(name) for name in PLAYERS) + r")\b")
    TITLE_QUARTER: ClassVar[Pattern[str]] = re.compile(r"\bQ([1-4])(?:\s+(\d{4}))?\b")
    QUARTER: ClassVar[Pattern[str]] = re.compile(r"\bQ([1-4]) (\d{4})\b")
    ORDINAL_QUARTER: ClassVar[Pattern[str]] = re.compile(
        r"\b(first|second|third|fourth)[- ]+quarter(?: of)? (\d{4})\b", re.IGNORECASE
    )
    ORDINALS: ClassVar[Dict[str, int]] = {"first": 1, "second": 2, "third": 3, "fourth": 4}
    SECTION: ClassVar[Pattern[str]] = re.compile(r"^No\. ?\d+(?: \(Tied\))?: (.+)$")
    OTHERS_HEADING: ClassVar[Pattern[str]] = re.compile(r"^Other\b.{0,60}\b(?:Leaders|Market)\b", re.IGNORECASE)
    SECTION_LINE: ClassVar[Pattern[str]] = re.compile(
        r"^Q([1-4]) (\d{4}) Market Share: (\d{1,2})\s*(?:percent|%)$", re.I
    )
    PLAYER_LINE: ClassVar[Pattern[str]] = re.compile(
        r"^(?P<name>[A-Z][\w/ ]*?)(?: Q(?P<q1>[1-4]) (?P<y1>\d{4}))?(?: Market Share)?"
        r"(?: Q(?P<q2>[1-4]) (?P<y2>\d{4}))?: (?P<value>\d{1,2})\s*(?:percent|%)$",
        re.IGNORECASE,
    )
    CLAIM: ClassVar[Pattern[str]] = re.compile(
        r"\b(?:won|win+ing|captur\w+|achiev\w+|generat\w+|owns?|owning|with|place at|then \w+ at)\s+"
        r"(?:a\s+)?(?P<hedge>about |around |approximately |roughly |nearly )?(?P<value>\d{1,2}) percent\b"
    )
    OTHER_LIST: ClassVar[Pattern[str]] = re.compile(
        r"\b(?:companies|vendors)\b.*?\b1 percent\b(?P<rest>.*?)\b(?:include|were)\b (?P<names>.+)$"
    )
    NOT_A_QUARTER: ClassVar[Pattern[str]] = re.compile(
        r"\b(?:hover\w*|consistently|typically|constantly|between|past (?:several|three|five)|every quarter"
        r"|each quarter|since|used to|prior to|sitting|billion|revenue|sales|in China|Chinese market)\b",
        re.IGNORECASE,
    )
    SENTENCE: ClassVar[Pattern[str]] = re.compile(r"(?<=[.!?])\s+(?=[A-Z\u201c\u2018\"])")
    MAX_SHARE: ClassVar[int] = 50

    name = "crn"
    source: ClassVar[str] = "CRN, reporting Synergy Research Group"
    catalogue_url: ClassVar[str] = SITEMAP_URL
    STREAM_EVERY_CHANGE: ClassVar[bool] = True
    download_delay: float = 2.0

    def __init__(self, crawldir: Optional[Union[str, Path]] = None, interval: float = 300.0) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.requested: Set[str] = set()
        self.shares: Dict[ShareKey, MarketShare] = {}
        self.own_quarter: Set[ShareKey] = set()
        self.logger.debug("CRN market share crawler ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _period(self, quarter: Union[str, int], year: Union[str, int]) -> str:
        """Write a quarter.

        Args:
            quarter (Union[str, int]): Its number.
            year (Union[str, int]): Its year.

        Returns:
            str: The quarter, written `YYYYQn`.
        """
        return f"{year}Q{quarter}"

    def _article_period(self, title: str, lines: List[str]) -> Optional[str]:
        """Find the quarter an article is about.

        Args:
            title (str): Its title.
            lines (List[str]): Its text, a line per paragraph.

        Returns:
            Optional[str]: The quarter of its title, the year taken from the text when the title has none. `None` for
                an article about no quarter.
        """
        found = self.TITLE_QUARTER.search(title)
        if found is None:
            self.logger.debug("The title %r names no quarter.", title)
            return None
        if found.group(2):
            return self._period(found.group(1), found.group(2))
        text = " ".join(lines)
        years = Counter(year for quarter, year in self.QUARTER.findall(text) if quarter == found.group(1))
        for word, year in self.ORDINAL_QUARTER.findall(text):
            if self.ORDINALS[word.casefold()] == int(found.group(1)):
                years[year] += 1
        if not years:
            self.logger.warning("No year of quarter %s in the text of %r.", found.group(1), title)
            return None
        return self._period(found.group(1), years.most_common(1)[0][0])

    def _player(self, text: str) -> Optional[MarketPlayer]:
        """Get the player a heading or a line is about.

        Args:
            text (str): The text, starting with the name.

        Returns:
            Optional[MarketPlayer]: The player, `None` for another name (e.g. Salesforce, not a provider).
        """
        found = self.NAME.match(text)
        return self.PLAYERS[found.group(1)] if found else None

    def _read(
        self, found: Dict[ShareKey, MarketShare], period: str, player: MarketPlayer, value: int, approximate: bool
    ) -> None:
        """Keep a share an article states, unless the article stated it more directly already.

        Args:
            found (Dict[ShareKey, MarketShare]): The shares of the article, the most direct statement first.
            period (str): The quarter.
            player (MarketPlayer): The player.
            value (int): The share, in percent.
            approximate (bool): Whether it is stated as an approximation.
        """
        if not 0 < value <= self.MAX_SHARE:
            self.logger.warning("Share of %s in %s left out: %d%% is not plausible.", player, period, value)
            return
        found.setdefault((period, player), MarketShare(player=player, share_pct=value, approximate=approximate))

    def _read_lines(
        self, lines: List[str], period: str, found: Dict[ShareKey, MarketShare]
    ) -> Dict[MarketPlayer, List[str]]:
        """Read the shares written as lines, and gather the sentences of each ranked player.

        Args:
            lines (List[str]): The text of the article.
            period (str): The quarter of the article.
            found (Dict[ShareKey, MarketShare]): The shares of the article, completed.

        Returns:
            Dict[MarketPlayer, List[str]]: The lines of the section of each ranked player.
        """
        sections: Dict[MarketPlayer, List[str]] = {}
        current: Optional[MarketPlayer] = None
        for line in lines:
            heading = self.SECTION.match(line)
            if heading:
                current = self._player(heading.group(1))
                if current is not None:
                    sections.setdefault(current, [])
                continue
            if self.OTHERS_HEADING.match(line):
                current = None
                continue
            dated = self.SECTION_LINE.match(line)
            if dated:
                if current is not None:
                    self._read(found, self._period(dated.group(1), dated.group(2)), current, int(dated.group(3)), False)
                continue
            named = self.PLAYER_LINE.match(line)
            if named:
                player = self._player(named.group("name"))
                if player is not None:
                    quarter, year = named.group("q1") or named.group("q2"), named.group("y1") or named.group("y2")
                    stated = self._period(quarter, year) if quarter else period
                    self._read(found, stated, player, int(named.group("value")), False)
                continue
            if current is not None:
                sections[current].append(line)
        self.logger.debug("%d ranked players and %d lined shares read.", len(sections), len(found))
        return sections

    def _sentences(self, lines: List[str]) -> Iterator[str]:
        """Split paragraphs into the sentences which may state a share of the quarter.

        Args:
            lines (List[str]): The paragraphs.

        Yields:
            str: Each sentence not about a past level or a revenue.
        """
        for line in lines:
            for sentence in self.SENTENCE.split(line):
                if not self.NOT_A_QUARTER.search(sentence):
                    yield sentence

    def _read_sections(
        self, sections: Dict[MarketPlayer, List[str]], period: str, found: Dict[ShareKey, MarketShare]
    ) -> None:
        """Read the first share each ranked player's section states in a sentence, the name being optional there.

        Args:
            sections (Dict[MarketPlayer, List[str]]): The lines of each section.
            period (str): The quarter of the article.
            found (Dict[ShareKey, MarketShare]): The shares of the article, completed.
        """
        for player, lines in sections.items():
            claim = next(
                (match for sentence in self._sentences(lines) if (match := self.CLAIM.search(sentence))),
                None,
            )
            if claim is None:
                self.logger.debug("The section of %s states no share in a sentence.", player)
                continue
            self._read(found, period, player, int(claim.group("value")), claim.group("hedge") is not None)

    def _read_named(self, lines: List[str], period: str, found: Dict[ShareKey, MarketShare]) -> None:
        """Read the sentences giving several named players a share, and the list of those with 1%.

        Args:
            lines (List[str]): The text of the article.
            period (str): The quarter of the article.
            found (Dict[ShareKey, MarketShare]): The shares of the article, completed.

        Notes:
            In a clause, a share belongs to the names before it, so "Salesforce and Tencent tied at 3 percent, then
            Oracle at 2 percent" gives each its own.
        """
        for sentence in self._sentences(lines):
            listed = self.OTHER_LIST.search(sentence)
            if listed:
                stated = self.QUARTER.search(listed.group("rest"))
                quarter = self._period(stated.group(1), stated.group(2)) if stated else period
                for name in self.NAME.findall(listed.group("names")):
                    self._read(found, quarter, self.PLAYERS[name], 1, True)
                continue
            start = 0
            for claim in self.CLAIM.finditer(sentence):
                names = self.NAME.findall(sentence[start : claim.end()])
                if LEADERS.issubset({self.PLAYERS[name] for name in names}):
                    self.logger.debug("The combined share of the leaders is not the share of each: %s", sentence)
                    start = claim.end()
                    continue
                for name in names:
                    self._read(
                        found, period, self.PLAYERS[name], int(claim.group("value")), claim.group("hedge") is not None
                    )
                start = claim.end()

    def _keep(self, found: Dict[ShareKey, MarketShare], period: str, url: str) -> Set[str]:
        """Keep the shares of an article, the article of a quarter winning over what another one says of it.

        Args:
            found (Dict[ShareKey, MarketShare]): The shares of the article.
            period (str): The quarter of the article.
            url (str): The article.

        Returns:
            Set[str]: The quarters holding a share of this article.
        """
        kept: Set[str] = set()
        for key, share in found.items():
            own = key[0] == period
            known = self.shares.get(key)
            if known is not None and (key in self.own_quarter or not own):
                if known.share_pct != share.share_pct:
                    self.logger.warning(
                        "%s in %s: %g%% kept, %g%% in %s.", key[1], key[0], known.share_pct, share.share_pct, url
                    )
                continue
            self.shares[key] = share.model_copy(update={"source_url": url})
            if own:
                self.own_quarter.add(key)
            kept.add(key[0])
        self.logger.debug("%d quarters hold shares of %s.", len(kept), url)
        return kept

    def _published(self, response: Response) -> date:
        """Read when an article was published.

        Args:
            response (Response): The article.

        Returns:
            date: The day of its `publisheddate` meta tag.

        Raises:
            CatalogueFormatError: If the tag is missing or unreadable.
        """
        raw = response.css('meta[name="publisheddate"]::attr(content)').get() or ""
        try:
            return datetime.strptime(raw.split(",")[0] + "," + raw.split(",")[1], "%B %d, %Y").date()
        except (IndexError, ValueError) as e:
            self.logger.error("The CRN article %s has no readable date: %r.", response.url, raw)
            raise CatalogueFormatError(self.name, response.url, "the publication date is unreadable") from e

    def _sitemap_requests(self, response: Response) -> Iterator[Request]:
        """Request the cloud news sitemaps of the index, or the quarterly articles of a sitemap.

        Args:
            response (Response): The sitemap.

        Yields:
            Request: Each sitemap or article not requested yet.
        """
        locations = self.LOCATION.findall(response.body.decode("utf-8", "replace"))
        if not locations:
            self.logger.warning("The CRN sitemap %s lists nothing.", response.url)
        matched = [
            url
            for url in locations
            if self.ARTICLE_SITEMAP.search(urlparse(url).path) or self.ARTICLE_PATH.match(urlparse(url).path)
        ]
        for url in matched:
            if url not in self.requested:
                self.requested.add(url)
                yield Request(url)
        self.logger.info("CRN sitemap %s: %d of %d addresses followed.", response.url, len(matched), len(locations))

    ############################
    # Publicly Exposed Methods #
    ############################

    def extract_reports(self, response: Response) -> Iterator[MarketReport]:
        """Extract the shares of a quarterly article, as a report per quarter it dates.

        Args:
            response (Response): The article.

        Yields:
            MarketReport: The worldwide cloud infrastructure report of each quarter holding a share of this article,
                gathering what the articles read so far say of that quarter.

        Raises:
            CatalogueFormatError: If the article has no publication date.
        """
        heading = response.css("h1").first
        title = self._clean_text(heading.get_all_text(separator=" ", strip=True)) if heading is not None else ""
        title = title.removesuffix("| CRN").strip()
        lines = [
            text
            for paragraph in response.css("main p, main h2, main h3, main h4")
            if (text := self._clean_text(paragraph.get_all_text(separator=" ", strip=True)))
        ]
        period = self._article_period(title, lines)
        if period is None:
            self.logger.debug("The CRN article %s is not about a quarter.", response.url)
            return
        found: Dict[ShareKey, MarketShare] = {}
        sections = self._read_lines(lines, period, found)
        self._read_sections(sections, period, found)
        self._read_named(lines, period, found)
        if not found:
            self.logger.warning("No share read from the CRN article of %s: %s.", period, response.url)
            return
        published = self._published(response)
        for quarter in sorted(self._keep(found, period, response.url)):
            yield MarketReport(
                period=quarter,
                region=MarketRegion.WORLDWIDE,
                segment=MarketSegment.CLOUD_INFRASTRUCTURE,
                shares=[share for key, share in self.shares.items() if key[0] == quarter],
                source_url=response.url,
                title=title or response.url,
                published=published,
            )

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Follow the sitemaps, or read an article.

        Args:
            response (Response): A sitemap or an article.

        Yields:
            Union[Dict[str, JsonValue], Request]: The requests of a sitemap, or the reports of an article.
        """
        if urlparse(response.url).path.endswith(".xml"):
            self.logger.debug("Reading the CRN sitemap %s.", response.url)
            for request in self._sitemap_requests(response):
                yield request
            return
        self.logger.debug("Parsing the CRN article %s.", response.url)
        async for item in super().parse(response):
            yield item
