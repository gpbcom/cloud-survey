from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import pytest
from pydantic import JsonValue

from analytics.pricing.benchmark.benchmark_loader import BenchmarkLoader
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.benchmark.sources.official.aws_price_list_source import AwsPriceListSource
from analytics.pricing.benchmark.sources.official.azure_retail_source import AzureRetailSource
from analytics.pricing.benchmark.sources.official.google_billing_source import GoogleBillingSource
from analytics.pricing.benchmark.sources.third_party.eu_price_index_source import EuPriceIndexSource
from analytics.pricing.benchmark.sources.third_party.infracost_source import InfracostSource
from analytics.pricing.benchmark.sources.third_party.vantage_source import VantageSource
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.enums import BenchmarkSource

AZURE_PAGE: Dict[str, JsonValue] = {
    "BillingCurrency": "USD",
    "Items": [
        {
            "currencyCode": "USD",
            "retailPrice": 0.096,
            "armRegionName": "eastus",
            "effectiveStartDate": "2017-12-15T00:00:00Z",
            "armSkuName": "Standard_D2s_v3",
            "skuName": "D2s v3",
            "productName": "Virtual Machines DSv3 Series",
            "meterName": "D2s v3",
            "serviceName": "Virtual Machines",
            "unitOfMeasure": "1 Hour",
        },
        {
            "currencyCode": "USD",
            "retailPrice": 0.188,
            "armRegionName": "eastus",
            "armSkuName": "Standard_D2s_v3",
            "skuName": "D2s v3",
            "productName": "Virtual Machines DSv3 Series Windows",
            "meterName": "D2s v3",
            "serviceName": "Virtual Machines",
            "unitOfMeasure": "1 Hour",
        },
        {
            "currencyCode": "USD",
            "retailPrice": 0.0192,
            "armRegionName": "eastus",
            "armSkuName": "Standard_D2s_v3",
            "skuName": "D2s v3 Spot",
            "productName": "Virtual Machines DSv3 Series",
            "meterName": "D2s v3 Spot",
            "serviceName": "Virtual Machines",
            "unitOfMeasure": "1 Hour",
        },
    ],
}
AWS_CSV = "\n".join(
    [
        '"FormatVersion","v1.0"',
        '"Disclaimer","informational purposes only"',
        '"Publication Date","2026-11-03T00:00:00Z"',
        '"Version","20261029175634"',
        '"OfferCode","AmazonEC2"',
        '"SKU","TermType","Unit","PricePerUnit","Currency","EffectiveDate","Instance Type","Tenancy",'
        '"Operating System","Pre Installed S/W","CapacityStatus","operation"',
        '"A1","OnDemand","Hrs","0.0960000000","USD","2026-10-01","m5.large","Shared","Linux","NA","Used",'
        '"RunInstances"',
        '"A2","OnDemand","Hrs","0.1920000000","USD","2026-10-01","m5.large","Shared","Windows","NA","Used",'
        '"RunInstances:0002"',
        '"A3","OnDemand","Hrs","0.1010000000","USD","2026-10-01","m5.large","Dedicated","Linux","NA","Used",'
        '"RunInstances"',
        '"A4","Reserved","Hrs","0.0600000000","USD","2026-10-01","m5.large","Shared","Linux","NA","Used",'
        '"RunInstances"',
        '"A5","OnDemand","Hrs","0.0000000000","USD","2026-10-01","t3.nano","Shared","Linux","NA","Used","RunInstances"',
    ]
)
EU_INDEX: Dict[str, JsonValue] = {
    "generated": "2026-10-28",
    "currency": "EUR",
    "fx": {"date": "2026-10-28", "usdPerEur": 1.1133},
    "providers": [
        {"id": "aws", "region": "eu-central-1"},
        {"id": "azure", "region": "germanywestcentral"},
        {"id": "ovhcloud", "region": "gra"},
        {"id": "hetzner", "region": "fsn1"},
        {"id": "gcp", "region": "europe-west3"},
    ],
    "servers": {
        "aws": [{"name": "m6a.large", "vcpu": 2, "memoryGiB": 8, "monthly": 67.86}],
        "azure": [{"name": "Standard_DS1_v2", "vcpu": 1, "memoryGiB": 0, "monthly": 43.07, "estimated": True}],
        "ovhcloud": [{"name": "b3-8", "vcpu": 2, "memoryGiB": 8, "monthly": 37.38}],
        "hetzner": [{"name": "CX23", "vcpu": 2, "memoryGiB": 4, "monthly": 5.49}],
        "gcp": [
            {"name": "e2-standard-2", "vcpu": 2, "memoryGiB": 8, "monthly": 56.61},
            {"name": "a3-highgpu-1g", "vcpu": 26, "memoryGiB": 234, "monthly": 8559.56},
        ],
    },
}
VANTAGE_AZURE: List[JsonValue] = [
    {
        "instance_type": "d2adsv5",
        "regions": {"germany-west-central": "Germany West Central", "us-east": "East US"},
        "pricing": {
            "germany-west-central": {"linux": {"ondemand": 0.125, "spot_min": 0.0231}, "windows": {"ondemand": 0.2}},
            "us-east": {"linux": {"ondemand": 0.103}},
        },
    }
]
VANTAGE_GCP: List[JsonValue] = [
    {
        "instance_type": "e2-standard-2",
        "vCPU": 2,
        "memory": 8,
        "GPU": 0,
        "pricing": {"europe-west3": {"linux": {"ondemand": "0.0863356"}}, "us-central1": {"linux": {}}},
    },
    {"instance_type": "a2-highgpu-1g", "vCPU": 12, "memory": 85, "GPU": 1, "pricing": {"europe-west3": {}}},
]
GOOGLE_PAGE: Dict[str, JsonValue] = {
    "skus": [
        {
            "description": "N2D AMD Instance Core running in Frankfurt",
            "category": {"usageType": "OnDemand"},
            "serviceRegions": ["europe-west3"],
            "pricingInfo": [
                {
                    "pricingExpression": {
                        "tieredRates": [{"unitPrice": {"currencyCode": "USD", "units": "0", "nanos": 30940000}}]
                    }
                }
            ],
        },
        {
            "description": "Commitment v1: N2D AMD Cpu in Frankfurt for 1 Year",
            "category": {"usageType": "Commit1Yr"},
            "serviceRegions": ["europe-west3"],
            "pricingInfo": [],
        },
        {
            "description": "C3 Sole Tenancy Instance Core running in Frankfurt",
            "category": {"usageType": "OnDemand"},
            "serviceRegions": ["europe-west3"],
            "pricingInfo": [],
        },
    ]
}


