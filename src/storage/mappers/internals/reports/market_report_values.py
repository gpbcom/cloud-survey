# Standard Library Imports.
from datetime import date
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from storage.internals.crawls.crawl_id_values import CrawlIdValues
from storage.internals.sources.source_values import SourceValues


class MarketReportValues(SourceValues, CrawlIdValues):
    """The values of a `market_reports` row, but its identifier.

    Attributes:
        period (str): The quarter, half-year or year.
        region (str): The market region (a `MarketRegion` value).
        segment (str): The market segment (a `MarketSegment` value).
        currency (str): The currency of the amounts.
        market_size_bn (Optional[float]): The market size, in billions.
        twelve_month_bn (Optional[float]): The twelve-month market size.
        growth_pct (Optional[float]): The year-on-year growth, in percent.
        shares (List[Dict[str, JsonValue]]): The published market shares, as JSON.
        mentions (List[Dict[str, JsonValue]]): The providers named without a share, as JSON.
        revenues (List[Dict[str, JsonValue]]): The revenues published per player, as JSON.
        methodology_break (bool): Whether the figures are not comparable.
        source_url (str): The article publishing the figures.
        title (str): The article title.
        published (date): When the article was published.
        position (int): The position of the report in the statistics of the source.
    """

    period: str
    region: str
    segment: str
    currency: str
    market_size_bn: Optional[float]
    twelve_month_bn: Optional[float]
    growth_pct: Optional[float]
    shares: List[Dict[str, JsonValue]]
    mentions: List[Dict[str, JsonValue]]
    revenues: List[Dict[str, JsonValue]]
    methodology_break: bool
    source_url: str
    title: str
    published: date
    position: int
