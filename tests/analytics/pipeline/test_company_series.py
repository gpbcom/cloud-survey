from __future__ import annotations

from datetime import date
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

from analytics.pipeline.companies.company_links import CompanyLinks
from analytics.pipeline.companies.company_series import CompanySeries
from analytics.pipeline.trend_loader import TrendLoader
from analytics.series.chart_presets import ChartPresets
from analytics.series.time_axis import TimeAxis
from models.cloud.enums import CloudProvider
from models.companies.enums import CompanyIndicator, FinancialGranularity, IndicatorUnit
from models.companies.values.indicator_value import IndicatorValue
from models.history.catalog.company import Company
from models.history.chronology import Chronology
from models.storage.pages.item_query import ItemQuery
from models.trends.chart_axes import ChartAxes
from models.trends.enums import ChartMetric, ChartNote, ChartPreset, ChartScope, MetricUnit, SeriesGrouping
from models.trends.metric_series import MetricSeries

YEAR = FinancialGranularity.YEAR


def point(
    company: str,
    year: int,
    value: float,
    currency: str = "USD",
    usd: Optional[float] = None,
    inputs: str = "edgar:us-gaap:NetIncomeLoss",
    indicator: CompanyIndicator = CompanyIndicator.NET_INCOME,
) -> IndicatorValue:
    return IndicatorValue(
        company=company,
        indicator=indicator,
        period_end=date(year, 12, 31),
        granularity=YEAR,
        value=value,
        unit=IndicatorUnit.CURRENCY,
        currency=currency,
        value_usd=usd if usd is not None else value,
        inputs=inputs,
    )


def links() -> CompanyLinks:
    companies = [
        Company(key="amazon", label="Amazon", color="#ff9900", provider=CloudProvider.AWS),
        Company(key="ibm", label="IBM", color="#1f70c1", provider=CloudProvider.IBM),
        Company(key="sap", label="SAP", color="#0faaff"),
    ]
    return CompanyLinks(Chronology(as_of="2026", companies=companies))


def storage(points: List[IndicatorValue]) -> MagicMock:
    fake = MagicMock()
    fake.indicators.list = AsyncMock(return_value=points)
    return fake


def axes(series_by: SeriesGrouping = SeriesGrouping.COMPANY, in_usd: bool = False) -> ChartAxes:
    base = ChartPresets().axes(ChartPreset.COMPANY_FINANCIALS)
    return base.model_copy(update={"companies": ("ibm", "sap"), "series_by": series_by, "in_usd": in_usd})


async def read(points: List[IndicatorValue], chart: ChartAxes) -> List[MetricSeries]:
    return await CompanySeries().series(storage(points), ChartMetric.COMPANY_NET_INCOME, chart, links())


class TestCompanyLinks:
    def test_a_provider_is_drawn_under_its_parent_company(self) -> None:
        linked = links()
        per_provider = [MetricSeries(key=CloudProvider.AWS.value), MetricSeries(key=CloudProvider.SCALEWAY.value)]

        regrouped = linked.regroup(per_provider, ["amazon", "ibm"])

        assert linked.company_of(CloudProvider.AWS.value) == "amazon"
        assert linked.providers_of("ibm") == [CloudProvider.IBM.value]
        assert linked.providers_of("sap") == []
        assert [one.key for one in regrouped] == ["amazon"], "a provider without a drawn parent is left out"

    def test_the_companies_of_a_chart(self) -> None:
        linked = links()
        per_company = axes()

        assert linked.companies(per_company) == ["ibm", "sap"]
        assert linked.companies(per_company.model_copy(update={"companies": ()})) == list(
            CompanyLinks.DEFAULT_COMPANIES
        )
        assert linked.companies(per_company.model_copy(update={"series_by": SeriesGrouping.PROVIDER})) == [
            "amazon",
            "ibm",
        ]


