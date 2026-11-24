from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique
from typing import Dict, Final, FrozenSet, Optional, Tuple

# First Party Imports.
from models.companies.enums import CompanyIndicator
from models.storage.enums import DatasetKind


@unique
class MetricKind(StrEnum):
    """Enums representing what the values of a chart metric are.

    Attributes:
        TIME (str): Moments in time: periods, buckets or dates, as month ordinals.
        NUMERIC (str): Measured quantities.
    """

    TIME = "time"
    NUMERIC = "numeric"


@unique
class MetricUnit(StrEnum):
    """Enums representing the unit of the values of a chart axis.

    Attributes:
        DATE (str): Moments in time.
        COUNT (str): Numbers of products, software or publishers.
        PERCENT (str): Percentages.
        BILLIONS (str): Amounts, in billions of the report currency.
        INDEX (str): Values indexed to 100 at the first point.
        RANK (str): Ranks, 1 being the highest value.
        MONEY (str): Amounts of a company, in its currency (or in US dollars).
        RATIO (str): Ratios without unit (debt to equity, current ratio).
        SCORE (str): Composite scores (Altman Z, Piotroski F), read against their own thresholds.
    """

    DATE = "date"
    COUNT = "count"
    PERCENT = "percent"
    BILLIONS = "billions"
    INDEX = "index"
    RANK = "rank"
    MONEY = "money"
    RATIO = "ratio"
    SCORE = "score"


@unique
class ForecastMethod(StrEnum):
    """Enums representing how the trend of a series is extrapolated.

    Attributes:
        LINEAR (str): Least-squares straight line.
        LOG_LINEAR (str): Least-squares straight line on the logarithm of the values: a constant growth rate.
    """

    LINEAR = "linear"
    LOG_LINEAR = "log-linear"


