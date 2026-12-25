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
        HISTORY (str): Fill the price history: survey the archives, read the archived past prices, match the services.
        COMPUTE_REGIONS (str): The only regions of the compute prices the analysis keeps, every region by default.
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
    HISTORY = "history"
    COMPUTE_REGIONS = "compute-regions"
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


@unique
class BenchmarkSource(StrEnum):
    """Enums representing the outside price sources the stored prices are benchmarked against.

    Attributes:
        AZURE_RETAIL (str): The Azure Retail Prices API (official).
        AWS_PRICE_LIST (str): The AWS Price List bulk files (official).
        GOOGLE_BILLING (str): The Google Cloud Billing Catalog API (official, with an API key).
        VANTAGE (str): The instance lists of Vantage (ec2instances.info) for Azure and Google.
        INFRACOST (str): The Infracost Cloud Pricing API (with an API key).
        EU_PRICE_INDEX (str): The EU Cloud Price Index of MoveInfra (CC BY 4.0).
        STORAGE_SERIES (str): The object storage prices over time of datahub (public domain).
        LITERATURE (str): The yearly price changes measured by the academic studies.
        AWS_VERSIONS (str): The past versions of the AWS EC2 price list, compared with the stored history.
        AZURE_EFFECTIVE (str): The effective start dates of the Azure Retail prices, compared with the stored history.
    """

    AZURE_RETAIL = "azure-retail"
    AWS_PRICE_LIST = "aws-price-list"
    GOOGLE_BILLING = "google-billing"
    VANTAGE = "vantage"
    INFRACOST = "infracost"
    EU_PRICE_INDEX = "eu-price-index"
    STORAGE_SERIES = "storage-series"
    LITERATURE = "literature"
    AWS_VERSIONS = "aws-versions"
    AZURE_EFFECTIVE = "azure-effective-dates"


@unique
class BenchmarkKind(StrEnum):
    """Enums representing what an outside price source is.

    Attributes:
        OFFICIAL (str): The provider's own price list or API.
        THIRD_PARTY (str): A company's collection of the providers' prices.
        OPEN_DATASET (str): An open dataset under a free licence.
        LITERATURE (str): A figure published by a study.
    """

    OFFICIAL = "official"
    THIRD_PARTY = "third-party"
    OPEN_DATASET = "open-dataset"
    LITERATURE = "literature"


@unique
class BenchmarkStatus(StrEnum):
    """Enums representing how the benchmark against a source went.

    Attributes:
        OK (str): The source was read and compared.
        SKIPPED (str): The source was not read (its API key is not set, or it was not asked).
        FAILED (str): The source could not be read or understood.
    """

    OK = "ok"
    SKIPPED = "skipped"
    FAILED = "failed"


@unique
class MatchVerdict(StrEnum):
    """Enums representing how a stored price compares with the outside one.

    Attributes:
        SAME (str): Within the `same` tolerance (rounding, exchange rate).
        CLOSE (str): Within the `close` tolerance.
        FAR (str): Further apart.
        MISSING (str): No stored price of the item in the region.
    """

    SAME = "same"
    CLOSE = "close"
    FAR = "far"
    MISSING = "missing"


@unique
class DateVerdict(StrEnum):
    """Enums representing how the stored history dates an official price.

    Attributes:
        AGREES (str): The stored history has the price from the official start, within a month.
        LATER_COVERAGE (str): The stored history starts after the official start: it cannot say.
        LATE (str): The stored history had another price after the official start.
        EARLY (str): The stored history had the price before the official start.
        MISSING (str): The stored history never had the price.
    """

    AGREES = "agrees"
    LATER_COVERAGE = "later-coverage"
    LATE = "late"
    EARLY = "early"
    MISSING = "missing"


