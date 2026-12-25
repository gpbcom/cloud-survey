from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.civo.crawler import CivoCrawler
from models.cloud.enums import (
    CloudProvider,
    FreeTierKind,
    PriceModel,
    PriceSourceKind,
    PriceSourceStatus,
    PriceTerm,
    PriceUnit,
)
from models.cloud.prices.facts.free_tier import FreeTier
from models.cloud.prices.facts.service_price import ServicePrice

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]
L40S = "nvidia-l40s-48gb/Small 1 x NVIDIA L40S - 48GB | 96 GB | 12 | 200GB NVMe | FREE"
FORMER = "civo-pricing.html"
CURRENT = "civo-pricing-flight.html"


@pytest.fixture
def crawler() -> CivoCrawler:
    crawler = CivoCrawler()
    crawler.use_prices(CloudProvider.CIVO, {}, 2.0)
    return crawler


@pytest.fixture(params=[FORMER, CURRENT], ids=["former-tables", "current-pricing-data"])
def page(request: pytest.FixtureRequest) -> str:
    """The recorded pricing page: the former HTML tables, or the current page and its Next.js pricing data."""
    return str(request.param)


@pytest.fixture
async def results(crawler: CivoCrawler, price_page: PricePage, page: str) -> List[Union[PriceItem, Request]]:
    response = price_page(crawler.PRICING_URL, page, {})
    return [result async for result in crawler._parse_prices(response)]


@pytest.fixture
def found(results: List[Union[PriceItem, Request]]) -> Dict[str, ServicePrice]:
    return {
        item["model"].sku_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], ServicePrice)
    }


async def test_the_page_is_recorded(crawler: CivoCrawler, found: Dict[str, ServicePrice]) -> None:
    source = crawler.price_reads[crawler.PRICING_URL]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(found) + 1)
    assert {price.source_kind for price in found.values()} == {PriceSourceKind.PAGE}


async def test_the_page_states_the_sign_up_credit(
    crawler: CivoCrawler, results: List[Union[PriceItem, Request]]
) -> None:
    [credit] = [item["model"] for item in results if isinstance(item, dict) and isinstance(item["model"], FreeTier)]
    assert (credit.free_key, credit.kind, credit.quantity, credit.currency) == (
        "account/credit",
        FreeTierKind.CREDIT,
        Decimal(250),
        "USD",
    )
    assert credit.duration_days is None
    assert credit.source_url == crawler.PRICING_URL


async def test_a_gpu_has_on_demand_and_commitment_prices(found: Dict[str, ServicePrice]) -> None:
    on_demand, yearly = found[f"{L40S}/hourly/on-demand"], found[f"{L40S}/hourly/12"]

    assert (on_demand.price, on_demand.unit, on_demand.model, on_demand.currency) == (
        Decimal("1.29"),
        PriceUnit.HOUR,
        PriceModel.ON_DEMAND,
        "USD",
    )
    assert (yearly.price, yearly.model, yearly.term) == (Decimal("1.09"), PriceModel.COMMITMENT, PriceTerm.ONE_YEAR)
    assert (on_demand.vcpu, on_demand.memory_gib, on_demand.storage_gib, on_demand.service) == (
        Decimal(12),
        Decimal(96),
        Decimal(200),
        "Nvidia Gpus",
    )
    assert found[f"{L40S}/monthly/on-demand"].price == Decimal("941.70")


async def test_a_storage_is_priced_per_gib(found: Dict[str, ServicePrice]) -> None:
    volume = next(price for price in found.values() if price.family == "volumes" and price.unit is PriceUnit.GIB_MONTH)

    assert (volume.price, volume.instance_type) == (Decimal("0.11"), None)


async def test_the_traffic_is_free(found: Dict[str, ServicePrice]) -> None:
    traffic = [price for price in found.values() if price.family == "data-transfer"]

    assert {(price.model, price.unit) for price in traffic} == {(PriceModel.FREE, PriceUnit.GIB)}
    assert len(traffic) == 2


@pytest.mark.parametrize("page", [FORMER])
async def test_an_unpriced_commitment_is_skipped(found: Dict[str, ServicePrice]) -> None:
    b200 = [key for key in found if key.startswith("nvidia-b200/")]

    assert not [key for key in b200 if key.endswith("/hourly/on-demand")]
    assert any(key.endswith("/hourly/24") for key in b200)


@pytest.mark.parametrize("page", [CURRENT])
async def test_the_current_page_gives_every_service_again(found: Dict[str, ServicePrice]) -> None:
    counts = Counter(price.service for price in found.values())

    assert counts == {
        "Nvidia Gpus": 224,
        "Databases": 72,
        "Compute Instances": 36,
        "Kubernetes": 30,
        "Object Store": 2,
        "Volumes": 2,
        "Load Balancers": 2,
        "Data Transfer": 2,
    }


@pytest.mark.parametrize("page", [CURRENT])
@pytest.mark.parametrize(
    ("key", "price", "unit", "term", "row"),
    [
        (
            "nvidia-a100-80gb/Medium 2 x NVIDIA A100 - 80GB | 192 GB | 24 | 400GB NVMe | FREE/monthly/36",
            "2029.40",
            PriceUnit.MONTH,
            PriceTerm.THREE_YEARS,
            None,
        ),
        (
            "nvidia-a100-80gb/Small 1 x NVIDIA A100 - 80GB | 96 GB | 12 | 200GB NVMe | FREE/hourly/12",
            "1.59",
            PriceUnit.HOUR,
            PriceTerm.ONE_YEAR,
            None,
        ),
        (
            "nvidia-h100-SXM/Small 1 x NVIDIA H100 - 80GB | 184 GB | 23 | 200GB NVMe | FREE/hourly/on-demand",
            "2.99",
            PriceUnit.HOUR,
            PriceTerm.NONE,
            None,
        ),
        (
            "kubernetes-cpu-nodes/Small | 16 GB | 8 cores | 60GB NVMe | FREE/monthly/on-demand",
            "139.05",
            PriceUnit.MONTH,
            PriceTerm.NONE,
            "Small | 16 GB | 8 cores | 60GB NVMe | FREE",
        ),
        (
            "small-databases/4 GB | 2 cores | 40GB NVMe | 2/hourly/on-demand",
            "0.14881",
            PriceUnit.HOUR,
            PriceTerm.NONE,
            "4 GB | 2 cores | 40GB NVMe | 2",
        ),
        ("object-store/Per 1 GB/monthly/on-demand", "0.01086", PriceUnit.GIB_MONTH, PriceTerm.NONE, "Per 1 GB"),
        ("data-transfer/Egress", "0", PriceUnit.GIB, PriceTerm.NONE, "Egress | Free"),
    ],
    ids=["gpu-monthly-commitment", "gpu-hourly-commitment", "gpu-on-demand", "node", "database", "storage", "free"],
)
async def test_the_current_page_keeps_the_former_keys(
    found: Dict[str, ServicePrice], key: str, price: str, unit: PriceUnit, term: PriceTerm, row: Optional[str]
) -> None:
    read = found[key]

    assert (read.price, read.unit, read.term) == (Decimal(price), unit, term)
    assert read.attributes == {"heading": "", "row": row or key.split("/")[1]}


@pytest.mark.parametrize("page", [CURRENT])
async def test_a_gpu_without_commitment_price_has_its_on_demand_prices(found: Dict[str, ServicePrice]) -> None:
    sxm = [key for key in found if key.startswith("nvidia-a100-80gb-sxm/")]

    assert len(sxm) == 8
    assert all(key.endswith(("/hourly/on-demand", "/monthly/on-demand")) for key in sxm)
