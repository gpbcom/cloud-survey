from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.gcp.crawler import GoogleCloudPlatformCrawler
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> GoogleCloudPlatformCrawler:
    crawler = GoogleCloudPlatformCrawler()
    crawler.use_prices(CloudProvider.GCP, {}, 2.0)
    return crawler


@pytest.fixture
async def found(crawler: GoogleCloudPlatformCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    response = price_page(crawler.FREE_URL, "gcp-free-cloud-features.html", {crawler.FREE_META: True})
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


async def test_the_price_crawl_also_requests_the_free_features_page(crawler: GoogleCloudPlatformCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.url for request in requests] == [crawler.PRICES_URL, crawler.FREE_URL]
    assert requests[1].meta[crawler.FREE_META] is True


async def test_the_free_trial_credit_is_read(found: Dict[str, FreeTier]) -> None:
    credit = found["account/credit"]

    assert (credit.kind, credit.quantity, credit.currency, credit.duration_days) == (
        FreeTierKind.CREDIT,
        Decimal(300),
        "USD",
        90,
    )
    assert credit.source_kind is PriceSourceKind.DOCS


async def test_each_usage_limit_line_is_an_always_free_offer(found: Dict[str, FreeTier]) -> None:
    querying = found["bigquery/tib-of-querying-per-month"]
    assert querying.kind is FreeTierKind.ALWAYS_FREE
    assert querying.service == "BigQuery"
    assert (querying.quantity, querying.unit, querying.period) == (Decimal(1024), PriceUnit.GIB, "month")
    f1 = found["app-engine/hours-per-day-of-f-instances"]
    assert (f1.quantity, f1.unit, f1.period) == (Decimal(28), PriceUnit.HOUR, "day")
    disk = found["compute/gb-months-standard-persistent-disk"]
    assert (disk.quantity, disk.unit) == (Decimal(30), PriceUnit.GIB_MONTH)


async def test_a_nested_list_stays_in_its_limit_line(found: Dict[str, FreeTier]) -> None:
    compute = [key for key in found if key.startswith("compute/")]

    assert len(compute) == 3
    micro = found["compute/non-preemptible-e-micro-vm-instance-per-month-in-one-of-the-following-us-regions"]
    assert micro.conditions is not None
    assert "us-west1" in micro.conditions


async def test_a_product_with_one_limit_is_keyed_by_itself(found: Dict[str, FreeTier]) -> None:
    build = found["cloud-build"]

    assert (build.quantity, build.unit, build.period) == (Decimal(2500), PriceUnit.MINUTE, "month")


async def test_the_product_trials_last_their_days(found: Dict[str, FreeTier]) -> None:
    spanner = found["trial/try-spanner"]

    assert spanner.kind is FreeTierKind.TRIAL_DAYS
    assert spanner.service == "Spanner"
    assert (spanner.duration_days, spanner.quantity, spanner.unit) == (90, Decimal(10), PriceUnit.GIB)
    assert found["trial/try-looker"].quantity is None
    assert found["trial/try-cloud-sql"].duration_days == 30


async def test_the_page_is_recorded_as_one_source(
    crawler: GoogleCloudPlatformCrawler, found: Dict[str, FreeTier]
) -> None:
    source = crawler.price_reads[crawler.FREE_URL]

    assert source.status is PriceSourceStatus.FETCHED
    assert source.rows == len(found) == 18


async def test_a_page_without_limits_is_not_recorded(
    crawler: GoogleCloudPlatformCrawler, price_page: PricePage
) -> None:
    response = price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})

    results = [result async for result in crawler._parse_prices(response)]

    assert results == []
    assert crawler.FREE_URL not in crawler.price_reads
