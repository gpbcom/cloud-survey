from __future__ import annotations

from enum import StrEnum, unique

# Standard Library Imports.
from logging import getLogger
from statistics import median
from typing import List

LOGGER = getLogger(__name__)


@unique
class Verdict(StrEnum):
    """Enums representing what the project's data says of a claim of the paper.

    Attributes:
        SUPPORTED (str): The data agrees with the claim.
        PARTLY_SUPPORTED (str): The data agrees with part of the claim, or only on a narrower scope.
        NOT_CONFIRMED (str): The data does not show what the claim says, without proving it wrong.
        CONTRADICTED (str): The data says the opposite of the claim.
        NOT_TESTABLE (str): The project holds no data to test the claim.
        PENDING (str): The check has not run yet.
    """

    SUPPORTED = "supported"
    PARTLY_SUPPORTED = "partly-supported"
    NOT_CONFIRMED = "not-confirmed"
    CONTRADICTED = "contradicted"
    NOT_TESTABLE = "not-testable"
    PENDING = "pending"

    @property
    def label(self) -> str:
        """Get the verdict as shown to a reader.

        Returns:
            str: Its label, e.g. `Partly supported`.
        """
        LOGGER.info("Get the verdict as shown to a reader.")
        match self:
            case Verdict.SUPPORTED:
                return "Supported"
            case Verdict.PARTLY_SUPPORTED:
                return "Partly supported"
            case Verdict.NOT_CONFIRMED:
                return "Not confirmed"
            case Verdict.CONTRADICTED:
                return "Contradicted"
            case Verdict.NOT_TESTABLE:
                return "Not testable"
            case _:
                return "Running…"


@unique
class CheckKind(StrEnum):
    """Enums representing the tests run on the project's data, one per testable claim.

    Attributes:
        CONCENTRATION (str): The share of the big three in Europe (Synergy).
        SHARE_TREND (str): The trend of AWS's and Microsoft's world shares (Synergy).
        GROWTH (str): The growth of each provider against its initial size (cloud revenue).
        BREADTH (str): The catalogue products of the five providers the paper names.
        INNOVATION (str): The dated product launches per provider and year.
        EGRESS_PRICE (str): The list cost of AWS's internet egress in Europe over time.
        STORAGE_SHIFT (str): AWS's storage price around the egress waivers and the Data Act.
        EGRESS_SHARE (str): A one-time export of every stored byte against a year's bill (cost simulator).
        SWITCHING_SAVINGS (str): The price spread between the providers against the export cost (cost simulator).
    """

    CONCENTRATION = "concentration"
    SHARE_TREND = "share-trend"
    GROWTH = "growth"
    BREADTH = "breadth"
    INNOVATION = "innovation"
    EGRESS_PRICE = "egress-price"
    STORAGE_SHIFT = "storage-shift"
    EGRESS_SHARE = "egress-share"
    SWITCHING_SAVINGS = "switching-savings"


@unique
class PolicyEvent(StrEnum):
    """Enums representing the dated price and policy events the paper's predictions are compared with.

    Attributes:
        AWS_FREE_TIER (str): AWS raises its free monthly egress from 1 GB to 100 GB.
        GCP_EXIT_WAIVER (str): Google Cloud waives the egress fees of a customer leaving.
        AWS_EXIT_WAIVER (str): AWS waives the egress fees of a customer leaving.
        AZURE_EXIT_WAIVER (str): Microsoft Azure waives the egress fees of a customer leaving.
        DATA_ACT_APPLIES (str): The EU Data Act applies (switching charges capped at cost).
        SWITCHING_CHARGES_BANNED (str): The Data Act bans switching charges.
    """

    AWS_FREE_TIER = "aws-free-tier"
    GCP_EXIT_WAIVER = "gcp-exit-waiver"
    AWS_EXIT_WAIVER = "aws-exit-waiver"
    AZURE_EXIT_WAIVER = "azure-exit-waiver"
    DATA_ACT_APPLIES = "data-act-applies"
    SWITCHING_CHARGES_BANNED = "switching-charges-banned"


@unique
class SynergyLabel(StrEnum):
    """Enums representing the Synergy Research Group share labels the checks read.

    Attributes:
        BIG_THREE (str): Amazon, Microsoft and Google together, in Europe.
        EUROPEAN_PROVIDERS (str): The providers headquartered in Europe, in Europe.
        AMAZON (str): Amazon Web Services, worldwide.
        MICROSOFT (str): Microsoft Azure, worldwide.
    """

    BIG_THREE = "big-three"
    EUROPEAN_PROVIDERS = "european-providers"
    AMAZON = "amazon"
    MICROSOFT = "microsoft"


@unique
class RateRule(StrEnum):
    """Enums representing how the prices of one tier are combined when an offer's rows give it several.

    Attributes:
        HIGHEST (str): The highest price (clean price lists, where repeats agree).
        MEDIAN (str): The median price (scraped pages mixing regions or classes).
        LOWEST (str): The lowest price.
    """

    HIGHEST = "highest"
    MEDIAN = "median"
    LOWEST = "lowest"

    def pick(self, prices: List[float]) -> float:
        """Combine the prices of one tier.

        Args:
            prices (List[float]): The prices, at least one.

        Returns:
            float: The price kept.
        """
        LOGGER.info("Combine the prices of one tier (prices=%d).", len(prices))
        match self:
            case RateRule.HIGHEST:
                return max(prices)
            case RateRule.LOWEST:
                return min(prices)
            case _:
                return median(prices)


@unique
class Granularity(StrEnum):
    """Enums representing the length of a market share's period (`market_shares.granularity`).

    Attributes:
        QUARTER (str): A quarter.
        YEAR (str): A year.
    """

    QUARTER = "quarter"
    YEAR = "year"


