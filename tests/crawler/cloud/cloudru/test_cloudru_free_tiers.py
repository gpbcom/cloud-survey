from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.cloudru.crawler import CloudRuCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> CloudRuCrawler:
    crawler = CloudRuCrawler()
    crawler.use_prices(CloudProvider.CLOUD_RU, {}, 2.0)
    return crawler


async def read(crawler: CloudRuCrawler, response: Response) -> Dict[str, FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
async def found(crawler: CloudRuCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    return await read(crawler, price_page(crawler.FREE_URL, "cloudru-free-tier-rules.html", {crawler.FREE_META: True}))


async def test_the_price_crawl_also_requests_the_free_tier_rules(crawler: CloudRuCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.url for request in requests] == [crawler.TARIFFS_URL, crawler.FREE_URL]
    assert requests[1].meta[crawler.FREE_META] is True


async def test_each_quota_of_the_standard_package_is_an_offer(found: Dict[str, FreeTier]) -> None:
    storage = [offer for offer in found.values() if offer.service == "Evolution Object Storage"]

    assert len(storage) == 4
    assert {(offer.quantity, offer.unit) for offer in storage} >= {
        (Decimal(15), PriceUnit.GIB),
        (Decimal(1_000_000), PriceUnit.REQUEST),
        (Decimal(10240), PriceUnit.GIB),
    }
    assert {offer.kind for offer in found.values()} == {FreeTierKind.ALWAYS_FREE}
    assert {offer.source_kind for offer in found.values()} == {PriceSourceKind.DOCUMENT}


async def test_a_quota_renews_monthly_when_its_service_says_so(found: Dict[str, FreeTier]) -> None:
    [containers] = [offer for offer in found.values() if offer.service == "Evolution Container Apps"]
    [router] = [offer for offer in found.values() if offer.service == "Evolution Magic Router"]

    assert (containers.quantity, containers.unit, containers.period) == (Decimal(25), PriceUnit.VCPU_HOUR, "month")
    assert (router.quantity, router.period) == (Decimal(3), None)


async def test_a_quota_in_millions_is_scaled(found: Dict[str, FreeTier]) -> None:
    dns = [offer for offer in found.values() if offer.service == "Evolution DNS"]

    assert [(offer.quantity, offer.unit) for offer in dns] == [(Decimal(1_000_000), PriceUnit.REQUEST)] * 2


async def test_the_partner_package_is_left_out(crawler: CloudRuCrawler, found: Dict[str, FreeTier]) -> None:
    assert len(found) == 9
    source = crawler.price_reads[crawler.FREE_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, 9)


async def test_rules_without_quota_are_not_recorded(crawler: CloudRuCrawler, price_page: PricePage) -> None:
    assert await read(crawler, price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})) == {}
    assert crawler.FREE_URL not in crawler.price_reads


async def test_the_quotas_are_read_when_each_paragraph_is_wrapped_in_its_own_block(
    crawler: CloudRuCrawler, price_page: PricePage
) -> None:
    found = await read(
        crawler, price_page(crawler.FREE_URL, "cloudru-free-tier-rules-reveal.html", {crawler.FREE_META: True})
    )

    assert len(found) == 9
    assert {offer.service for offer in found.values()} >= {"Evolution Container Apps", "Evolution Object Storage"}