@unique
class ChartMetric(StrEnum):
    """Enums representing the metrics a chart axis can show.

    Attributes:
        PERIOD (str): The period of a market report (quarter, half-year or year).
        PUBLISHED (str): When a market report was published.
        YEAR (str): The year bucket of the history dates.
        QUARTER (str): The quarter bucket of the history dates.
        MONTH (str): The month bucket of the history dates.
        CRAWL_DATE (str): When a crawl started.
        SHARE (str): The market share of a player, in percent.
        REVENUE (str): The revenue of a player: its share of the market size, in billions.
        MARKET_SIZE (str): The market size over a period, in billions.
        TWELVE_MONTH (str): The market size over the twelve months ending with a period, in billions.
        GROWTH (str): The year-on-year growth of the market, in percent.
        ADDED (str): The number of items added in a bucket (or by a crawl).
        DELETED (str): The number of items deleted in a bucket (or by a crawl).
        UPDATED (str): The number of items updated by the crawls of a bucket (or by a crawl).
        LISTED (str): The number of items listed at the end of a bucket (or after a crawl).
        CATALOGUE_SIZE (str): The number of catalogue products listed at the end of a bucket.
        MARKETPLACE_SIZE (str): The number of marketplace software listed at the end of a bucket.
        PUBLISHERS (str): The number of distinct marketplace publishers ever listed at the end of a bucket.
        PRODUCTS_ADDED (str): The number of catalogue products added in a bucket (or by a crawl).
        PRODUCTS_DELETED (str): The number of catalogue products deleted in a bucket (or by a crawl).
        PRODUCTS_UPDATED (str): The number of catalogue products updated by the crawls of a bucket (or by a crawl).
        SOFTWARE_ADDED (str): The number of marketplace software added in a bucket (or by a crawl).
        SOFTWARE_DELETED (str): The number of marketplace software deleted in a bucket (or by a crawl).
        SOFTWARE_UPDATED (str): The number of marketplace software updated by the crawls of a bucket (or by a crawl).
        COMPANY_REVENUE (str): The company indicator `revenue`, per company.
        COMPANY_NET_INCOME (str): The company indicator `net-income`, per company.
        COMPANY_OPERATING_INCOME (str): The company indicator `operating-income`, per company.
        COMPANY_EBITDA (str): The company indicator `ebitda`, per company.
        COMPANY_TOTAL_ASSETS (str): The company indicator `total-assets`, per company.
        COMPANY_TOTAL_EQUITY (str): The company indicator `total-equity`, per company.
        COMPANY_MARKET_CAP (str): The company indicator `market-cap`, per company.
        COMPANY_ENTERPRISE_VALUE (str): The company indicator `enterprise-value`, per company.
        COMPANY_GROSS_MARGIN (str): The company indicator `gross-margin`, per company.
        COMPANY_OPERATING_MARGIN (str): The company indicator `operating-margin`, per company.
        COMPANY_NET_MARGIN (str): The company indicator `net-margin`, per company.
        COMPANY_ROE (str): The company indicator `roe`, per company.
        COMPANY_ROA (str): The company indicator `roa`, per company.
        COMPANY_ROIC (str): The company indicator `roic`, per company.
        COMPANY_FREE_CASH_FLOW (str): The company indicator `free-cash-flow`, per company.
        COMPANY_CASH (str): The company indicator `cash`, per company.
        COMPANY_TOTAL_DEBT (str): The company indicator `total-debt`, per company.
        COMPANY_NET_DEBT (str): The company indicator `net-debt`, per company.
        COMPANY_DEBT_TO_EQUITY (str): The company indicator `debt-to-equity`, per company.
        COMPANY_NET_DEBT_TO_EBITDA (str): The company indicator `net-debt-to-ebitda`, per company.
        COMPANY_CURRENT_RATIO (str): The company indicator `current-ratio`, per company.
        COMPANY_QUICK_RATIO (str): The company indicator `quick-ratio`, per company.
        COMPANY_RD_EXPENSE (str): The company indicator `rd-expense`, per company.
        COMPANY_RD_INTENSITY (str): The company indicator `rd-intensity`, per company.
        COMPANY_CAPITALISED_DEVELOPMENT (str): The company indicator `capitalised-development`, per company.
        COMPANY_RD_RETURN (str): The company indicator `rd-return`, per company.
        COMPANY_PATENT_FILINGS (str): The company indicator `patent-filings`, per company.
        COMPANY_PATENT_FAMILIES (str): The company indicator `patent-families`, per company.
        COMPANY_PATENT_GRANTS (str): The company indicator `patent-grants`, per company.
        COMPANY_PATENT_CITATIONS (str): The company indicator `patent-citations`, per company.
        COMPANY_CITATIONS_PER_PATENT (str): The company indicator `citations-per-patent`, per company.
        COMPANY_PAPERS (str): The company indicator `papers`, per company.
        COMPANY_PAPER_CITATIONS (str): The company indicator `paper-citations`, per company.
        COMPANY_PAPER_FWCI (str): The company indicator `paper-fwci`, per company.
        COMPANY_REVENUE_GROWTH (str): The company indicator `revenue-growth`, per company.
        COMPANY_NET_INCOME_GROWTH (str): The company indicator `net-income-growth`, per company.
        COMPANY_RD_GROWTH (str): The company indicator `rd-growth`, per company.
        COMPANY_INTEREST_COVERAGE (str): The company indicator `interest-coverage`, per company.
        COMPANY_CASH_CONVERSION (str): The company indicator `cash-conversion`, per company.
        COMPANY_WORKING_CAPITAL (str): The company indicator `working-capital`, per company.
        COMPANY_PAYOUT_RATIO (str): The company indicator `payout-ratio`, per company.
        COMPANY_ALTMAN_Z (str): The company indicator `altman-z`, per company.
        COMPANY_ALTMAN_Z_DOUBLE_PRIME (str): The company indicator `altman-z-double-prime`, per company.
        COMPANY_PIOTROSKI_F (str): The company indicator `piotroski-f`, per company.
        COMPANY_EMPLOYEES (str): The company indicator `employees`, per company.
        COMPANY_FUNDING_RAISED (str): The company indicator `funding-raised`, per company.
        COMPANY_FUNDING_TOTAL (str): The company indicator `funding-total`, per company.
        COMPANY_VALUATION (str): The company indicator `valuation`, per company.
        COMPANY_REVENUE_RUN_RATE (str): The company indicator `revenue-run-rate`, per company.

    Notes:
        - The products and software metrics are the item metrics of one dataset, so that a chart comparing the
          datasets (the analysis scope) can show the items of both: they are counted like their item metric
          (`counted`).
        - The company metrics are the indicators of the company financials (`indicator`), drawn per company or per
          provider (its parent company), from the stored company indicators.
    """

    PERIOD = "period"
    PUBLISHED = "published"
    YEAR = "year"
    QUARTER = "quarter"
    MONTH = "month"
    CRAWL_DATE = "crawl-date"
    SHARE = "share"
    REVENUE = "revenue"
    MARKET_SIZE = "market-size"
    TWELVE_MONTH = "twelve-month"
    GROWTH = "growth"
    ADDED = "added"
    DELETED = "deleted"
    UPDATED = "updated"
    LISTED = "listed"
    CATALOGUE_SIZE = "catalogue-size"
    MARKETPLACE_SIZE = "marketplace-size"
    PUBLISHERS = "publishers"
    PRODUCTS_ADDED = "products-added"
    PRODUCTS_DELETED = "products-deleted"
    PRODUCTS_UPDATED = "products-updated"
    SOFTWARE_ADDED = "software-added"
    SOFTWARE_DELETED = "software-deleted"
    SOFTWARE_UPDATED = "software-updated"
    COMPANY_REVENUE = "company-revenue"
    COMPANY_NET_INCOME = "company-net-income"
    COMPANY_OPERATING_INCOME = "company-operating-income"
    COMPANY_EBITDA = "company-ebitda"
    COMPANY_TOTAL_ASSETS = "company-total-assets"
    COMPANY_TOTAL_EQUITY = "company-total-equity"
    COMPANY_MARKET_CAP = "company-market-cap"
    COMPANY_ENTERPRISE_VALUE = "company-enterprise-value"
    COMPANY_GROSS_MARGIN = "company-gross-margin"
    COMPANY_OPERATING_MARGIN = "company-operating-margin"
    COMPANY_NET_MARGIN = "company-net-margin"
    COMPANY_ROE = "company-roe"
    COMPANY_ROA = "company-roa"
    COMPANY_ROIC = "company-roic"
    COMPANY_FREE_CASH_FLOW = "company-free-cash-flow"
    COMPANY_CASH = "company-cash"
    COMPANY_TOTAL_DEBT = "company-total-debt"
    COMPANY_NET_DEBT = "company-net-debt"
    COMPANY_DEBT_TO_EQUITY = "company-debt-to-equity"
    COMPANY_NET_DEBT_TO_EBITDA = "company-net-debt-to-ebitda"
    COMPANY_CURRENT_RATIO = "company-current-ratio"
    COMPANY_QUICK_RATIO = "company-quick-ratio"
    COMPANY_RD_EXPENSE = "company-rd-expense"
    COMPANY_RD_INTENSITY = "company-rd-intensity"
    COMPANY_CAPITALISED_DEVELOPMENT = "company-capitalised-development"
    COMPANY_RD_RETURN = "company-rd-return"
    COMPANY_PATENT_FILINGS = "company-patent-filings"
    COMPANY_PATENT_FAMILIES = "company-patent-families"
    COMPANY_PATENT_GRANTS = "company-patent-grants"
    COMPANY_PATENT_CITATIONS = "company-patent-citations"
    COMPANY_CITATIONS_PER_PATENT = "company-citations-per-patent"
    COMPANY_PAPERS = "company-papers"
    COMPANY_PAPER_CITATIONS = "company-paper-citations"
    COMPANY_PAPER_FWCI = "company-paper-fwci"
    COMPANY_REVENUE_GROWTH = "company-revenue-growth"
    COMPANY_NET_INCOME_GROWTH = "company-net-income-growth"
    COMPANY_RD_GROWTH = "company-rd-growth"
    COMPANY_INTEREST_COVERAGE = "company-interest-coverage"
    COMPANY_CASH_CONVERSION = "company-cash-conversion"
    COMPANY_WORKING_CAPITAL = "company-working-capital"
    COMPANY_PAYOUT_RATIO = "company-payout-ratio"
    COMPANY_ALTMAN_Z = "company-altman-z"
    COMPANY_ALTMAN_Z_DOUBLE_PRIME = "company-altman-z-double-prime"
    COMPANY_PIOTROSKI_F = "company-piotroski-f"
    COMPANY_EMPLOYEES = "company-employees"
    COMPANY_FUNDING_RAISED = "company-funding-raised"
    COMPANY_FUNDING_TOTAL = "company-funding-total"
    COMPANY_VALUATION = "company-valuation"
    COMPANY_REVENUE_RUN_RATE = "company-revenue-run-rate"

    @property
    def kind(self) -> MetricKind:
        """Get what the values of the metric are.

        Returns:
            MetricKind: `TIME` for the periods, buckets and dates, `NUMERIC` otherwise.
        """
        return MetricKind.TIME if self in TIME_METRICS else MetricKind.NUMERIC

    @property
    def unit(self) -> MetricUnit:
        """Get the unit of the metric values.

        Returns:
            MetricUnit: The unit.
        """
        return METRIC_UNITS.get(self, MetricUnit.COUNT)

    @property
    def bounds(self) -> Tuple[Optional[float], Optional[float]]:
        """Get the range the values of the metric (and their forecast) stay in.

        Returns:
            Tuple[Optional[float], Optional[float]]: The lowest and highest values, `None` when unbounded.
        """
        return METRIC_BOUNDS.get(self, (0.0, None))

    @property
    def forecast_method(self) -> ForecastMethod:
        """Get how the trend of the metric is extrapolated: growth rates compound for the sizes.

        Returns:
            ForecastMethod: The forecast method.
        """
        return ForecastMethod.LOG_LINEAR if self in COMPOUNDING_METRICS else ForecastMethod.LINEAR

    @property
    def stock(self) -> bool:
        """Tell whether the metric is a level (carried forward when a point is missing) rather than a flow.

        Returns:
            bool: `False` for the additions, deletions and updates (a missing point is none of them).
        """
        return self not in FLOW_METRICS

    @property
    def additive(self) -> bool:
        """Tell whether the values of several series can be summed (stacked, or as shares of their total).

        Returns:
            bool: Whether the metric is additive.
        """
        return self in ADDITIVE_METRICS

    @property
    def from_crawls(self) -> bool:
        """Tell whether the metric is recorded by each crawl, so that it can be shown per crawl date.

        Returns:
            bool: Whether the metric is recorded by the crawls.
        """
        return self in CRAWL_METRICS

    @property
    def player_scoped(self) -> bool:
        """Tell whether the metric is given per market player (rather than per market report).

        Returns:
            bool: Whether the metric is given per player.
        """
        return self in PLAYER_METRICS

    @property
    def source(self) -> Optional[DatasetKind]:
        """Get the dataset the metric is always read from.

        Returns:
            Optional[DatasetKind]: The dataset, `None` when the metric is read from the dataset of the chart.
        """
        return METRIC_SOURCES.get(self)

    @property
    def counted(self) -> ChartMetric:
        """Get the item metric the storage counts for the metric.

        Returns:
            ChartMetric: `LISTED` for the catalogue and marketplace sizes, the item metric of a products or software
                metric (e.g. `ADDED` for `SOFTWARE_ADDED`), the metric itself otherwise.
        """
        return COUNTED_METRICS.get(self, self)

    @property
    def indicator(self) -> Optional[CompanyIndicator]:
        """Get the company indicator the metric draws.

        Returns:
            Optional[CompanyIndicator]: The indicator of a company metric, `None` for the other metrics.
        """
        return COMPANY_METRICS.get(self)


