from __future__ import annotations

# Standard Library Imports.
import re
import unicodedata
from datetime import date
from typing import ClassVar, Dict, List, Optional, Pattern, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.exception import InvalidQuotedFigureError


class QuotedFigure(BaseModel):
    """Figures a page of the press or of a regulator states about a home market, with the words stating them.

    Attributes:
        PERIOD (ClassVar[Pattern[str]]): The format of a quarter, a half-year or a year.
        DECIMAL_COMMA (ClassVar[Pattern[str]]): A decimal comma, written by the Russian and European pages.
        SPACES (ClassVar[Pattern[str]]): Any white space: a PDF may break a figure ("11. 4%").
        url (str): The page.
        quotes (List[str]): The words stating the figures, checked against the page at each crawl.
        period (str): The quarter, half-year or year of the figures.
        region (MarketRegion): The market.
        segment (MarketSegment): The definition of the market.
        shares (Dict[MarketPlayer, float]): The share of each player, in percent, as the page states it.
        bands (Dict[MarketPlayer, Tuple[float, float]]): The share of each player a regulator publishes as a band.
        market_bn (Optional[float]): The market size stated, in billions.
        currency (str): The currency of the market size.
        approximate (bool): Whether the figures are stated as approximations ("about 2%").
        methodology_break (bool): Whether the figures do not compare with those of the previous periods.
        part_of (Optional[MarketPlayer]): The aggregate holding the shares, e.g. the published `others` of the period.
        browser (bool): Whether the page only answers a browser, a plain request getting HTTP 403.
        title (str): The title of the page.
        published (date): When the page was published.

    Notes:
        A share must appear in its quotes, in the form the page writes it: a typing error in the catalogue is an error
        at loading, not a false figure in the charts.
    """

    PERIOD: ClassVar[Pattern[str]] = re.compile(r"^\d{4}(Q[1-4]|H[12])?$")
    DECIMAL_COMMA: ClassVar[Pattern[str]] = re.compile(r"(?<=\d),(?=\d)")
    SPACES: ClassVar[Pattern[str]] = re.compile(r"\s+")

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(pattern=r"^https?://", description="The page.")
    quotes: List[str] = Field(description="The words stating the figures.")
    period: str = Field(description="The quarter, half-year or year of the figures.")
    region: MarketRegion = Field(description="The market.")
    segment: MarketSegment = Field(description="The definition of the market.")
    shares: Dict[MarketPlayer, float] = Field(default_factory=dict, description="The share of each player.")
    bands: Dict[MarketPlayer, Tuple[float, float]] = Field(default_factory=dict, description="The published bands.")
    market_bn: Optional[float] = Field(default=None, gt=0, description="The market size stated, in billions.")
    currency: str = Field(default="USD", pattern=r"^(USD|EUR|RUB)$", description="The currency of the market size.")
    approximate: bool = Field(default=False, description="Whether the figures are approximations.")
    methodology_break: bool = Field(default=False, description="Whether the figures do not compare with earlier ones.")
    part_of: Optional[MarketPlayer] = Field(default=None, description="The aggregate holding the shares.")
    browser: bool = Field(default=False, description="Whether the page only answers a browser.")
    title: str = Field(min_length=1, description="The title of the page.")
    published: date = Field(description="When the page was published.")

    @field_validator("quotes", mode="before")
    def validate_quotes(cls, value: JsonValue) -> JsonValue:
        """Validate the raw quotes: at least one, none empty.

        Args:
            value (JsonValue): The raw quotes.

        Returns:
            JsonValue: The quotes.

        Raises:
            InvalidQuotedFigureError: If there is no quote, or an empty one.
        """
        if not (isinstance(value, list) and value and all(isinstance(quote, str) and quote.strip() for quote in value)):
            raise InvalidQuotedFigureError(f"a figure needs the words stating it, got {value!r}.")
        return value

    @field_validator("period", mode="before")
    def validate_period(cls, value: JsonValue) -> JsonValue:
        """Validate the raw period: a quarter, a half-year or a year.

        Args:
            value (JsonValue): The raw period.

        Returns:
            JsonValue: The period.

        Raises:
            InvalidQuotedFigureError: If it is not written `YYYY`, `YYYYQn` or `YYYYHn`.
        """
        if not (isinstance(value, str) and cls.PERIOD.match(value)):
            raise InvalidQuotedFigureError(f"a period must be written YYYY, YYYYQn or YYYYHn, got {value!r}.")
        return value

    @field_validator("shares", mode="before")
    def validate_shares(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw shares: each from 0 to 100, and written in the quotes.

        Args:
            value (JsonValue): The raw shares, by player.
            info (ValidationInfo): The fields validated so far.

        Returns:
            JsonValue: The shares.

        Raises:
            InvalidQuotedFigureError: If a share is not a number from 0 to 100, or its quotes do not state it.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidQuotedFigureError(f"the shares must be given per player, got {value!r}.")
        joined = unicodedata.normalize("NFKC", "|".join(info.data.get("quotes", [])))
        words = cls.DECIMAL_COMMA.sub(".", cls.SPACES.sub("", joined))
        for player, share in value.items():
            if not (isinstance(share, (int, float)) and 0 <= share <= 100):
                raise InvalidQuotedFigureError(f"a share must be a number from 0 to 100, got {share!r}.")
            if f"{share:g}" not in words:
                raise InvalidQuotedFigureError(f"the quotes do not state the {share:g}% of {player}.")
        return value

    @field_validator("bands", mode="before")
    def validate_bands(cls, value: JsonValue) -> JsonValue:
        """Validate the raw bands: two ordered numbers from 0 to 100.

        Args:
            value (JsonValue): The raw bands, by player.

        Returns:
            JsonValue: The bands.

        Raises:
            InvalidQuotedFigureError: If a band is not two ordered numbers from 0 to 100.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidQuotedFigureError(f"the bands must be given per player, got {value!r}.")
        for band in value.values():
            if not (isinstance(band, list) and len(band) == 2):
                raise InvalidQuotedFigureError(f"a band must be two numbers from 0 to 100, got {band!r}.")
            low, high = band
            if not (isinstance(low, (int, float)) and isinstance(high, (int, float)) and 0 <= low <= 100 >= high):
                raise InvalidQuotedFigureError(f"a band must be two numbers from 0 to 100, got {band!r}.")
            if low > high:
                raise InvalidQuotedFigureError(f"a band must be ordered, got {band!r}.")
        return value
