from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.vkcloud.crawler import VKCloudCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> VKCloudCrawler:
    crawler = VKCloudCrawler()
    crawler.use_prices(CloudProvider.VK_CLOUD, {}, 2.0)
    return crawler


async def read(crawler: VKCloudCrawler, response: Response) -> List[FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return [item["model"] for item in results if isinstance(item, dict) and isinstance(item["model"], FreeTier)]


async def test_the_price_crawl_also_requests_the_bonus_page(crawler: VKCloudCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.url for request in requests] == [crawler.PRICELIST_URL, crawler.FREE_BONUS_URL]
    assert requests[1].meta[crawler.FREE_META] is True


async def test_the_welcome_bonus_is_a_credit_of_60_days(crawler: VKCloudCrawler, price_page: PricePage) -> None:
    [bonus] = await read(crawler, price_page(crawler.FREE_BONUS_URL, "vkcloud-bonus.html", {crawler.FREE_META: True}))

    assert (bonus.free_key, bonus.kind, bonus.quantity, bonus.currency, bonus.duration_days) == (
        "account/credit",
        FreeTierKind.CREDIT,
        Decimal(5000),
        "RUB",
        60,
    )
    assert bonus.conditions is not None
    assert "12 000" in bonus.conditions
    assert bonus.source_kind is PriceSourceKind.PAGE
    source = crawler.price_reads[crawler.FREE_BONUS_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, 1)


async def test_a_page_without_bonus_is_not_recorded(crawler: VKCloudCrawler, price_page: PricePage) -> None:
    assert await read(crawler, price_page(crawler.FREE_BONUS_URL, "aws-free.html", {crawler.FREE_META: True})) == []
    assert crawler.FREE_BONUS_URL not in crawler.price_reads