class FakeFetcher:
    def __init__(self, answers: Dict[str, JsonValue], files: Optional[Dict[str, Path]] = None) -> None:
        self.answers = answers
        self.files = files or {}
        self.asked: List[Dict[str, JsonValue]] = []

    async def json(
        self,
        url: str,
        parameters: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        hidden: Sequence[str] = (),
        payload: Optional[str] = None,
    ) -> JsonValue:
        self.asked.append(
            {"url": url, "parameters": dict(parameters or {}), "hidden": list(hidden), "payload": payload}
        )
        if url not in self.answers:
            raise BenchmarkSourceError(url, "HTTP 404")
        return self.answers[url]

    async def download(self, url: str) -> Path:
        return self.files[url]


@pytest.fixture
def config() -> BenchmarkConfig:
    return BenchmarkLoader().load()


def fetcher(answers: Dict[str, JsonValue], files: Optional[Dict[str, Path]] = None) -> ReferenceFetcher:
    fake: ReferenceFetcher = FakeFetcher(answers, files)  # type: ignore[assignment]
    return fake


async def test_azure_keeps_the_linux_on_demand_price_of_each_machine_asked(config: BenchmarkConfig) -> None:
    source = config.sources[BenchmarkSource.AZURE_RETAIL]
    fake = FakeFetcher({source.urls["prices"]: AZURE_PAGE})

    reader = AzureRetailSource(fake)  # type: ignore[arg-type]
    (price,) = await reader.references(source, [("Standard_D2s_v3", "eastus")], None)

    assert (price.item, price.region, price.price, price.currency) == (
        "Standard_D2s_v3",
        "eastus",
        Decimal("0.096"),
        "USD",
    )
    assert price.unit is PriceUnit.HOUR
    assert price.effective is not None
    assert price.effective.year == 2017
    assert "armSkuName eq 'Standard_D2s_v3' and armRegionName eq 'eastus'" in str(fake.asked[0]["parameters"])


async def test_azure_without_an_items_list_fails(config: BenchmarkConfig) -> None:
    source = config.sources[BenchmarkSource.AZURE_RETAIL]

    with pytest.raises(BenchmarkSourceError, match="Items"):
        await AzureRetailSource(fetcher({source.urls["prices"]: {"error": "x"}})).references(
            source, [("Standard_D2s_v3", "eastus")], None
        )


async def test_aws_reads_one_shared_linux_on_demand_price_per_instance(config: BenchmarkConfig, tmp_path: Path) -> None:
    source = config.sources[BenchmarkSource.AWS_PRICE_LIST]
    files = {}
    for region in source.regions:
        path = tmp_path / f"{region}.csv"
        path.write_text(AWS_CSV, encoding="utf-8")
        files[source.urls["region"].format(region=region)] = path

    prices = await AwsPriceListSource(fetcher({}, files)).references(source, [], None)

    assert [(price.item, price.region, price.price) for price in prices] == [
        ("m5.large", region, Decimal("0.0960000000")) for region in source.regions
    ]


