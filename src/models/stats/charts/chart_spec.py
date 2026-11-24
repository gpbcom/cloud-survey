from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Dict, List, Optional, Pattern, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.charts.enums import ChartKind
from models.stats.exception import InvalidChartSpecError


class ChartSpec(BaseModel):
    """How to read a chart a market research firm publishes as an image: where its axes and its series are.

    Attributes:
        COLOR (ClassVar[Pattern[str]]): The format of a colour.
        PERIOD (ClassVar[Pattern[str]]): The format of a quarter.
        ANY_PERIOD (ClassVar[Pattern[str]]): The format of a quarter, a half-year or a year.
        article (str): The slug of the article showing the chart.
        image (str): The file name of the image.
        vintage (str): The quarter of the article: when several charts give a quarter, the earliest one is kept.
        kind (ChartKind): How the chart draws its figures.
        size (Tuple[int, int]): The width and height of the image: another size means the calibration no longer applies.
        region (MarketRegion): The market region of the shares.
        segment (MarketSegment): The market of the shares.
        perimeter (bool): Whether the shares have another perimeter than the later reports of that market.
        stroke (Optional[int]): The thickest the line of a chart with thick lines may look, in pixels.
        tolerance (int): How far a pixel may be from a colour of the chart (sum of its three channels).
        first (Optional[str]): The first quarter of a time axis.
        last (Optional[str]): The last quarter of a time axis.
        periods (List[str]): The periods of a time axis which is not quarterly, oldest first (years, a half-year).
        period (Optional[str]): The quarter of a chart of one quarter.
        market_bn (Optional[float]): The market size of the quarter, turning a revenue axis into shares.
        x_axis (List[Tuple[float, float]]): Two points of the horizontal axis, as (value, pixel).
        y_axis (List[Tuple[float, float]]): Two points of the vertical axis, as (value, pixel).
        series (Dict[MarketPlayer, str]): The colour of each player, `#rrggbb`.
        rows (Dict[MarketPlayer, int]): The pixel row crossing the bar of each player.
        seeds (Dict[MarketPlayer, Tuple[int, int]]): A pixel inside the bubble of each player, as (x, y).
        center (Optional[Tuple[int, int]]): The center of a pie, as (x, y).
        radius (Optional[int]): The radius a pie is read at, in pixels.
        market_color (Optional[str]): The colour of the market size line of a chart of the market size.
    """

    COLOR: ClassVar[Pattern[str]] = re.compile(r"^#[0-9a-f]{6}$")
    PERIOD: ClassVar[Pattern[str]] = re.compile(r"^\d{4}Q[1-4]$")
    ANY_PERIOD: ClassVar[Pattern[str]] = re.compile(r"^\d{4}(Q[1-4]|H[12])?$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    article: str = Field(min_length=1, description="The slug of the article.")
    image: str = Field(min_length=1, description="The file name of the image.")
    vintage: str = Field(description="The quarter of the article.")
    kind: ChartKind = Field(description="How the chart draws its figures.")
    size: Tuple[int, int] = Field(description="The width and height of the image.")
    region: MarketRegion = Field(default=MarketRegion.WORLDWIDE, description="The market region of the shares.")
    segment: MarketSegment = Field(default=MarketSegment.CLOUD_INFRASTRUCTURE, description="The market of the shares.")
    perimeter: bool = Field(default=False, description="Whether the shares have an earlier perimeter.")
    stroke: Optional[int] = Field(default=None, gt=0, description="The thickest a line may look, in pixels.")
    tolerance: int = Field(default=60, gt=0, description="How far a pixel may be from a colour.")
    first: Optional[str] = Field(default=None, description="The first quarter of a time axis.")
    last: Optional[str] = Field(default=None, description="The last quarter of a time axis.")
    periods: List[str] = Field(default_factory=list, description="The periods of a time axis not quarterly.")
    period: Optional[str] = Field(default=None, description="The quarter of a chart of one quarter.")
    market_bn: Optional[float] = Field(default=None, gt=0, description="The market size of the quarter.")
    x_axis: List[Tuple[float, float]] = Field(default_factory=list, description="Two points of the horizontal axis.")
    y_axis: List[Tuple[float, float]] = Field(default_factory=list, description="Two points of the vertical axis.")
    series: Dict[MarketPlayer, str] = Field(default_factory=dict, description="The colour of each player.")
    rows: Dict[MarketPlayer, int] = Field(default_factory=dict, description="The row crossing each bar.")
    seeds: Dict[MarketPlayer, Tuple[int, int]] = Field(default_factory=dict, description="A pixel in each bubble.")
    center: Optional[Tuple[int, int]] = Field(default=None, description="The center of a pie.")
    radius: Optional[int] = Field(default=None, gt=0, description="The radius a pie is read at.")
    market_color: Optional[str] = Field(default=None, description="The colour of the market size line.")

    @field_validator("vintage", "first", "last", "period", mode="before")
    def validate_quarter(cls, value: JsonValue) -> JsonValue:
        """Validate a raw quarter: written `YYYYQn`.

        Args:
            value (JsonValue): The raw quarter.

        Returns:
            JsonValue: The quarter.

        Raises:
            InvalidChartSpecError: If it is not written `YYYYQn`.
        """
        if value is not None and not (isinstance(value, str) and cls.PERIOD.match(value)):
            raise InvalidChartSpecError(f"a quarter must be written YYYYQn, got {value!r}.")
        return value

    @field_validator("periods", mode="before")
    def validate_periods(cls, value: JsonValue) -> JsonValue:
        """Validate raw periods: each a quarter, a half-year or a year.

        Args:
            value (JsonValue): The raw periods.

        Returns:
            JsonValue: The periods.

        Raises:
            InvalidChartSpecError: If one is not written `YYYY`, `YYYYQn` or `YYYYHn`.
        """
        if value is None:
            return []
        if not (isinstance(value, list) and all(isinstance(one, str) and cls.ANY_PERIOD.match(one) for one in value)):
            raise InvalidChartSpecError(f"periods must be written YYYY, YYYYQn or YYYYHn, got {value!r}.")
        return value

    @field_validator("x_axis", "y_axis", mode="before")
    def validate_axis(cls, value: JsonValue) -> JsonValue:
        """Validate a raw axis: none, or two points at different pixels.

        Args:
            value (JsonValue): The raw axis.

        Returns:
            JsonValue: The axis.

        Raises:
            InvalidChartSpecError: If it is not two (value, pixel) points at different pixels.
        """
        if value in (None, []):
            return []
        if not isinstance(value, list) or len(value) != 2:
            raise InvalidChartSpecError(f"an axis needs two (value, pixel) points, got {value!r}.")
        first, second = value
        if not (isinstance(first, list) and isinstance(second, list) and len(first) == len(second) == 2):
            raise InvalidChartSpecError(f"an axis needs two (value, pixel) points, got {value!r}.")
        if first[1] == second[1]:
            raise InvalidChartSpecError(f"the points of an axis must be at different pixels, got {value!r}.")
        return value

    @field_validator("series", mode="before")
    def validate_series(cls, value: JsonValue) -> JsonValue:
        """Validate the raw colours: `#rrggbb`, lower-cased.

        Args:
            value (JsonValue): The raw colours, by player.

        Returns:
            JsonValue: The colours.

        Raises:
            InvalidChartSpecError: If a colour is not written `#rrggbb`.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidChartSpecError(f"the series must give a colour per player, got {value!r}.")
        for color in value.values():
            if not (isinstance(color, str) and cls.COLOR.match(color.lower())):
                raise InvalidChartSpecError(f"a colour must be written #rrggbb, got {color!r}.")
        return {player: str(color).lower() for player, color in value.items()}

    @field_validator("market_color", mode="before")
    def validate_market_color(cls, value: JsonValue) -> JsonValue:
        """Validate the raw colour of the market line: `#rrggbb`, lower-cased, when there is one.

        Args:
            value (JsonValue): The raw colour.

        Returns:
            JsonValue: The colour.

        Raises:
            InvalidChartSpecError: If it is not written `#rrggbb`.
        """
        if value is None:
            return None
        if not (isinstance(value, str) and cls.COLOR.match(value.lower())):
            raise InvalidChartSpecError(f"a colour must be written #rrggbb, got {value!r}.")
        return value.lower()

    def quarters(self) -> List[str]:
        """List the quarters of a time axis, or the quarter of a chart of one quarter.

        Returns:
            List[str]: The quarters, oldest first, or the periods of an axis which is not quarterly.
        """
        if self.periods:
            return list(self.periods)
        if self.first is None or self.last is None:
            return [self.period] if self.period else []
        start = int(self.first[:4]) * 4 + int(self.first[-1]) - 1
        end = int(self.last[:4]) * 4 + int(self.last[-1]) - 1
        return [f"{index // 4}Q{index % 4 + 1}" for index in range(start, end + 1)]