@unique
class PricingFinding(StrEnum):
    """Enums representing the headline figures and findings of the price-history overview.

    Attributes:
        PROVIDERS (str): The number of providers measured (a tile).
        MONTH (str): The latest month of the history (a tile).
        INDEX_MONTHS (str): The number of provider-months of the compute index (a tile).
        COVERAGE (str): The providers publishing the most and the fewest prices.
        INDEX (str): The compute index which moved the most over the history.
        CHANGES (str): The provider which changed the most prices.
        REACTIONS (str): The strongest lead-lag link between two providers.
        EVENTS (str): The largest egress effect around a Data Act date.
        BACKTEST (str): How often the drift forecast beats the naive benchmark.
    """

    PROVIDERS = "providers"
    MONTH = "month"
    INDEX_MONTHS = "index-months"
    COVERAGE = "coverage"
    INDEX = "index"
    CHANGES = "changes"
    REACTIONS = "reactions"
    EVENTS = "events"
    BACKTEST = "backtest"


@unique
class PricesMode(StrEnum):
    """Enums representing the modes of the Prices card, one shown at a time.

    Attributes:
        COMPARE (str): Compare the providers: per use case, per equivalent services or over a growth scenario.
        EVOLUTION (str): The prices of providers and services over the stored history.
        INDICATORS (str): The price indicators and dynamics (index, changes, lead-lag, Data Act, back-test).
    """

    COMPARE = "compare"
    EVOLUTION = "evolution"
    INDICATORS = "indicators"


@unique
class CompareMode(StrEnum):
    """Enums representing what the providers are compared on.

    Attributes:
        PROFILE (str): A use case written as a usage profile: its monthly cost at each provider.
        CATEGORY (str): A use case written as a taxonomy category: the median price of its services.
        EQUIVALENTS (str): The equivalent services of the services picked (the correspondences).
        GROWTH (str): A company growing from start-up to large corporation, over a timeline.
        OPTIMISE (str): The best set of services of a use case at each provider, and its ranked alternatives.
    """

    PROFILE = "profile"
    CATEGORY = "category"
    EQUIVALENTS = "equivalents"
    GROWTH = "growth"
    OPTIMISE = "optimise"


@unique
class PriceValueMode(StrEnum):
    """Enums representing how the compared prices are drawn.

    Attributes:
        ABSOLUTE (str): The prices themselves, in US dollars.
        REFERENCE_INDEX (str): Each price over the reference provider's price of the same month, times 100.
    """

    ABSOLUTE = "absolute"
    REFERENCE_INDEX = "reference-index"


@unique
class RegionAggregate(StrEnum):
    """Enums representing how the prices of a provider's regions make one value.

    Attributes:
        MEDIAN (str): The median of the regions.
        CHEAPEST (str): The cheapest region.
        MEAN (str): The mean of the regions.
        DEAREST (str): The dearest region.
        BY_REGION (str): No aggregate: a value per region.
    """

    MEDIAN = "median"
    CHEAPEST = "cheapest"
    MEAN = "mean"
    DEAREST = "dearest"
    BY_REGION = "by-region"


@unique
class ResidencyRule(StrEnum):
    """Enums representing where a company's data may be hosted, from its location.

    Attributes:
        ANYWHERE (str): Every region (the location picks nothing).
        NEAREST (str): The region nearest to the company (latency), wherever it is.
        JURISDICTION (str): The regions under the company's jurisdiction (the European Union, or its country).
        COUNTRY (str): The regions of the company's country only.
    """

    ANYWHERE = "anywhere"
    NEAREST = "nearest"
    JURISDICTION = "jurisdiction"
    COUNTRY = "country"


@unique
class Redundancy(StrEnum):
    """Enums representing how redundant a deployment is, which multiplies its cost.

    Attributes:
        SINGLE_ZONE (str): One availability zone.
        MULTI_ZONE (str): Several availability zones of one region (it needs a region with that many zones).
        MULTI_REGION (str): Two regions allowed by the residency rule (it needs a second one).
    """

    SINGLE_ZONE = "single-zone"
    MULTI_ZONE = "multi-zone"
    MULTI_REGION = "multi-region"


@unique
class WorldArea(StrEnum):
    """Enums representing the areas of the world the regions are grouped in.

    Attributes:
        EUROPE (str): Europe.
        NORTH_AMERICA (str): North America.
        SOUTH_AMERICA (str): Latin America.
        ASIA_PACIFIC (str): Asia and the Pacific, China excluded.
        CHINA (str): Mainland China.
        MIDDLE_EAST (str): The Middle East.
        AFRICA (str): Africa.
        OCEANIA (str): Australia and New Zealand.
        RUSSIA (str): Russia and Central Asia.
    """

    EUROPE = "europe"
    NORTH_AMERICA = "north-america"
    SOUTH_AMERICA = "south-america"
    ASIA_PACIFIC = "asia-pacific"
    CHINA = "china"
    MIDDLE_EAST = "middle-east"
    AFRICA = "africa"
    OCEANIA = "oceania"
    RUSSIA = "russia"