class TestCompanySeries:
    async def test_a_line_per_company_and_currency_never_bridging_a_missing_year(self) -> None:
        points = [point("ibm", 2018, 8.7e9), point("ibm", 2019, 9.4e9), point("ibm", 2021, 5.7e9)]
        points += [point("sap", 1998, 1.0e9, "DEM", 0.6e9), point("sap", 2002, 0.5e9, "EUR", 0.47e9)]

        series = await read(points, axes())

        identities = sorted((one.key, one.currency) for one in series)
        assert identities == [("ibm", "USD"), ("sap", "DEM"), ("sap", "EUR")]
        ibm = next(one for one in series if one.key == "ibm")
        assert ibm.gap == CompanySeries.GAPS[YEAR]
        gaps = [later.x - earlier.x for earlier, later in zip(ibm.points, ibm.points[1:], strict=False)]
        assert max(gaps) > ibm.gap > min(gaps), "2019 to 2021 is broken, 2018 to 2019 joined"
        assert ibm.points[0].x == TimeAxis().ordinal(date(2018, 12, 31)), "at the last day of the fiscal period"

    async def test_estimates_are_drawn_apart_as_dots(self) -> None:
        points = [point("ibm", 2018, 8.7e9), point("ibm", 2019, 9.0e9, inputs="revenue [reported:estimate]")]

        series = await read(points, axes())
        estimates = [one for one in series if one.estimate]

        assert len(series) == 2
        assert [len(one.points) for one in estimates] == [1]
        assert estimates[0].dots
        assert not next(one for one in series if not one.estimate).dots

    async def test_the_us_dollar_switch_draws_the_converted_amounts(self) -> None:
        points = [point("sap", 2002, 0.5e9, "EUR", 0.47e9), point("sap", 2003, 1.0e9, "EUR", 1.13e9)]

        (series,) = await read(points, axes(in_usd=True))

        assert [one.y for one in series.points] == [0.47e9, 1.13e9]
        assert series.currency == "USD"

    async def test_a_chart_per_provider_draws_the_parent_company(self) -> None:
        fake = storage([point("amazon", 2024, 59.2e9)])
        per_provider = axes(series_by=SeriesGrouping.PROVIDER)

        series = await CompanySeries().series(fake, ChartMetric.COMPANY_NET_INCOME, per_provider, links())

        assert [one.key for one in series] == [CloudProvider.AWS.value]
        assert fake.indicators.list.await_args.args[0] == ["amazon", "ibm"]
        assert fake.indicators.list.await_args.args[2] == [YEAR, FinancialGranularity.INSTANT]

    async def test_the_indicators_stated_at_a_date_are_dots(self) -> None:
        headcount = IndicatorValue(
            company="ibm",
            indicator=CompanyIndicator.EMPLOYEES,
            period_end=date(2024, 12, 31),
            granularity=FinancialGranularity.INSTANT,
            value=270_000,
            unit=IndicatorUnit.COUNT,
            inputs="reported:annual-report",
        )

        (series,) = await CompanySeries().series(storage([headcount]), ChartMetric.COMPANY_EMPLOYEES, axes(), links())

        assert series.dots
        assert series.currency is None


class TestCompanyMetricsInTheLoader:
    async def test_a_company_chart_loads_without_the_item_datasets(self) -> None:
        points = [point("ibm", 2018, 8.7e9), point("ibm", 2019, 9.0e9, inputs="x [reported:run-rate]")]
        loader = TrendLoader("synergy", links=links())

        result = await loader.load(storage(points), axes(), ItemQuery())

        assert {one.key for one in result.series} == {"ibm"}
        assert result.notes == [ChartNote.COMPANY_PERIODS, ChartNote.COMPANY_ESTIMATES]

    async def test_two_company_metrics_are_paired_in_the_quarter_closing_their_period(self) -> None:
        points = [point("ibm", 2018, 8.7e9), point("ibm", 2019, 9.0e9)]
        chart = axes().model_copy(update={"x": ChartMetric.COMPANY_REVENUE})
        loader = TrendLoader("synergy", links=links())

        result = await loader.load(storage(points), chart, ItemQuery())

        assert [(one.key, len(one.points)) for one in result.series] == [("ibm", 2)]
        assert result.notes == [ChartNote.COMPANY_PAIRED]
        assert all(point.label for one in result.series for point in one.points)

    def test_the_company_metrics(self) -> None:
        assert ChartMetric.COMPANY_NET_INCOME.indicator is CompanyIndicator.NET_INCOME
        assert ChartMetric.COMPANY_NET_INCOME.unit is MetricUnit.MONEY
        assert ChartMetric.COMPANY_NET_MARGIN.unit is MetricUnit.PERCENT
        assert ChartMetric.COMPANY_ALTMAN_Z.unit is MetricUnit.SCORE
        assert ChartMetric.COMPANY_DEBT_TO_EQUITY.unit is MetricUnit.RATIO
        assert ChartMetric.COMPANY_PATENT_FILINGS.unit is MetricUnit.COUNT
        assert ChartMetric.COMPANY_NET_INCOME.bounds == (None, None), "a loss is negative"
        assert ChartMetric.COMPANY_REVENUE.bounds == (0.0, None)
        assert ChartMetric.CATALOGUE_SIZE.indicator is None
        assert {metric.indicator for metric in ChartMetric if metric.indicator} == set(CompanyIndicator)
        assert ChartScope.ANALYSIS.dataset is None
