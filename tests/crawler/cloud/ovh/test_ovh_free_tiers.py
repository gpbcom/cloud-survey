from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.ovh.crawler import OVHcloudCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> OVHcloudCrawler:
    crawler = OVHcloudCrawler()
    crawler.use_prices(CloudProvider.OVH, {}, 2.0)
    return crawler


async def read(crawler: OVHcloudCrawler, response: Response) -> List[FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return [item["model"] for item in results if isinstance(item, dict) and isinstance(item["model"], FreeTier)]


async def test_the_price_crawl_also_requests_the_free_trial_page(crawler: OVHcloudCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert requests[-1].url == crawler.FREE_TRIAL_URL
    assert requests[-1].meta[crawler.FREE_META] is True
    assert len(requests) == len(crawler.PRICE_CATALOGS) + 1


async def test_the_free_trial_is_a_credit_of_one_month(crawler: OVHcloudCrawler, price_page: PricePage) -> None:
    [credit] = await read(
        crawler,
        price_page(crawler.FREE_TRIAL_URL, "ovhcloud-public-cloud-free-trial.html", {crawler.FREE_META: True}),
    )

    assert (credit.free_key, credit.service, credit.kind) == ("account/credit", "Public Cloud", FreeTierKind.CREDIT)
    assert (credit.quantity, credit.currency, credit.duration_days) == (Decimal(200), "EUR", 30)
    assert credit.source_kind is PriceSourceKind.PAGE
    source = crawler.price_reads[crawler.FREE_TRIAL_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, 1)


async def test_a_page_without_credit_is_not_recorded(crawler: OVHcloudCrawler, price_page: PricePage) -> None:
    response = price_page(crawler.FREE_TRIAL_URL, "oracle-free-tier.html", {crawler.FREE_META: True})

    assert await read(crawler, response) == []
    assert crawler.FREE_TRIAL_URL not in crawler.price_reads