@unique
class IndicatorTone(StrEnum):
    """Enums representing how a value of an indicator reads, which colours it.

    Attributes:
        GOOD (str): Favourable to the buyer (cheaper, falling, a forecast beating the benchmark).
        NEUTRAL (str): Neither (on par, no significant link).
        CAUTION (str): Worth a look (slightly dearer, a weak link).
        BAD (str): Unfavourable to the buyer (dearer, rising).
    """

    GOOD = "good"
    NEUTRAL = "neutral"
    CAUTION = "caution"
    BAD = "bad"


@unique
class GrowthGap(StrEnum):
    """Enums representing why a provider has no cost in a month of a growth scenario.

    Attributes:
        NOT_LAUNCHED (str): A service of the stage was not launched yet at the provider.
        REGION_NOT_OPEN (str): No region allowed by the residency rule was open yet.
        NOT_ARCHIVED (str): The service existed, but no price of that month is stored.
        NOT_PRICED (str): An item of the stage has no price at the provider.
        NOT_ELIGIBLE (str): No region of the provider meets the residency rule or the redundancy.
    """

    NOT_LAUNCHED = "not-launched"
    REGION_NOT_OPEN = "region-not-open"
    NOT_ARCHIVED = "not-archived"
    NOT_PRICED = "not-priced"
    NOT_ELIGIBLE = "not-eligible"


@unique
class PriceIndicator(StrEnum):
    """Enums representing the price indicators defined in the glossary of the Prices card (`conf/help.yaml`).

    Attributes:
        PRICED (str): The share of the catalogue with a public price.
        QUOTE (str): The share of the catalogue without public price.
        COMPUTE (str): The median on-demand price of a vCPU-hour.
        EGRESS (str): The median first paid tier of internet egress.
        FREE_TIERS (str): The free tiers and trials.
        INDEX (str): The compute index, 100 at the provider's first month.
        INCREASES (str): The prices raised in a month.
        DECREASES (str): The prices lowered in a month.
        MEDIAN_CHANGE (str): The median relative change of the prices changed in a month.
        LAG (str): The lag of the strongest correlation of two providers' price changes.
        RHO (str): The Spearman correlation at that lag.
        LEADS (str): The Granger p-value of one provider leading another.
        EU_CHANGE (str): The log change of the EU regions' egress price across a rule.
        OTHER_CHANGE (str): The same for the other regions.
        EFFECT (str): The EU effect of a rule (difference in differences).
        NAIVE (str): The error of the naive forecast.
        DRIFT (str): The error of the drift forecast.
        RATIO (str): The drift error over the naive error.
        REFERENCE_INDEX (str): A price over the reference provider's price of the same month, times 100.
        WORKLOAD_COST (str): The monthly cost of a usage profile.
        CATEGORY_MEDIAN (str): The median price of the services of a category.
        CUMULATIVE_COST (str): The total spent since the founding of a growth scenario.
        FREE_SAVED (str): What the free tiers and credits saved over a growth scenario.
        REGION_DISTANCE (str): How far the region priced is from the company.
        CONFIGURATION_GAP (str): How much dearer a configuration of a use case's services is than the best one.

    Notes:
        The values of the indicators of the tables are those of their `PricingColumn`, so that a column finds its
        definition.
    """

    PRICED = "priced"
    QUOTE = "quote"
    COMPUTE = "compute"
    EGRESS = "egress"
    FREE_TIERS = "free-tiers"
    INDEX = "index"
    INCREASES = "increases"
    DECREASES = "decreases"
    MEDIAN_CHANGE = "median-change"
    LAG = "lag"
    RHO = "rho"
    LEADS = "leads"
    EU_CHANGE = "eu-change"
    OTHER_CHANGE = "other-change"
    EFFECT = "effect"
    NAIVE = "naive"
    DRIFT = "drift"
    RATIO = "ratio"
    REFERENCE_INDEX = "reference-index"
    WORKLOAD_COST = "workload-cost"
    CATEGORY_MEDIAN = "category-median"
    CUMULATIVE_COST = "cumulative-cost"
    FREE_SAVED = "free-saved"
    REGION_DISTANCE = "region-distance"
    CONFIGURATION_GAP = "configuration-gap"


