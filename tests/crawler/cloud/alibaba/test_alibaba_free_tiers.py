from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.alibaba.crawler import AlibabaCloudCrawler
from crawler.cloud.base import PriceItem
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> AlibabaCloudCrawler:
    crawler = AlibabaCloudCrawler()
    crawler.use_prices(CloudProvider.ALIBABA, {}, 2.0)
    return crawler


async def read(crawler: AlibabaCloudCrawler, response: Response) -> Dict[str, FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
async def found(crawler: AlibabaCloudCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    return await read(crawler, price_page(crawler.FREE_URL, "alibaba-free.html", {crawler.FREE_META: True}))


async def test_the_price_crawl_also_requests_the_free_trial_page(crawler: AlibabaCloudCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert requests[-1].url == crawler.FREE_URL
    assert requests[-1].meta[crawler.FREE_META] is True


async def test_a_card_offering_credits_is_a_credit_of_its_product(found: Dict[str, FreeTier]) -> None:
    ecs = found["elastic-compute-service-ecs"]

    assert (ecs.kind, ecs.service, ecs.quantity, ecs.currency, ecs.duration_days) == (
        FreeTierKind.CREDIT,
        "Elastic Compute Service (ECS)",
        Decimal(90),
        "USD",
        90,
    )
    assert ecs.source_kind is PriceSourceKind.PAGE


async def test_a_limited_card_is_a_trial_of_its_months(found: Dict[str, FreeTier]) -> None:
    rds = found["apsaradb-rds-for-mysql-basic-edition"]

    assert (rds.kind, rds.duration_days, rds.period) == (FreeTierKind.TRIAL_MONTHS, 30, None)
    assert found["smart-studio"].kind is FreeTierKind.TRIAL_DAYS


async def test_an_always_free_card_is_tagged_or_says_so(found: Dict[str, FreeTier]) -> None:
    assert found["container-service-for-kubernetes-ack"].kind is FreeTierKind.ALWAYS_FREE
    assert found["edge-security-acceleration-entrance"].kind is FreeTierKind.ALWAYS_FREE


async def test_cards_are_read_once_and_hidden_ones_skipped(
    crawler: AlibabaCloudCrawler, found: Dict[str, FreeTier]
) -> None:
    assert not [offer for offer in found.values() if offer.service.startswith("Alibaba Cloud DevOps")]
    assert len(found) == 8
    source = crawler.price_reads[crawler.FREE_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, 8)


async def test_a_page_without_cards_is_not_recorded(crawler: AlibabaCloudCrawler, price_page: PricePage) -> None:
    assert await read(crawler, price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})) == {}
    assert crawler.FREE_URL not in crawler.price_reads
