from __future__ import annotations

# Standard Library Imports.
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, Field

# First Party Imports.
from models.cloud.enums import MarketRegion, MarketSegment
from models.trends.enums import ChartMetric
from models.trends.metric_point import MetricPoint


class MetricSeries(BaseModel):
    """A series of a chart: the points of a provider, a player, a bloc, a delivery method or a software type.

    Attributes:
        key (str): The value of the grouping enum the series stands for (e.g. `amazon-web-services` or `eu`), `*` for
            the series merged together, empty for a series of the whole market.
        facet (Optional[str]): The value of the facet grouping of the chart (`ChartAxes.facet_by`) the series belongs
            to, e.g. a provider: one small chart per facet. `None` without facets.
        metric (Optional[ChartMetric]): The y metric of the series, for a line chart drawing several
            (`ChartAxes.extra_y`), `None` otherwise.
        region (Optional[MarketRegion]): The market region of a market statistics series.
        segment (Optional[MarketSegment]): The market segment of a market statistics series.
        currency (Optional[str]): The currency of the amounts (`USD`, `EUR`, a company's own currency), `None`
            without amounts.
        points (List[MetricPoint]): The points, in increasing x order.
        trend_pct (Optional[float]): The annual growth of the forecast trend, in percent, `None` without forecast.
        estimate (bool): Whether the points are estimates or annualized run-rates (a company indicator), drawn apart
            from the filed figures and never joined to them.
        dots (bool): Whether the points are drawn as dots, without a line between them (the estimates, the
            indicators stated at a date).
        gap (Optional[float]): The longest x distance joined by a line, in months: a longer gap (a missing year or
            quarter) breaks it, `None` to join every point.
    """

    key: str = Field(max_length=100, description="The value of the grouping enum the series stands for.")
    facet: Optional[str] = Field(
        default=None, max_length=100, description="The value of the facet grouping (the small chart of the series)."
    )
    metric: Optional[ChartMetric] = Field(default=None, description="The y metric of the series, when several.")
    region: Optional[MarketRegion] = Field(default=None, description="The market region of a statistics series.")
    segment: Optional[MarketSegment] = Field(default=None, description="The market segment of a statistics series.")
    currency: Optional[str] = Field(default=None, pattern=r"^[A-Z]{3}$", description="The currency of the amounts.")
    points: List[MetricPoint] = Field(default_factory=list, description="The points, in increasing x order.")
    trend_pct: Optional[float] = Field(default=None, description="The annual growth of the forecast trend, in percent.")
    estimate: bool = Field(default=False, description="Whether the points are estimates or run-rates.")
    dots: bool = Field(default=False, description="Whether the points are drawn as dots, without a line.")
    gap: Optional[float] = Field(default=None, gt=0, description="The longest x distance joined by a line, in months.")
