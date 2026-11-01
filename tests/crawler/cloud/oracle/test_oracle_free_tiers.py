from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.oracle.crawler import OracleCloudCrawler
from crawler.cloud.oracle.enums import OracleFreeSource
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


async def read(crawler: OracleCloudCrawler, response: Response) -> Dict[str, FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
def crawler() -> OracleCloudCrawler:
    crawler = OracleCloudCrawler()
    crawler.use_prices(CloudProvider.ORACLE, {}, 2.0)
    return crawler


@pytest.fixture
async def resources(crawler: OracleCloudCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    meta: Dict[str, JsonValue] = {crawler.FREE_META: OracleFreeSource.ALWAYS_FREE.value}
    return await read(crawler, price_page(crawler.FREE_RESOURCES_URL, "oracle-always-free.html", meta))


async def test_the_price_crawl_also_requests_the_free_tier_pages(crawler: OracleCloudCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.url for request in requests] == [
        crawler.PRICES_URL,
        crawler.FREE_RESOURCES_URL,
        crawler.FREE_TRIAL_URL,
    ]
    assert requests[1].meta[crawler.FREE_META] == OracleFreeSource.ALWAYS_FREE


async def test_each_granting_paragraph_is_an_always_free_offer(resources: Dict[str, FreeTier]) -> None:
    ampere = resources["compute/oci-ampere-a-compute-instances-arm-processor"]
    assert ampere.kind is FreeTierKind.ALWAYS_FREE
    assert ampere.service == "Compute"
    assert (ampere.quantity, ampere.unit, ampere.period) == (Decimal(1500), PriceUnit.VCPU_HOUR, "month")
    assert ampere.region_scope == "home region"
    assert ampere.source_kind is PriceSourceKind.DOCS
    transfer = resources[
        "outbound-data-transfer/as-part-of-your-always-free-resources-you-get-tb-per-month-of-outbound-data"
    ]
    assert (transfer.quantity, transfer.unit, transfer.period) == (Decimal(10240), PriceUnit.GIB, "month")


async def test_a_database_offer_is_filed_under_the_name_before_its_colon(resources: Dict[str, FreeTier]) -> None:
    nosql = resources["database/oracle-nosql-database"]

    assert nosql.service == "Oracle NoSQL Database"
    assert (nosql.quantity, nosql.period) == (Decimal(133_000_000), "month")


async def test_a_word_after_a_number_is_not_always_a_unit(resources: Dict[str, FreeTier]) -> None:
    [groups] = [offer for key, offer in resources.items() if key.startswith("cluster-placement-groups/")]

    assert (groups.quantity, groups.unit) == (Decimal(10), None)


async def test_the_page_is_one_source(crawler: OracleCloudCrawler, resources: Dict[str, FreeTier]) -> None:
    source = crawler.price_reads[crawler.FREE_RESOURCES_URL]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(resources))
    assert len(resources) == 22


async def test_the_free_tier_page_states_the_free_trial_credit(
    crawler: OracleCloudCrawler, price_page: PricePage
) -> None:
    meta: Dict[str, JsonValue] = {crawler.FREE_META: OracleFreeSource.FREE_TIER.value}
    found = await read(crawler, price_page(crawler.FREE_TRIAL_URL, "oracle-free-tier.html", meta))

    credit = found["account/credit"]
    assert (credit.kind, credit.quantity, credit.currency, credit.duration_days) == (
        FreeTierKind.CREDIT,
        Decimal(300),
        "USD",
        30,
    )


async def test_a_page_granting_nothing_is_not_recorded(crawler: OracleCloudCrawler, price_page: PricePage) -> None:
    meta: Dict[str, JsonValue] = {crawler.FREE_META: OracleFreeSource.ALWAYS_FREE.value}

    assert await read(crawler, price_page(crawler.FREE_RESOURCES_URL, "oracle-free-tier.html", meta)) == {}
    assert crawler.FREE_RESOURCES_URL not in crawler.price_reads
