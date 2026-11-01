from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.yandex.crawler import YandexCloudCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> YandexCloudCrawler:
    crawler = YandexCloudCrawler()
    crawler.use_prices(CloudProvider.YANDEX_CLOUD, {}, 2.0)
    return crawler


@pytest.fixture
async def found(crawler: YandexCloudCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    response = price_page(crawler.FREE_URL, "yandex-serverless-free-tier.md", {crawler.FREE_META: True})
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


async def test_the_price_crawl_also_requests_the_free_tier_page(crawler: YandexCloudCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.url for request in requests] == [crawler.PRICES_URL, crawler.FREE_URL]
    assert requests[1].meta[crawler.FREE_META] is True


async def test_a_section_with_one_statement_is_keyed_by_its_anchor(found: Dict[str, FreeTier]) -> None:
    gateway = found["api-gw"]

    assert gateway.kind is FreeTierKind.ALWAYS_FREE
    assert gateway.service == "Yandex API Gateway"
    assert (gateway.quantity, gateway.unit, gateway.period) == (Decimal(100_000), PriceUnit.REQUEST, "month")
    assert gateway.source_kind is PriceSourceKind.DOCS


async def test_each_list_item_is_an_offer_renewed_every_month(found: Dict[str, FreeTier]) -> None:
    storage = found["objstorage/first-gb-of-storage-per-month"]
    assert (storage.quantity, storage.unit, storage.period) == (Decimal(1), PriceUnit.GIB, "month")
    execution = found["sf/gb-hour-of-function-execution"]
    assert (execution.quantity, execution.unit, execution.period) == (Decimal(10), PriceUnit.GIB_HOUR, "month")
    traffic = found["vpc/first-gb-of-outgoing-traffic"]
    assert traffic.quantity == Decimal(100)


async def test_the_description_boilerplate_and_examples_are_left_out(found: Dict[str, FreeTier]) -> None:
    conditions = [offer.conditions or "" for offer in found.values()]

    assert not [text for text in conditions if text.startswith(("After you spend", "The unused balance", "["))]
    assert not [key for key in found if key.startswith(("examples", "function-example"))]
    assert "dataproc" in found


async def test_a_sentence_introducing_a_list_with_an_amount_is_kept(found: Dict[str, FreeTier]) -> None:
    [streams] = [offer for key, offer in found.items() if key.startswith("yds/you-get-the-first-hours")]

    assert (streams.quantity, streams.unit) == (Decimal(744), PriceUnit.HOUR)


async def test_the_page_is_one_source(crawler: YandexCloudCrawler, found: Dict[str, FreeTier]) -> None:
    source = crawler.price_reads[crawler.FREE_URL]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(found))
    assert len(found) == 46


async def test_a_page_without_sections_is_not_recorded(crawler: YandexCloudCrawler, price_page: PricePage) -> None:
    response = price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})

    assert [result async for result in crawler._parse_prices(response)] == []
    assert crawler.FREE_URL not in crawler.price_reads
