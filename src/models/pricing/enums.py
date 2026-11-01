from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class PricingCard(StrEnum):
    """Enums representing the cards of the Price history section, and the blocks of its generated document.

    Attributes:
        CONTROLS (str): The controls and the indicators of each provider (transparency, compute, egress, free tiers).
        BLOCS (str): The same indicators by geopolitical bloc.
        INDEX (str): The compute price index of each provider, by month.
        CHANGES (str): The price changes of each provider, by month.
        REACTIONS (str): Whether a provider's compute price changes lead another's.
        EVENTS (str): The change of the egress prices of the EU regions around the EU Data Act dates.
        BACKTEST (str): The one-month forecasts of the compute index against the naive benchmark.
    """

    CONTROLS = "controls"
    BLOCS = "blocs"
    INDEX = "index"
    CHANGES = "changes"
    REACTIONS = "reactions"
    EVENTS = "events"
    BACKTEST = "backtest"


@unique
class PricingColumn(StrEnum):
    """Enums representing the columns of the price-history tables.

    Attributes:
        PROVIDER (str): The provider.
        BLOC (str): The geopolitical bloc.
        PRODUCTS (str): Its live catalogue products.
        PRICED (str): The share of them with a public price.
        QUOTE (str): The share stated without public price (quote, included, not public).
        COMPUTE (str): The median on-demand price of a vCPU-hour of a plain virtual machine, in US dollars.
        MACHINES (str): The machine prices behind it.
        EGRESS (str): The median first paid tier of internet egress, in US dollars per GiB.
        REGIONS (str): The regions behind it.
        FREE_TIERS (str): The free tiers and trials.
        MONTH (str): The month.
        FIRST (str): The first month of a series.
        INDEX (str): The compute index of the month, 100 at the first month.
        INCREASES (str): The prices raised that month.
        DECREASES (str): The prices lowered that month.
        MEDIAN_CHANGE (str): The median relative change of the changed prices.
        RESET (str): Whether the month holds a key reset (its changes are not price changes).
        PAIR (str): The two providers compared.
        MONTHS (str): The months paired.
        LAG (str): The lag of the strongest correlation, in months.
        RHO (str): Its Spearman correlation.
        LEADS (str): The Granger p-value of the lead tested.
        EVENT (str): The dated rule.
        EU_CHANGE (str): The log change of the EU regions' egress price across the event.
        OTHER_CHANGE (str): The same for the other regions.
        EFFECT (str): The difference of the two (the EU effect).
        NAIVE (str): The mean absolute error of the naive forecast (no change).
        DRIFT (str): The mean absolute error of the drift forecast (the mean past change).
        RATIO (str): The drift error over the naive error (below 1: the drift beats the benchmark).
    """

    PROVIDER = "provider"
    BLOC = "bloc"
    PRODUCTS = "products"
    PRICED = "priced"
    QUOTE = "quote"
    COMPUTE = "compute"
    MACHINES = "machines"
    EGRESS = "egress"
    REGIONS = "regions"
    FREE_TIERS = "free-tiers"
    MONTH = "month"
    FIRST = "first"
    INDEX = "index"
    INCREASES = "increases"
    DECREASES = "decreases"
    MEDIAN_CHANGE = "median-change"
    RESET = "reset"
    PAIR = "pair"
    MONTHS = "months"
    LAG = "lag"
    RHO = "rho"
    LEADS = "leads"
    EVENT = "event"
    EU_CHANGE = "eu-change"
    OTHER_CHANGE = "other-change"
    EFFECT = "effect"
    NAIVE = "naive"
    DRIFT = "drift"
    RATIO = "ratio"


@unique
class PricingControl(StrEnum):
    """Enums representing the controls of the Price history section and of the price evolution chart.

    Attributes:
        RUN (str): Read the price history and compute every indicator and dynamic.
        PROVIDERS (str): The providers of the price evolution chart.
        CATEGORY (str): The category of the services offered, and of the provider lines.
        SERVICES (str): The services drawn.
        UNIT (str): The unit compared.
        REGIONS (str): The only regions read.
        ON_DEMAND (str): Whether only the on-demand prices are read.
        EQUIVALENTS (str): Whether the equivalent services of the other providers are added.
        PARTIAL (str): Whether the partial correspondences are added too.
        MODE (str): The monthly median of each service, or the prices of one service.
        DRAW (str): Draw the chart.
        PROFILE (str): The usage profile priced instead of the services (its monthly cost at each provider).
    """

    RUN = "run"
    PROVIDERS = "evolution-providers"
    CATEGORY = "evolution-category"
    SERVICES = "evolution-services"
    UNIT = "evolution-unit"
    REGIONS = "evolution-regions"
    ON_DEMAND = "evolution-on-demand"
    EQUIVALENTS = "evolution-equivalents"
    PARTIAL = "evolution-partial"
    MODE = "evolution-mode"
    DRAW = "evolution-draw"
    PROFILE = "profile"


@unique
class PriceLineMode(StrEnum):
    """Enums representing what a line of the price evolution chart shows.

    Attributes:
        MEDIAN (str): The monthly median price of a service (or of a provider's services), in US dollars per unit.
        DETAIL (str): Each priced dimension of one service (an instance type, a tier), as stated, in its currency.
        LIKE_FOR_LIKE (str): The monthly change of the same priced items chained from month to month, anchored on
            the latest median: a change of sources or of the mix of items moves no line.
    """

    MEDIAN = "median"
    DETAIL = "detail"
    LIKE_FOR_LIKE = "like-for-like"


@unique
class ComparisonNameMode(StrEnum):
    """Enums representing how the name of a priced item is read to compare its prices across sources.

    Attributes:
        TOKEN (str): The first machine or plan name of its texts (letters and digits, e.g. `D2s v3`, `bx2-2x8`).
        LABEL (str): Its whole label, its words normalised (e.g. `Compute - Standard - E4 - OCPU`).
    """

    TOKEN = "token"
    LABEL = "label"


@unique
class ComparisonQualifier(StrEnum):
    """Enums representing the qualifiers of a priced item read from its texts, beside its name and unit.

    Attributes:
        ENGINE (str): The database or middleware engine, e.g. `postgresql`.
        SYSTEM (str): The operating system or licence, e.g. `windows`.
        VARIANT (str): The capacity variant, e.g. `spot`.
        COMMITMENT (str): The commitment, e.g. `committed`.
        TERM (str): The commitment term, e.g. `1y`.
    """

    ENGINE = "engine"
    SYSTEM = "system"
    VARIANT = "variant"
    COMMITMENT = "commitment"
    TERM = "term"


@unique
class LeftOutReason(StrEnum):
    """Enums representing why a service picked is not drawn in the price evolution chart.

    Attributes:
        OTHER_UNIT (str): It has no price in the unit compared (nor in a unit converted to it).
        OTHER_CURRENCY (str): Its prices are in another currency than the first one drawn (detail mode).
        OVER_LINES (str): The most lines drawn at once are drawn already.
        NO_HISTORY (str): Its prices have no month in the period drawn.
        MISSING_ITEM (str): An item of the usage profile has no price at the provider.
    """

    OTHER_UNIT = "other-unit"
    OTHER_CURRENCY = "other-currency"
    OVER_LINES = "over-lines"
    NO_HISTORY = "no-history"
    MISSING_ITEM = "missing-item"
