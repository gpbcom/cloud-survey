from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.aws.crawler import AWSCrawler
from crawler.cloud.aws.enums import AwsSpotSource
from crawler.cloud.base import PriceItem
from models.cloud.enums import (
    CloudProvider,
    PriceModel,
    PriceSourceKind,
    PriceSourceStatus,
    PriceTerm,
    PriceUnit,
)
from models.cloud.prices.facts.service_price import ServicePrice

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]
SPECS_META: Dict[str, JsonValue] = {AWSCrawler.SPOT_META: AwsSpotSource.SPECS.value}
PRICES_META: Dict[str, JsonValue] = {AWSCrawler.SPOT_META: AwsSpotSource.PRICES.value}


async def read(crawler: AWSCrawler, response: Response) -> List[Union[PriceItem, Request]]:
    return [result async for result in crawler._parse_prices(response)]


async def requested(crawler: AWSCrawler) -> List[str]:
    return [request.url async for request in crawler._price_requests()]


def prices(results: List[Union[PriceItem, Request]]) -> Dict[str, ServicePrice]:
    return {
        item["model"].sku_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], ServicePrice)
    }


@pytest.fixture
def crawler(monkeypatch: pytest.MonkeyPatch) -> AWSCrawler:
    monkeypatch.delenv(AWSCrawler.PRICE_STEPS_VARIABLE, raising=False)
    crawler = AWSCrawler()
    crawler.use_prices(CloudProvider.AWS, {}, 2.0)
    return crawler


@pytest.fixture
async def spot(crawler: AWSCrawler, price_page: PricePage) -> Dict[str, ServicePrice]:
    await read(crawler, price_page(crawler.SPOT_SPECS_URL, "aws-spot-advisor.json", SPECS_META))
    return prices(await read(crawler, price_page(crawler.SPOT_PRICES_URL, "aws-spot.json", PRICES_META)))


async def test_a_normal_price_crawl_ends_with_the_spot_data(crawler: AWSCrawler) -> None:
    urls = await requested(crawler)

    assert urls[0] == crawler.OFFER_INDEX_URL
    assert urls[-1] == crawler.SPOT_SPECS_URL
    assert len(urls) == 4


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        ("spot", [AWSCrawler.SPOT_SPECS_URL]),
        (" Spot , price-list ", [AWSCrawler.OFFER_INDEX_URL, AWSCrawler.SPOT_SPECS_URL]),
        ("free-tiers", [AWSCrawler.FREE_TIER_SOURCE.split("?")[0], AWSCrawler.FREE_PAGE_URL]),
    ],
)
async def test_the_price_steps_variable_narrows_the_crawl(
    crawler: AWSCrawler, monkeypatch: pytest.MonkeyPatch, steps: str, expected: List[str]
) -> None:
    monkeypatch.setenv(AWSCrawler.PRICE_STEPS_VARIABLE, steps)

    urls = await requested(crawler)

    assert [url.split("?")[0] if url.startswith(AWSCrawler.API_URL) else url for url in urls] == expected


async def test_unknown_price_steps_crawl_every_step(crawler: AWSCrawler, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AWSCrawler.PRICE_STEPS_VARIABLE, "spots, everything")

    assert len(await requested(crawler)) == 4


async def test_the_advisor_data_leads_to_the_spot_price_feed(crawler: AWSCrawler, price_page: PricePage) -> None:
    results = await read(crawler, price_page(crawler.SPOT_SPECS_URL, "aws-spot-advisor.json", SPECS_META))

    assert [(request.url, request.meta) for request in results if isinstance(request, Request)] == [
        (crawler.SPOT_PRICES_URL, PRICES_META)
    ]
    assert crawler.spot_specs["m5.large"] == (Decimal(2), Decimal("8.0"))
    assert crawler.SPOT_SPECS_URL not in crawler.price_reads


