from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.gcore.crawler import GcoreCrawler
from crawler.cloud.gcore.enums import GcoreTrialAvailability
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> GcoreCrawler:
    crawler = GcoreCrawler()
    crawler.use_prices(CloudProvider.GCORE, {}, 2.0)
    return crawler


async def read(crawler: GcoreCrawler, response: Response) -> Dict[str, FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
async def found(crawler: GcoreCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    return await read(crawler, price_page(crawler.FREE_URL, "gcore-trial-conditions.html", {crawler.FREE_META: True}))


def test_the_trial_column_value_is_the_table_text() -> None:
    assert GcoreTrialAvailability.AVAILABLE == "Available"


async def test_a_trial_lasts_its_days_within_its_amount(found: Dict[str, FreeTier]) -> None:
    cdn = found["cdn-start-pro"]

    assert (cdn.kind, cdn.duration_days, cdn.quantity, cdn.unit) == (
        FreeTierKind.TRIAL_DAYS,
        14,
        Decimal(300),
        PriceUnit.GIB,
    )
    assert cdn.source_kind is PriceSourceKind.DOCS
    assert (found["web-application-and-api-protection-waap"].duration_days, found["managed-dns-pro"].quantity) == (
        30,
        None,
    )


async def test_a_free_plan_is_always_free(found: Dict[str, FreeTier]) -> None:
    cdn = found["cdn-free"]

    assert (cdn.kind, cdn.quantity, cdn.unit) == (FreeTierKind.ALWAYS_FREE, Decimal(1024), PriceUnit.GIB)
    assert found["managed-dns-free"].kind is FreeTierKind.ALWAYS_FREE


async def test_rows_without_trial_nor_free_plan_are_skipped(crawler: GcoreCrawler, found: Dict[str, FreeTier]) -> None:
    assert "cdn-payg" not in found
    assert "object-storage" not in found
    source = crawler.price_reads[crawler.FREE_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(found))
    assert len(found) == 6


async def test_a_page_without_table_is_not_recorded(crawler: GcoreCrawler, price_page: PricePage) -> None:
    assert await read(crawler, price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})) == {}
    assert crawler.FREE_URL not in crawler.price_reads