@unique
class SeriesGrouping(StrEnum):
    """Enums representing what each series (or each matrix row or column) of a chart stands for.

    Attributes:
        PLAYER (str): A market player.
        PROVIDER (str): A cloud provider.
        BLOC (str): A geopolitical bloc.
        DELIVERY (str): A software delivery method.
        AUDIENCE (str): Who the software is meant for: developers only, business users only, or both.
        CATEGORY (str): A category of the unified taxonomy (an item in several categories counts in each).
        COMPANY (str): A company of the company financials (a provider's metrics drawn under its parent company).
        DOMAIN (str): A domain of the unified taxonomy (an item in several domains counts in each).
    """

    PLAYER = "player"
    PROVIDER = "provider"
    BLOC = "bloc"
    DELIVERY = "delivery"
    AUDIENCE = "audience"
    CATEGORY = "category"
    COMPANY = "company"
    DOMAIN = "domain"


@unique
class ValueTransform(StrEnum):
    """Enums representing how the values of the series are transformed before they are shown.

    Attributes:
        RAW (str): The values as they are.
        SHARE_OF_TOTAL (str): The share of each series in the total of every series at the same point, in percent.
        INDEXED (str): The values indexed to 100 at the first point of each series.
        YOY (str): The change from the value twelve months before, in percent.
        RANK (str): The rank of each series among every series at the same point, 1 being the highest.
    """

    RAW = "raw"
    SHARE_OF_TOTAL = "share-of-total"
    INDEXED = "indexed"
    YOY = "yoy"
    RANK = "rank"

    @property
    def unit(self) -> Optional[MetricUnit]:
        """Get the unit of the transformed values.

        Returns:
            Optional[MetricUnit]: The unit, `None` when the values keep the unit of their metric.
        """
        return TRANSFORM_UNITS.get(self)


@unique
class ChartKind(StrEnum):
    """Enums representing the kinds of charts.

    Attributes:
        LINE (str): Lines over a time or numeric x axis.
        AREA (str): Stacked areas over time.
        BUBBLE (str): One bubble per series, positioned by two metrics and sized by a third.
        HEATMAP (str): A matrix of coloured cells, rows by columns.
        MIX (str): One 100% stacked bar per row, a segment per column.
    """

    LINE = "line"
    AREA = "area"
    BUBBLE = "bubble"
    HEATMAP = "heatmap"
    MIX = "mix"

    @property
    def is_matrix(self) -> bool:
        """Tell whether the chart shows a matrix (rows by columns) rather than series.

        Returns:
            bool: Whether the chart is a heatmap or a mix of bars.
        """
        return self in MATRIX_KINDS