@unique
class CostPeriod(StrEnum):
    """Enums representing the period a workload cost is stated per.

    Attributes:
        MONTH (str): US dollars per month.
        YEAR (str): US dollars per year: the sum of twelve months (of each company year in a growth scenario).
    """

    MONTH = "month"
    YEAR = "year"


@unique
class CompareControl(StrEnum):
    """Enums representing the controls of the Prices card (its modes, and the Compare mode's pickers).

    Attributes:
        MODE_COMPARE (str): The Compare mode.
        MODE_EVOLUTION (str): The Evolution mode.
        MODE_INDICATORS (str): The Indicators mode.
        GLOSSARY (str): Open or close the glossary of the indicators.
        FOCUS (str): Show the chart alone, every row of controls hidden until brought back.
        LEVERS (str): The FinOps levers the optimiser may pull.
        MODE (str): What the providers are compared on.
        PROFILE (str): The use case written as a usage profile.
        CATEGORY (str): The use case written as a taxonomy category.
        SERVICES (str): The services whose equivalents are compared.
        SCENARIO (str): The growth scenario.
        FOUNDED (str): The month the company of the scenario is founded.
        PARTIAL (str): Whether the items without price are left out of a cost.
        ASSUMPTIONS (str): Open the usage assumptions panel.
        PROVIDERS (str): The providers compared.
        COUNTRY (str): Where the company is.
        RESIDENCY (str): Where its data may be hosted.
        REDUNDANCY (str): How redundant the deployment is.
        OVERRIDES (str): The regions picked per provider, replacing the location.
        AGGREGATE (str): How a provider's regions make one value.
        VALUE_MODE (str): Absolute prices or the reference index.
        REFERENCE (str): The provider at 100.
        PERIOD (str): US dollars per month or per year.
        DRAW (str): Draw the comparison.
        METHOD (str): How the best set of services is searched (Optimise).
        ALTERNATIVES (str): The ranked configurations shown after the best one (Optimise).
        CO_LOCATE (str): Whether every item of a configuration sits in one region (Optimise).
    """

    MODE_COMPARE = "mode-compare"
    MODE_EVOLUTION = "mode-evolution"
    MODE_INDICATORS = "mode-indicators"
    GLOSSARY = "glossary"
    FOCUS = "focus"
    LEVERS = "levers"
    MODE = "compare-mode"
    PROFILE = "compare-profile"
    CATEGORY = "compare-category"
    SERVICES = "compare-services"
    SCENARIO = "compare-scenario"
    FOUNDED = "compare-founded"
    PARTIAL = "compare-partial"
    ASSUMPTIONS = "compare-assumptions"
    PROVIDERS = "compare-providers"
    COUNTRY = "compare-country"
    RESIDENCY = "compare-residency"
    REDUNDANCY = "compare-redundancy"
    OVERRIDES = "compare-overrides"
    AGGREGATE = "compare-aggregate"
    VALUE_MODE = "compare-value-mode"
    REFERENCE = "compare-reference"
    PERIOD = "compare-period"
    DRAW = "compare-draw"
    METHOD = "compare-method"
    ALTERNATIVES = "compare-alternatives"
    CO_LOCATE = "compare-co-locate"


@unique
class ReferenceMethod(StrEnum):
    """Enums representing how a reference cost of a use case was obtained.

    Attributes:
        RECOMPUTED (str): Recomputed from the provider's official public price list.
        PUBLISHED (str): A published estimate of a comparable workload (a third party, a provider's example).
    """

    RECOMPUTED = "recomputed-official-prices"
    PUBLISHED = "published-estimate"


@unique
class Comparability(StrEnum):
    """Enums representing how close a reference workload is to the use case.

    Attributes:
        EXACT (str): The same items, units and quantities.
        CLOSE (str): An item priced in another unit, or a close equivalent.
        LOOSE (str): Items missing or of another kind: an order of magnitude only.
    """

    EXACT = "exact"
    CLOSE = "close"
    LOOSE = "loose"