async def test_aws_without_a_header_row_fails(config: BenchmarkConfig, tmp_path: Path) -> None:
    source = config.sources[BenchmarkSource.AWS_PRICE_LIST]
    path = tmp_path / "empty.csv"
    path.write_text('"FormatVersion","v1.0"\n', encoding="utf-8")
    files = {source.urls["region"].format(region=region): path for region in source.regions}

    with pytest.raises(BenchmarkSourceError, match="header"):
        await AwsPriceListSource(fetcher({}, files)).references(source, [], None)


async def test_the_eu_index_reads_the_crawled_providers_at_its_rate(config: BenchmarkConfig) -> None:
    source = config.sources[BenchmarkSource.EU_PRICE_INDEX]

    prices = await EuPriceIndexSource(fetcher({source.urls["index"]: EU_INDEX})).references(source, [], None)

    found = {(price.provider, price.item, price.region) for price in prices}
    assert found == {
        (CloudProvider.AWS, "m6a.large", "eu-central-1"),
        (CloudProvider.AZURE, "Standard_DS1_v2", "germanywestcentral"),
        (CloudProvider.OVH, "b3-8", "global"),
        (CloudProvider.GCP, "e2-standard-2", "europe-west3"),
    }, "Hetzner is not crawled, OVHcloud is stored as global, GPU machines are left out, a sizeless one is kept"
    azure = next(price for price in prices if price.provider is CloudProvider.AZURE)
    assert (azure.vcpu, azure.memory_gib) == (None, None)
    assert {(price.unit, price.currency, price.usd_per_unit) for price in prices} == {
        (PriceUnit.MONTH, "EUR", Decimal("1.1133"))
    }


async def test_vantage_maps_the_azure_regions_and_leaves_out_gpu_machines(config: BenchmarkConfig) -> None:
    source = config.sources[BenchmarkSource.VANTAGE]
    answers: Dict[str, JsonValue] = {source.urls["azure"]: VANTAGE_AZURE, source.urls["gcp"]: VANTAGE_GCP}

    prices = await VantageSource(fetcher(answers)).references(source, [], None)

    assert {(price.item, price.region, price.price) for price in prices} == {
        ("d2adsv5", "germanywestcentral", Decimal("0.125")),
        ("d2adsv5", "eastus", Decimal("0.103")),
        ("e2-standard-2", "europe-west3", Decimal("0.0863356")),
    }, "the display names give the stored regions, us-central1 has no price and the A2 machine has a GPU"
    gcp = next(price for price in prices if price.provider is CloudProvider.GCP)
    assert (gcp.vcpu, gcp.memory_gib) == (Decimal(2), Decimal(8))


async def test_google_reads_the_on_demand_components_and_hides_its_key(config: BenchmarkConfig) -> None:
    source = config.sources[BenchmarkSource.GOOGLE_BILLING]
    fake = FakeFetcher({source.urls["skus"]: GOOGLE_PAGE})

    prices = await GoogleBillingSource(fake).references(source, [], "secret")  # type: ignore[arg-type]

    assert [(price.item, price.region, price.price) for price in prices] == [
        ("n2d-core", "europe-west3", Decimal("0.03094"))
    ]
    assert fake.asked[0]["hidden"] == ["key"]


async def test_the_keyed_sources_fail_without_a_key(config: BenchmarkConfig) -> None:
    with pytest.raises(BenchmarkSourceError, match="key"):
        await GoogleBillingSource(fetcher({})).references(config.sources[BenchmarkSource.GOOGLE_BILLING], [], None)
    with pytest.raises(BenchmarkSourceError, match="key"):
        await InfracostSource(fetcher({})).references(config.sources[BenchmarkSource.INFRACOST], [], "")


async def test_infracost_asks_each_instance_with_its_query(config: BenchmarkConfig) -> None:
    source = config.sources[BenchmarkSource.INFRACOST]
    answer: JsonValue = {"data": {"products": [{"prices": [{"USD": "0.096"}]}]}}
    fake = FakeFetcher({source.urls["graphql"]: answer})

    (price,) = await InfracostSource(fake).references(source, [("m5.large", "us-east-1")], "secret")  # type: ignore[arg-type]

    assert (price.item, price.region, price.price) == ("m5.large", "us-east-1", Decimal("0.096"))
    payload = json.loads(str(fake.asked[0]["payload"]))
    assert '"m5.large"' in payload["query"]
    assert '"us-east-1"' in payload["query"]
    assert "secret" not in str(fake.asked[0])