@unique
class MatrixCell(StrEnum):
    """Enums representing what the cells of a matrix chart count.

    Attributes:
        LISTED (str): The number of listed items of the row and the column.
        ROW_SHARE (str): The share of the row items in the column, in percent.
        PUBLISHERS (str): The number of distinct publishers of the row and the column.
        SHARED_PUBLISHERS (str): The number of publishers listed by both marketplaces.
        OVERLAP (str): The Jaccard overlap of the publishers of both marketplaces, in percent.
    """

    LISTED = "listed"
    ROW_SHARE = "row-share"
    PUBLISHERS = "publishers"
    SHARED_PUBLISHERS = "shared-publishers"
    OVERLAP = "overlap"

    @property
    def unit(self) -> MetricUnit:
        """Get the unit of the cell values.

        Returns:
            MetricUnit: `PERCENT` for the shares and the overlap, `COUNT` otherwise.
        """
        return MetricUnit.PERCENT if self in (MatrixCell.ROW_SHARE, MatrixCell.OVERLAP) else MetricUnit.COUNT

    @property
    def publisher_pairs(self) -> bool:
        """Tell whether the cell compares the publishers of two marketplaces (provider rows and columns).

        Returns:
            bool: Whether the cell compares two marketplaces.
        """
        return self in (MatrixCell.SHARED_PUBLISHERS, MatrixCell.OVERLAP)


@unique
class ChartScope(StrEnum):
    """Enums representing where a chart is shown, which sets the data it reads.

    Attributes:
        STATISTICS (str): The market statistics tab.
        CATALOGUE (str): The product catalogues tab.
        MARKETPLACE (str): The marketplaces tab.
        ANALYSIS (str): The cross-dataset analysis tab.
    """

    STATISTICS = "statistics"
    CATALOGUE = "catalogue"
    MARKETPLACE = "marketplace"
    ANALYSIS = "analysis"

    @property
    def dataset(self) -> Optional[DatasetKind]:
        """Get the dataset the metrics of the scope are read from, unless they name their own.

        Returns:
            Optional[DatasetKind]: The dataset, `None` for the analysis (every metric names its dataset).
        """
        return SCOPE_DATASETS.get(self)


@unique
class PresetFamily(StrEnum):
    """Enums representing the questions the ready-made charts answer.

    Attributes:
        COMPETITIVE (str): How the providers compare.
        FORECAST (str): Where the trends lead.
        GEOPOLITICS (str): How the United States, the European Union and China compare.
    """

    COMPETITIVE = "competitive"
    FORECAST = "forecast"
    GEOPOLITICS = "geopolitics"


@unique
class ChartPreset(StrEnum):
    """Enums representing the ready-made charts.

    Attributes:
        SHARE_RACE (str): The market shares of the players over the periods.
        MARKET_SIZE_OUTLOOK (str): The market size over the periods, with its forecast.
        REVENUE_OUTLOOK (str): The revenue of the players over the periods, with its forecast.
        BLOC_MARKET_SHARE (str): The market share of each bloc over the periods.
        CATALOGUE_GROWTH (str): The listed products per provider over time, with their forecast.
        CATALOGUE_BLOCS (str): The share of each bloc in the listed products over time, with its forecast.
        CATALOGUE_LAUNCHES (str): The products added each year, per bloc.
        NEW_LISTINGS_BY_BLOC (str): The software added each quarter, per bloc.
        LISTINGS_MOMENTUM (str): The listed software per provider over time, indexed to 100.
        DELIVERY_TRENDS (str): The software added each quarter, per delivery method.
        PUBLISHER_OVERLAP (str): The publishers shared by each pair of marketplaces.
        DELIVERY_MIX (str): The delivery methods of the listed software of each bloc.
        SHARE_VS_LISTINGS (str): The market share against the marketplace size, sized by the catalogue.
        CATALOGUE_VS_PUBLISHERS (str): The catalogue size against the publishers, sized by the marketplace.
        RANK_RACE (str): The rank of the providers by marketplace size over time.
        BLOC_CATALOGUE (str): The share of each bloc in the listed products over time, with its forecast.
        DOMAIN_TRENDS_BY_PROVIDER (str): The share of each taxonomy domain in the listed software over time, one chart
            per provider.
        AUDIENCE_TRENDS (str): The share of the developer tools, the end-user software and the software meant for both
            in the listed software over time.
        AUDIENCE_MIX_BY_PROVIDER (str): The developer tools, end-user software and software for both of each provider.
        AUDIENCE_BY_PROVIDER (str): The audience shares of the listed software over time, one chart per provider.
        CATEGORY_MIX_BY_PROVIDER (str): The share of each category in the listed software of each provider.
        CATALOGUE_DOMAINS_BY_PROVIDER (str): The share of each domain in the listed products of each provider.
        DOMAIN_MIX_BY_BLOC (str): The share of each domain in the listed software of each bloc.
        PROVIDER_GROWTH (str): The listed products, the listed software and the publishers of each provider over
            time, on one chart.
        COMPANY_FINANCIALS (str): The net income of the leading companies over their fiscal years.
    """

    SHARE_RACE = "share-race"
    MARKET_SIZE_OUTLOOK = "market-size-outlook"
    REVENUE_OUTLOOK = "revenue-outlook"
    BLOC_MARKET_SHARE = "bloc-market-share"
    CATALOGUE_GROWTH = "catalogue-growth"
    CATALOGUE_BLOCS = "catalogue-blocs"
    CATALOGUE_LAUNCHES = "catalogue-launches"
    NEW_LISTINGS_BY_BLOC = "new-listings-by-bloc"
    LISTINGS_MOMENTUM = "listings-momentum"
    DELIVERY_TRENDS = "delivery-trends"
    PUBLISHER_OVERLAP = "publisher-overlap"
    DELIVERY_MIX = "delivery-mix"
    SHARE_VS_LISTINGS = "share-vs-listings"
    CATALOGUE_VS_PUBLISHERS = "catalogue-vs-publishers"
    RANK_RACE = "rank-race"
    BLOC_CATALOGUE = "bloc-catalogue"
    DOMAIN_TRENDS_BY_PROVIDER = "domain-trends-by-provider"
    AUDIENCE_TRENDS = "audience-trends"
    AUDIENCE_MIX_BY_PROVIDER = "audience-mix-by-provider"
    AUDIENCE_BY_PROVIDER = "audience-by-provider"
    CATEGORY_MIX_BY_PROVIDER = "category-mix-by-provider"
    CATALOGUE_DOMAINS_BY_PROVIDER = "catalogue-domains-by-provider"
    DOMAIN_MIX_BY_BLOC = "domain-mix-by-bloc"
    PROVIDER_GROWTH = "provider-growth"
    COMPANY_FINANCIALS = "company-financials"