@unique
class MarketSegment(StrEnum):
    """Enums representing the market segments the checks read (`market_shares.segment`).

    Attributes:
        CLOUD (str): Cloud infrastructure services.
    """

    CLOUD = "cloud"


@unique
class MarketArea(StrEnum):
    """Enums representing the areas of market shares the checks read (`market_shares.area`).

    Attributes:
        EUROPE (str): Europe.
        WORLD (str): The whole world.
    """

    EUROPE = "eu"
    WORLD = "ww"


@unique
class ShareSource(StrEnum):
    """Enums representing the publishers of market shares the checks read (`market_shares.source`).

    Attributes:
        SYNERGY (str): Synergy Research Group.
    """

    SYNERGY = "synergy"


@unique
class ShareMetric(StrEnum):
    """Enums representing what a market share measures (`market_shares.metric`).

    Attributes:
        REVENUE (str): A share of revenue.
    """

    REVENUE = "revenue"


@unique
class ProviderMetric(StrEnum):
    """Enums representing the measures of a provider the checks read (`provider_metrics.metric`).

    Attributes:
        PRODUCTS (str): The products its catalogue lists.
        LAUNCHES (str): The products it launched in a quarter.
        CLOUD_REVENUE (str): Its cloud revenue in a quarter, in billions of US dollars.
    """

    PRODUCTS = "products"
    LAUNCHES = "launches"
    CLOUD_REVENUE = "cloud-revenue"


@unique
class PriceUnit(StrEnum):
    """Enums representing the price units the checks name (`service_prices.unit`).

    Attributes:
        GIB (str): A gibibyte transferred.
        GIB_MONTH (str): A gibibyte stored for a month.
    """

    GIB = "gib"
    GIB_MONTH = "gib-month"


@unique
class PaperProvider(StrEnum):
    """Enums representing the five providers the paper names, by their identifier in the database.

    Attributes:
        AWS (str): Amazon Web Services.
        AZURE (str): Microsoft Azure.
        GCP (str): Google Cloud.
        IBM (str): IBM Cloud.
        ORACLE (str): Oracle Cloud.
    """

    AWS = "amazon-web-services"
    AZURE = "microsoft-azure"
    GCP = "google-cloud-platform"
    IBM = "ibm-cloud"
    ORACLE = "oracle-cloud"


@unique
class CloudProvider(StrEnum):
    """Enums representing the cloud providers of the cloud-survey database, grouped by country.

    Attributes:
        AWS (str): Amazon Web Services.
        AZURE (str): Microsoft Azure.
        GCP (str): Google Cloud Platform.
        IBM (str): IBM Cloud.
        ORACLE (str): Oracle Cloud.
        OVH (str): OVHcloud.
        SCALEWAY (str): Scaleway (Iliad group).
        COMBELL (str): Combell (Belgium).
        PROXIMUS (str): Proximus NXT (Belgium).
        STACKIT (str): STACKIT (Schwarz group, Germany).
        TCLOUD (str): T Cloud Public, formerly Open Telekom Cloud (Germany).
        ARUBA (str): Aruba Cloud (Italy).
        SEEWEB (str): Seeweb (Italy).
        GCORE (str): Gcore (Luxembourg).
        DEEP (str): DEEP, by POST Luxembourg.
        ARSYS (str): Arsys (Spain).
        GIGAS (str): Gigas (Spain).
        EXOSCALE (str): Exoscale (Switzerland).
        INFOMANIAK (str): Infomaniak (Switzerland).
        CIVO (str): Civo (United Kingdom).
        KRYSTAL (str): Krystal, including Katapult (United Kingdom).
        ALIBABA (str): Alibaba Cloud.
        HUAWEI (str): Huawei Cloud.
        TENCENT (str): Tencent Cloud.
        BAIDU (str): Baidu AI Cloud.
        VOLCENGINE (str): Volcano Engine (ByteDance).
        CTYUN (str): China Telecom Cloud (Tianyi Cloud).
        ECLOUD (str): China Mobile Cloud (ecloud).
        YANDEX_CLOUD (str): Yandex Cloud (Russia).
        VK_CLOUD (str): VK Cloud, formerly Mail.ru Cloud Solutions (Russia).
        CLOUD_RU (str): Cloud.ru, formerly SberCloud (Russia).
        SELECTEL (str): Selectel (Russia).
    """

    AWS = "amazon-web-services"
    AZURE = "microsoft-azure"
    GCP = "google-cloud-platform"
    IBM = "ibm-cloud"
    ORACLE = "oracle-cloud"
    OVH = "ovh-cloud"
    SCALEWAY = "scaleway"
    COMBELL = "combell"
    PROXIMUS = "proximus-nxt"
    STACKIT = "stackit"
    TCLOUD = "t-cloud-public"
    ARUBA = "aruba-cloud"
    SEEWEB = "seeweb"
    GCORE = "gcore"
    DEEP = "deep-post-luxembourg"
    ARSYS = "arsys"
    GIGAS = "gigas"
    EXOSCALE = "exoscale"
    INFOMANIAK = "infomaniak"
    CIVO = "civo"
    KRYSTAL = "krystal"
    ALIBABA = "alibaba-cloud"
    HUAWEI = "huawei-cloud"
    TENCENT = "tencent-cloud"
    BAIDU = "baidu-ai-cloud"
    VOLCENGINE = "volcano-engine"
    CTYUN = "china-telecom-cloud"
    ECLOUD = "china-mobile-cloud"
    YANDEX_CLOUD = "yandex-cloud"
    VK_CLOUD = "vk-cloud"
    CLOUD_RU = "cloud-ru"
    SELECTEL = "selectel"