async def test_a_spot_price_is_an_hourly_spot_price_of_its_instance(spot: Dict[str, ServicePrice]) -> None:
    linux, windows = spot["spot/us-east-1/m5.large/linux"], spot["spot/us-east-1/m5.large/mswin"]

    assert (linux.model, linux.term, linux.unit, linux.unit_raw, linux.unit_factor) == (
        PriceModel.SPOT,
        PriceTerm.NONE,
        PriceUnit.HOUR,
        "perhr",
        Decimal(1),
    )
    assert (linux.price, linux.currency, windows.price) == (Decimal("0.0358"), "USD", Decimal("0.1016"))
    assert (linux.os, windows.os) == ("Linux", "Windows")
    assert (linux.instance_type, linux.region, linux.vcpu, linux.memory_gib) == (
        "m5.large",
        "us-east-1",
        Decimal(2),
        Decimal(8),
    )
    assert (linux.service, linux.family) == ("Amazon Elastic Compute Cloud", "Compute Instance")
    assert linux.attributes == {"type": "generalCurrentGen", "valueColumns": "linux"}
    assert (linux.source_url, linux.source_kind) == (AWSCrawler.SPOT_PRICES_URL, PriceSourceKind.CALCULATOR)


async def test_a_price_the_region_does_not_offer_is_skipped(spot: Dict[str, ServicePrice]) -> None:
    assert "spot/us-east-1/m8g.medium/linux" in spot
    assert "spot/us-east-1/m8g.medium/mswin" not in spot
    assert set(spot) == {
        "spot/us-east-1/m5.large/linux",
        "spot/us-east-1/m5.large/mswin",
        "spot/us-east-1/m8g.medium/linux",
        "spot/us-east-1/a1.medium/linux",
        "spot/us-east-1/p6-b200.48xlarge/linux",
        "spot/us-west-2-lax-1/m5.large/linux",
        "spot/us-west-2-lax-1/m5.large/mswin",
    }


async def test_an_instance_the_advisor_does_not_list_has_no_size(spot: Dict[str, ServicePrice]) -> None:
    gpu = spot["spot/us-east-1/p6-b200.48xlarge/linux"]

    assert (gpu.vcpu, gpu.memory_gib, gpu.price) == (None, None, Decimal("68.9681"))


async def test_the_feed_is_recorded_once_read(crawler: AWSCrawler, spot: Dict[str, ServicePrice]) -> None:
    source = crawler.price_reads[crawler.SPOT_PRICES_URL]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(spot))


async def test_the_former_jsonp_feed_is_read_too(crawler: AWSCrawler, price_page: PricePage) -> None:
    found = prices(await read(crawler, price_page(crawler.SPOT_PRICES_URL, "aws-spot.js", PRICES_META)))

    assert set(found) == {
        "spot/us-east-1/a1.medium/linux",
        "spot/us-east-1/m5.large/linux",
        "spot/us-east-1/m5.large/mswin",
    }
    assert found["spot/us-east-1/m5.large/linux"].vcpu is None


async def test_a_failed_advisor_still_reads_the_spot_prices(crawler: AWSCrawler) -> None:
    failed = Response(
        url=crawler.SPOT_SPECS_URL,
        content=b"",
        status=503,
        reason="Service Unavailable",
        cookies={},
        headers={},
        request_headers={},
        meta=SPECS_META,
    )

    results = await read(crawler, failed)

    assert [request.url for request in results if isinstance(request, Request)] == [crawler.SPOT_PRICES_URL]
    assert crawler.SPOT_SPECS_URL not in crawler.price_failures


async def test_an_unreadable_advisor_still_reads_the_spot_prices(crawler: AWSCrawler, price_page: PricePage) -> None:
    results = await read(crawler, price_page(crawler.SPOT_SPECS_URL, "aws-spot.js", SPECS_META))

    assert [request.url for request in results if isinstance(request, Request)] == [crawler.SPOT_PRICES_URL]
    assert crawler.spot_specs == {}


async def test_a_malformed_spot_feed_fails(crawler: AWSCrawler, price_page: PricePage) -> None:
    results = await read(crawler, price_page(crawler.SPOT_PRICES_URL, "aws-spot-advisor.json", PRICES_META))

    assert prices(results) == {}
    assert crawler.SPOT_PRICES_URL in crawler.price_failures
    assert crawler.SPOT_PRICES_URL not in crawler.price_reads