@unique
class OptionBlock(StrEnum):
    """Enums representing why a chart option cannot be chosen with the other options.

    Attributes:
        SAME_AS_X (str): The metric is already on another axis.
        NEEDS_TIME_AXIS (str): The option needs a time x axis.
        NEEDS_NUMERIC_AXIS (str): The option needs a numeric x axis.
        NEEDS_CALENDAR_AXIS (str): The option needs an x axis of calendar buckets or periods.
        NOT_ADDITIVE (str): The values of several series cannot be summed.
        NOT_PER_GROUPING (str): The metric is not known per value of the chosen grouping.
        NOT_FROM_CRAWLS (str): The metric is not recorded by the crawls.
        SAME_AS_ROWS (str): The grouping is already the grouping of the rows.
        NEEDS_PROVIDERS (str): The cell compares marketplaces: the rows and columns must be providers.
        NO_CATALOGUES (str): No catalogue is stored yet.
        NO_MARKETPLACES (str): No marketplace is stored yet.
        NO_STATISTICS (str): No market statistics are stored yet.
        SAME_AS_SERIES (str): The grouping is already the grouping of the series.
        NEEDS_LINE_CHART (str): The option needs a line chart.
        TOO_MANY_UNITS (str): The metric has a fifth unit: a chart has four value axes only.
    """

    SAME_AS_X = "same-as-x"
    NEEDS_TIME_AXIS = "needs-time-axis"
    NEEDS_NUMERIC_AXIS = "needs-numeric-axis"
    NEEDS_CALENDAR_AXIS = "needs-calendar-axis"
    NOT_ADDITIVE = "not-additive"
    NOT_PER_GROUPING = "not-per-grouping"
    NOT_FROM_CRAWLS = "not-from-crawls"
    SAME_AS_ROWS = "same-as-rows"
    NEEDS_PROVIDERS = "needs-providers"
    NO_CATALOGUES = "no-catalogues"
    NO_MARKETPLACES = "no-marketplaces"
    NO_STATISTICS = "no-statistics"
    SAME_AS_SERIES = "same-as-series"
    NEEDS_LINE_CHART = "needs-line-chart"
    TOO_MANY_UNITS = "too-many-units"


@unique
class ChartNote(StrEnum):
    """Enums representing the caveats a chart footnote warns about.

    Attributes:
        FIRST_CRAWL_DATES (str): Items without a published date are dated by the crawl which first found them.
        PLAYER_PROVIDERS (str): The market statistics quantify a few crawled providers only.
        MIXED_CURRENCIES (str): The amounts are in several currencies.
        METHODOLOGY_BREAK (str): Some periods are not comparable with the previous ones.
        PUBLISHERS_FIRST_SEEN (str): The publishers are counted from their first listing, never removed.
        FORECAST_METHOD (str): How the forecast is computed.
        CRAWL_HISTORY (str): The updates are only known since the first crawl stored in the database.
        DERIVATIVE (str): The lines show the rate of change of the values, not the values.
        COMPANY_PERIODS (str): The company indicators sit at the last day of their fiscal period.
        COMPANY_ESTIMATES (str): Some company points are estimates or run-rates, drawn apart from the filed figures.
        COMPANY_PAIRED (str): The company figures are compared over a measured x axis, their amounts in US dollars.
    """

    FIRST_CRAWL_DATES = "first-crawl-dates"
    PLAYER_PROVIDERS = "player-providers"
    MIXED_CURRENCIES = "mixed-currencies"
    METHODOLOGY_BREAK = "methodology-break"
    PUBLISHERS_FIRST_SEEN = "publishers-first-seen"
    FORECAST_METHOD = "forecast-method"
    CRAWL_HISTORY = "crawl-history"
    DERIVATIVE = "derivative"
    COMPANY_PERIODS = "company-periods"
    COMPANY_ESTIMATES = "company-estimates"
    COMPANY_PAIRED = "company-paired"


TIME_METRICS: Final[FrozenSet[ChartMetric]] = frozenset(
    {
        ChartMetric.PERIOD,
        ChartMetric.PUBLISHED,
        ChartMetric.YEAR,
        ChartMetric.QUARTER,
        ChartMetric.MONTH,
        ChartMetric.CRAWL_DATE,
    }
)