@unique
class CredibilityVerdict(StrEnum):
    """Enums representing how close the simulated cost is to a reference.

    Attributes:
        AGREES (str): Within 10 % of the reference.
        NEAR (str): Within 25 %.
        DIVERGES (str): Further than 25 %.
        NOT_SIMULATED (str): The simulator prices no cost (an item without price, a region not stored).
    """

    AGREES = "agrees"
    NEAR = "near"
    DIVERGES = "diverges"
    NOT_SIMULATED = "not-simulated"


@unique
class OptimisationMethod(StrEnum):
    """Enums representing how the best set of services of a use case is searched at a provider.

    Attributes:
        SEPARABLE (str): Each item its cheapest offer, the next configurations ranked exactly (k-best sums).
        MILP (str): A mixed-integer linear programme: instances packed by vCPU and memory, commitments, one region.
    """

    SEPARABLE = "separable"
    MILP = "milp"


@unique
class ConfigurationKind(StrEnum):
    """Enums representing what a configuration of a use case's services stands for.

    Attributes:
        BEST (str): The cheapest configuration found.
        ALTERNATIVE (str): A next-cheapest configuration (ranked).
        MEDIAN (str): The median offer of each item (a typical pick).
        P90 (str): The 90th-percentile offer of each item (a poor pick).
        DEAREST (str): The dearest compliant offer of each item (an upper bound).
    """

    BEST = "best"
    ALTERNATIVE = "alternative"
    MEDIAN = "median"
    P90 = "p90"
    DEAREST = "dearest"


@unique
class FinOpsLever(StrEnum):
    """Enums representing a FinOps lever the optimiser may pull to lower a use case's cost at a provider.

    Attributes:
        COMMITMENTS (str): Reserved instances, savings plans and commitments, on the steady baseline only, every
            term and payment option (upfront spread over the term).
        SPOT (str): Spot or preemptible capacity, for the items flagged interruptible only.
        SCHEDULE (str): Office hours, for the items flagged scheduled only (stopped at night and at weekends).
        SUSTAINED_USE (str): Google's automatic sustained-use discount, computed from its published rule.
        NEGOTIATED (str): A negotiated discount per provider (EDP, MACC, private pricing): not public, set by hand.
        BYOL (str): Licences the company owns (Windows, SQL Server): bring your own licence, Azure Hybrid Benefit.
        ARM (str): ARM machines (Graviton, Ampere, Cobalt, Axion, Kunpeng, Yitian).
        TIERING (str): Infrequent-access and archive storage classes, for the storage items read rarely.
    """

    COMMITMENTS = "commitments"
    SPOT = "spot"
    SCHEDULE = "schedule"
    SUSTAINED_USE = "sustained-use"
    NEGOTIATED = "negotiated"
    BYOL = "byol"
    ARM = "arm"
    TIERING = "tiering"


@unique
class LeverStatus(StrEnum):
    """Enums representing what a FinOps lever did for a use case at a provider.

    Attributes:
        USED (str): It lowered the best configuration's cost.
        AVAILABLE (str): Priced there, but not cheaper for this use case.
        MISSING (str): Not priced there (no data): a warning, the provider may be dearer than it is.
        NOT_APPLICABLE (str): Nothing in the use case may use it (no interruptible item, no storage read rarely...).
        OFF (str): Not asked for.
    """

    USED = "used"
    AVAILABLE = "available"
    MISSING = "missing"
    NOT_APPLICABLE = "not-applicable"
    OFF = "off"


@unique
class PaymentOption(StrEnum):
    """Enums representing how a commitment is paid.

    Attributes:
        NONE (str): Not a commitment, or paid as used.
        NO_UPFRONT (str): Paid monthly over the term.
        PARTIAL_UPFRONT (str): Part paid at purchase, a lower rate monthly.
        ALL_UPFRONT (str): The whole term paid at purchase.
    """

    NONE = ""
    NO_UPFRONT = "No Upfront"
    PARTIAL_UPFRONT = "Partial Upfront"
    ALL_UPFRONT = "All Upfront"
