from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.infomaniak.crawler import InfomaniakCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> InfomaniakCrawler:
    crawler = InfomaniakCrawler()
    crawler.use_prices(CloudProvider.INFOMANIAK, {}, 2.0)
    return crawler


async def read(crawler: InfomaniakCrawler, response: Response) -> List[FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return [item["model"] for item in results if isinstance(item, dict) and isinstance(item["model"], FreeTier)]


async def test_the_price_crawl_also_requests_the_public_cloud_page_data(crawler: InfomaniakCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.url for request in requests] == [crawler.PRICES_URL, crawler.FREE_URL]
    assert requests[1].meta[crawler.FREE_META] is True


async def test_the_sign_up_credit_lasts_three_months(crawler: InfomaniakCrawler, price_page: PricePage) -> None:
    [credit] = await read(
        crawler,
        price_page(crawler.FREE_URL, "infomaniak-public-cloud-page-data.json", {crawler.FREE_META: True}),
    )

    assert (credit.free_key, credit.kind, credit.quantity, credit.currency, credit.duration_days) == (
        "account/credit",
        FreeTierKind.CREDIT,
        Decimal(300),
        "CHF",
        90,
    )
    assert credit.source_kind is PriceSourceKind.PAGE
    source = crawler.price_reads[crawler.FREE_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, 1)


async def test_page_data_without_credit_is_not_recorded(crawler: InfomaniakCrawler, price_page: PricePage) -> None:
    response = price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})

    assert await read(crawler, response) == []
    assert crawler.FREE_URL not in crawler.price_reads