METRIC_UNITS: Final[Dict[ChartMetric, MetricUnit]] = {
    **{metric: MetricUnit.DATE for metric in TIME_METRICS},
    ChartMetric.SHARE: MetricUnit.PERCENT,
    ChartMetric.GROWTH: MetricUnit.PERCENT,
    ChartMetric.REVENUE: MetricUnit.BILLIONS,
    ChartMetric.MARKET_SIZE: MetricUnit.BILLIONS,
    ChartMetric.TWELVE_MONTH: MetricUnit.BILLIONS,
    ChartMetric.COMPANY_REVENUE: MetricUnit.MONEY,
    ChartMetric.COMPANY_NET_INCOME: MetricUnit.MONEY,
    ChartMetric.COMPANY_OPERATING_INCOME: MetricUnit.MONEY,
    ChartMetric.COMPANY_EBITDA: MetricUnit.MONEY,
    ChartMetric.COMPANY_TOTAL_ASSETS: MetricUnit.MONEY,
    ChartMetric.COMPANY_TOTAL_EQUITY: MetricUnit.MONEY,
    ChartMetric.COMPANY_MARKET_CAP: MetricUnit.MONEY,
    ChartMetric.COMPANY_ENTERPRISE_VALUE: MetricUnit.MONEY,
    ChartMetric.COMPANY_GROSS_MARGIN: MetricUnit.PERCENT,
    ChartMetric.COMPANY_OPERATING_MARGIN: MetricUnit.PERCENT,
    ChartMetric.COMPANY_NET_MARGIN: MetricUnit.PERCENT,
    ChartMetric.COMPANY_ROE: MetricUnit.PERCENT,
    ChartMetric.COMPANY_ROA: MetricUnit.PERCENT,
    ChartMetric.COMPANY_ROIC: MetricUnit.PERCENT,
    ChartMetric.COMPANY_FREE_CASH_FLOW: MetricUnit.MONEY,
    ChartMetric.COMPANY_CASH: MetricUnit.MONEY,
    ChartMetric.COMPANY_TOTAL_DEBT: MetricUnit.MONEY,
    ChartMetric.COMPANY_NET_DEBT: MetricUnit.MONEY,
    ChartMetric.COMPANY_DEBT_TO_EQUITY: MetricUnit.RATIO,
    ChartMetric.COMPANY_NET_DEBT_TO_EBITDA: MetricUnit.RATIO,
    ChartMetric.COMPANY_CURRENT_RATIO: MetricUnit.RATIO,
    ChartMetric.COMPANY_QUICK_RATIO: MetricUnit.RATIO,
    ChartMetric.COMPANY_RD_EXPENSE: MetricUnit.MONEY,
    ChartMetric.COMPANY_RD_INTENSITY: MetricUnit.PERCENT,
    ChartMetric.COMPANY_CAPITALISED_DEVELOPMENT: MetricUnit.MONEY,
    ChartMetric.COMPANY_RD_RETURN: MetricUnit.RATIO,
    ChartMetric.COMPANY_PATENT_FILINGS: MetricUnit.COUNT,
    ChartMetric.COMPANY_PATENT_FAMILIES: MetricUnit.COUNT,
    ChartMetric.COMPANY_PATENT_GRANTS: MetricUnit.COUNT,
    ChartMetric.COMPANY_PATENT_CITATIONS: MetricUnit.COUNT,
    ChartMetric.COMPANY_CITATIONS_PER_PATENT: MetricUnit.RATIO,
    ChartMetric.COMPANY_PAPERS: MetricUnit.COUNT,
    ChartMetric.COMPANY_PAPER_CITATIONS: MetricUnit.COUNT,
    ChartMetric.COMPANY_PAPER_FWCI: MetricUnit.RATIO,
    ChartMetric.COMPANY_REVENUE_GROWTH: MetricUnit.PERCENT,
    ChartMetric.COMPANY_NET_INCOME_GROWTH: MetricUnit.PERCENT,
    ChartMetric.COMPANY_RD_GROWTH: MetricUnit.PERCENT,
    ChartMetric.COMPANY_INTEREST_COVERAGE: MetricUnit.RATIO,
    ChartMetric.COMPANY_CASH_CONVERSION: MetricUnit.PERCENT,
    ChartMetric.COMPANY_WORKING_CAPITAL: MetricUnit.MONEY,
    ChartMetric.COMPANY_PAYOUT_RATIO: MetricUnit.PERCENT,
    ChartMetric.COMPANY_ALTMAN_Z: MetricUnit.SCORE,
    ChartMetric.COMPANY_ALTMAN_Z_DOUBLE_PRIME: MetricUnit.SCORE,
    ChartMetric.COMPANY_PIOTROSKI_F: MetricUnit.SCORE,
    ChartMetric.COMPANY_EMPLOYEES: MetricUnit.COUNT,
    ChartMetric.COMPANY_FUNDING_RAISED: MetricUnit.MONEY,
    ChartMetric.COMPANY_FUNDING_TOTAL: MetricUnit.MONEY,
    ChartMetric.COMPANY_VALUATION: MetricUnit.MONEY,
    ChartMetric.COMPANY_REVENUE_RUN_RATE: MetricUnit.MONEY,
}

METRIC_BOUNDS: Final[Dict[ChartMetric, Tuple[Optional[float], Optional[float]]]] = {
    ChartMetric.SHARE: (0.0, 100.0),
    ChartMetric.GROWTH: (None, None),
    ChartMetric.COMPANY_NET_INCOME: (None, None),
    ChartMetric.COMPANY_OPERATING_INCOME: (None, None),
    ChartMetric.COMPANY_EBITDA: (None, None),
    ChartMetric.COMPANY_TOTAL_EQUITY: (None, None),
    ChartMetric.COMPANY_GROSS_MARGIN: (None, None),
    ChartMetric.COMPANY_OPERATING_MARGIN: (None, None),
    ChartMetric.COMPANY_NET_MARGIN: (None, None),
    ChartMetric.COMPANY_ROE: (None, None),
    ChartMetric.COMPANY_ROA: (None, None),
    ChartMetric.COMPANY_ROIC: (None, None),
    ChartMetric.COMPANY_FREE_CASH_FLOW: (None, None),
    ChartMetric.COMPANY_NET_DEBT: (None, None),
    ChartMetric.COMPANY_DEBT_TO_EQUITY: (None, None),
    ChartMetric.COMPANY_NET_DEBT_TO_EBITDA: (None, None),
    ChartMetric.COMPANY_CURRENT_RATIO: (None, None),
    ChartMetric.COMPANY_QUICK_RATIO: (None, None),
    ChartMetric.COMPANY_CAPITALISED_DEVELOPMENT: (None, None),
    ChartMetric.COMPANY_RD_RETURN: (None, None),
    ChartMetric.COMPANY_PATENT_FILINGS: (None, None),
    ChartMetric.COMPANY_PATENT_FAMILIES: (None, None),
    ChartMetric.COMPANY_PATENT_GRANTS: (None, None),
    ChartMetric.COMPANY_PATENT_CITATIONS: (None, None),
    ChartMetric.COMPANY_CITATIONS_PER_PATENT: (None, None),
    ChartMetric.COMPANY_PAPERS: (None, None),
    ChartMetric.COMPANY_PAPER_CITATIONS: (None, None),
    ChartMetric.COMPANY_PAPER_FWCI: (None, None),
    ChartMetric.COMPANY_REVENUE_GROWTH: (None, None),
    ChartMetric.COMPANY_NET_INCOME_GROWTH: (None, None),
    ChartMetric.COMPANY_RD_GROWTH: (None, None),
    ChartMetric.COMPANY_INTEREST_COVERAGE: (None, None),
    ChartMetric.COMPANY_CASH_CONVERSION: (None, None),
    ChartMetric.COMPANY_WORKING_CAPITAL: (None, None),
    ChartMetric.COMPANY_PAYOUT_RATIO: (None, None),
    ChartMetric.COMPANY_ALTMAN_Z: (None, None),
    ChartMetric.COMPANY_ALTMAN_Z_DOUBLE_PRIME: (None, None),
}

COMPOUNDING_METRICS: Final[FrozenSet[ChartMetric]] = frozenset(
    {
        ChartMetric.REVENUE,
        ChartMetric.MARKET_SIZE,
        ChartMetric.TWELVE_MONTH,
        ChartMetric.LISTED,
        ChartMetric.CATALOGUE_SIZE,
        ChartMetric.MARKETPLACE_SIZE,
        ChartMetric.PUBLISHERS,
    }
)

FLOW_METRICS: Final[FrozenSet[ChartMetric]] = frozenset(
    {
        ChartMetric.ADDED,
        ChartMetric.DELETED,
        ChartMetric.UPDATED,
        ChartMetric.PRODUCTS_ADDED,
        ChartMetric.PRODUCTS_DELETED,
        ChartMetric.PRODUCTS_UPDATED,
        ChartMetric.SOFTWARE_ADDED,
        ChartMetric.SOFTWARE_DELETED,
        ChartMetric.SOFTWARE_UPDATED,
    }
)

ADDITIVE_METRICS: Final[FrozenSet[ChartMetric]] = frozenset(
    {
        ChartMetric.SHARE,
        ChartMetric.REVENUE,
        ChartMetric.ADDED,
        ChartMetric.DELETED,
        ChartMetric.UPDATED,
        ChartMetric.LISTED,
        ChartMetric.CATALOGUE_SIZE,
        ChartMetric.MARKETPLACE_SIZE,
        ChartMetric.PRODUCTS_ADDED,
        ChartMetric.PRODUCTS_DELETED,
        ChartMetric.PRODUCTS_UPDATED,
        ChartMetric.SOFTWARE_ADDED,
        ChartMetric.SOFTWARE_DELETED,
        ChartMetric.SOFTWARE_UPDATED,
    }
)

CRAWL_METRICS: Final[FrozenSet[ChartMetric]] = frozenset(
    {
        ChartMetric.ADDED,
        ChartMetric.DELETED,
        ChartMetric.UPDATED,
        ChartMetric.LISTED,
        ChartMetric.CATALOGUE_SIZE,
        ChartMetric.MARKETPLACE_SIZE,
        ChartMetric.PRODUCTS_ADDED,
        ChartMetric.PRODUCTS_DELETED,
        ChartMetric.PRODUCTS_UPDATED,
        ChartMetric.SOFTWARE_ADDED,
        ChartMetric.SOFTWARE_DELETED,
        ChartMetric.SOFTWARE_UPDATED,
    }
)

PLAYER_METRICS: Final[FrozenSet[ChartMetric]] = frozenset({ChartMetric.SHARE, ChartMetric.REVENUE})

METRIC_SOURCES: Final[Dict[ChartMetric, DatasetKind]] = {
    ChartMetric.PERIOD: DatasetKind.STATISTICS,
    ChartMetric.PUBLISHED: DatasetKind.STATISTICS,
    ChartMetric.SHARE: DatasetKind.STATISTICS,
    ChartMetric.REVENUE: DatasetKind.STATISTICS,
    ChartMetric.MARKET_SIZE: DatasetKind.STATISTICS,
    ChartMetric.TWELVE_MONTH: DatasetKind.STATISTICS,
    ChartMetric.GROWTH: DatasetKind.STATISTICS,
    ChartMetric.CATALOGUE_SIZE: DatasetKind.CATALOGUE,
    ChartMetric.MARKETPLACE_SIZE: DatasetKind.MARKETPLACE,
    ChartMetric.PUBLISHERS: DatasetKind.MARKETPLACE,
    ChartMetric.PRODUCTS_ADDED: DatasetKind.CATALOGUE,
    ChartMetric.PRODUCTS_DELETED: DatasetKind.CATALOGUE,
    ChartMetric.PRODUCTS_UPDATED: DatasetKind.CATALOGUE,
    ChartMetric.SOFTWARE_ADDED: DatasetKind.MARKETPLACE,
    ChartMetric.SOFTWARE_DELETED: DatasetKind.MARKETPLACE,
    ChartMetric.SOFTWARE_UPDATED: DatasetKind.MARKETPLACE,
}

COUNTED_METRICS: Final[Dict[ChartMetric, ChartMetric]] = {
    ChartMetric.CATALOGUE_SIZE: ChartMetric.LISTED,
    ChartMetric.MARKETPLACE_SIZE: ChartMetric.LISTED,
    ChartMetric.PRODUCTS_ADDED: ChartMetric.ADDED,
    ChartMetric.PRODUCTS_DELETED: ChartMetric.DELETED,
    ChartMetric.PRODUCTS_UPDATED: ChartMetric.UPDATED,
    ChartMetric.SOFTWARE_ADDED: ChartMetric.ADDED,
    ChartMetric.SOFTWARE_DELETED: ChartMetric.DELETED,
    ChartMetric.SOFTWARE_UPDATED: ChartMetric.UPDATED,
}

COMPANY_METRICS: Final[Dict[ChartMetric, CompanyIndicator]] = {
    ChartMetric.COMPANY_REVENUE: CompanyIndicator.REVENUE,
    ChartMetric.COMPANY_NET_INCOME: CompanyIndicator.NET_INCOME,
    ChartMetric.COMPANY_OPERATING_INCOME: CompanyIndicator.OPERATING_INCOME,
    ChartMetric.COMPANY_EBITDA: CompanyIndicator.EBITDA,
    ChartMetric.COMPANY_TOTAL_ASSETS: CompanyIndicator.TOTAL_ASSETS,
    ChartMetric.COMPANY_TOTAL_EQUITY: CompanyIndicator.TOTAL_EQUITY,
    ChartMetric.COMPANY_MARKET_CAP: CompanyIndicator.MARKET_CAP,
    ChartMetric.COMPANY_ENTERPRISE_VALUE: CompanyIndicator.ENTERPRISE_VALUE,
    ChartMetric.COMPANY_GROSS_MARGIN: CompanyIndicator.GROSS_MARGIN,
    ChartMetric.COMPANY_OPERATING_MARGIN: CompanyIndicator.OPERATING_MARGIN,
    ChartMetric.COMPANY_NET_MARGIN: CompanyIndicator.NET_MARGIN,
    ChartMetric.COMPANY_ROE: CompanyIndicator.ROE,
    ChartMetric.COMPANY_ROA: CompanyIndicator.ROA,
    ChartMetric.COMPANY_ROIC: CompanyIndicator.ROIC,
    ChartMetric.COMPANY_FREE_CASH_FLOW: CompanyIndicator.FREE_CASH_FLOW,
    ChartMetric.COMPANY_CASH: CompanyIndicator.CASH,
    ChartMetric.COMPANY_TOTAL_DEBT: CompanyIndicator.TOTAL_DEBT,
    ChartMetric.COMPANY_NET_DEBT: CompanyIndicator.NET_DEBT,
    ChartMetric.COMPANY_DEBT_TO_EQUITY: CompanyIndicator.DEBT_TO_EQUITY,
    ChartMetric.COMPANY_NET_DEBT_TO_EBITDA: CompanyIndicator.NET_DEBT_TO_EBITDA,
    ChartMetric.COMPANY_CURRENT_RATIO: CompanyIndicator.CURRENT_RATIO,
    ChartMetric.COMPANY_QUICK_RATIO: CompanyIndicator.QUICK_RATIO,
    ChartMetric.COMPANY_RD_EXPENSE: CompanyIndicator.RD_EXPENSE,
    ChartMetric.COMPANY_RD_INTENSITY: CompanyIndicator.RD_INTENSITY,
    ChartMetric.COMPANY_CAPITALISED_DEVELOPMENT: CompanyIndicator.CAPITALISED_DEVELOPMENT,
    ChartMetric.COMPANY_RD_RETURN: CompanyIndicator.RD_RETURN,
    ChartMetric.COMPANY_PATENT_FILINGS: CompanyIndicator.PATENT_FILINGS,
    ChartMetric.COMPANY_PATENT_FAMILIES: CompanyIndicator.PATENT_FAMILIES,
    ChartMetric.COMPANY_PATENT_GRANTS: CompanyIndicator.PATENT_GRANTS,
    ChartMetric.COMPANY_PATENT_CITATIONS: CompanyIndicator.PATENT_CITATIONS,
    ChartMetric.COMPANY_CITATIONS_PER_PATENT: CompanyIndicator.CITATIONS_PER_PATENT,
    ChartMetric.COMPANY_PAPERS: CompanyIndicator.PAPERS,
    ChartMetric.COMPANY_PAPER_CITATIONS: CompanyIndicator.PAPER_CITATIONS,
    ChartMetric.COMPANY_PAPER_FWCI: CompanyIndicator.PAPER_FWCI,
    ChartMetric.COMPANY_REVENUE_GROWTH: CompanyIndicator.REVENUE_GROWTH,
    ChartMetric.COMPANY_NET_INCOME_GROWTH: CompanyIndicator.NET_INCOME_GROWTH,
    ChartMetric.COMPANY_RD_GROWTH: CompanyIndicator.RD_GROWTH,
    ChartMetric.COMPANY_INTEREST_COVERAGE: CompanyIndicator.INTEREST_COVERAGE,
    ChartMetric.COMPANY_CASH_CONVERSION: CompanyIndicator.CASH_CONVERSION,
    ChartMetric.COMPANY_WORKING_CAPITAL: CompanyIndicator.WORKING_CAPITAL,
    ChartMetric.COMPANY_PAYOUT_RATIO: CompanyIndicator.PAYOUT_RATIO,
    ChartMetric.COMPANY_ALTMAN_Z: CompanyIndicator.ALTMAN_Z,
    ChartMetric.COMPANY_ALTMAN_Z_DOUBLE_PRIME: CompanyIndicator.ALTMAN_Z_DOUBLE_PRIME,
    ChartMetric.COMPANY_PIOTROSKI_F: CompanyIndicator.PIOTROSKI_F,
    ChartMetric.COMPANY_EMPLOYEES: CompanyIndicator.EMPLOYEES,
    ChartMetric.COMPANY_FUNDING_RAISED: CompanyIndicator.FUNDING_RAISED,
    ChartMetric.COMPANY_FUNDING_TOTAL: CompanyIndicator.FUNDING_TOTAL,
    ChartMetric.COMPANY_VALUATION: CompanyIndicator.VALUATION,
    ChartMetric.COMPANY_REVENUE_RUN_RATE: CompanyIndicator.REVENUE_RUN_RATE,
}

TRANSFORM_UNITS: Final[Dict[ValueTransform, MetricUnit]] = {
    ValueTransform.SHARE_OF_TOTAL: MetricUnit.PERCENT,
    ValueTransform.INDEXED: MetricUnit.INDEX,
    ValueTransform.YOY: MetricUnit.PERCENT,
    ValueTransform.RANK: MetricUnit.RANK,
}

MATRIX_KINDS: Final[FrozenSet[ChartKind]] = frozenset({ChartKind.HEATMAP, ChartKind.MIX})

SCOPE_DATASETS: Final[Dict[ChartScope, DatasetKind]] = {
    ChartScope.STATISTICS: DatasetKind.STATISTICS,
    ChartScope.CATALOGUE: DatasetKind.CATALOGUE,
    ChartScope.MARKETPLACE: DatasetKind.MARKETPLACE,
}
