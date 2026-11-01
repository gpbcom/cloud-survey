from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.azure.crawler import AzureCrawler
from crawler.cloud.azure.enums import AzureFreePeriod, AzureFreeSource
from crawler.cloud.base import PriceItem
from crawler.exception import CatalogueFormatError
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


async def read(crawler: AzureCrawler, response: Response) -> Dict[str, FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
def crawler() -> AzureCrawler:
    crawler = AzureCrawler()
    crawler.use_prices(CloudProvider.AZURE, {}, 2.0)
    return crawler


@pytest.fixture
async def services(crawler: AzureCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    meta: Dict[str, JsonValue] = {crawler.FREE_META: AzureFreeSource.SERVICES.value}
    return await read(crawler, price_page(crawler.FREE_SERVICES_URL, "azure-free-services.json", meta))


def test_the_free_period_tags_are_the_card_filter_tags() -> None:
    assert AzureFreePeriod.ALWAYS_FREE == "azure_free_period:always_free"
    assert AzureFreePeriod.TWELVE_MONTHS == "azure_free_period:12_months_free"


async def test_the_price_crawl_also_requests_the_free_tier_sources(crawler: AzureCrawler) -> None:
    requests = [request async for request in crawler._price_requests() if crawler.FREE_META in request.meta]

    assert [(request.url, request.meta[crawler.FREE_META]) for request in requests] == [
        (crawler.FREE_SERVICES_URL, AzureFreeSource.SERVICES),
        (crawler.FREE_ACCOUNT_URL, AzureFreeSource.ACCOUNT),
    ]


async def test_each_card_is_one_offer_of_its_free_period(services: Dict[str, FreeTier]) -> None:
    functions = services["azure-functions/always-free"]
    assert functions.kind is FreeTierKind.ALWAYS_FREE
    assert functions.service == "Azure Functions"
    assert (functions.quantity, functions.unit, functions.period) == (Decimal(1_000_000), PriceUnit.REQUEST, "month")
    assert functions.source_kind is PriceSourceKind.PAGE
    blob = services["azure-blob-storage/trial-months"]
    assert blob.kind is FreeTierKind.TRIAL_MONTHS
    assert (blob.duration_days, blob.quantity, blob.unit) == (365, Decimal(5), PriceUnit.GIB)


async def test_a_service_free_both_ways_has_two_offers(services: Dict[str, FreeTier]) -> None:
    assert services["azure-cosmos-db/always-free"].quantity == Decimal(1000)
    assert services["azure-cosmos-db/trial-months"].quantity == Decimal(400)


async def test_an_amount_stated_otherwise_keeps_its_period(services: Dict[str, FreeTier]) -> None:
    assert services["app-service/always-free"].period == "day"
    assert services["batch/always-free"].quantity is None
    assert services["batch/always-free"].period is None


async def test_the_services_are_one_source(crawler: AzureCrawler, services: Dict[str, FreeTier]) -> None:
    source = crawler.price_reads[crawler.FREE_SERVICES_URL]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(services))
    assert len(services) == 9


async def test_the_free_account_page_states_the_credit(crawler: AzureCrawler, price_page: PricePage) -> None:
    meta: Dict[str, JsonValue] = {crawler.FREE_META: AzureFreeSource.ACCOUNT.value}
    found = await read(crawler, price_page(crawler.FREE_ACCOUNT_URL, "azure-free-account.html", meta))

    credit = found["account/credit"]
    assert (credit.kind, credit.quantity, credit.currency, credit.duration_days) == (
        FreeTierKind.CREDIT,
        Decimal(200),
        "USD",
        30,
    )
    assert crawler.price_reads[crawler.FREE_ACCOUNT_URL].rows == 1


async def test_a_page_without_credit_is_not_recorded(crawler: AzureCrawler, price_page: PricePage) -> None:
    meta: Dict[str, JsonValue] = {crawler.FREE_META: AzureFreeSource.ACCOUNT.value}

    assert await read(crawler, price_page(crawler.FREE_ACCOUNT_URL, "aws-free.html", meta)) == {}
    assert crawler.FREE_ACCOUNT_URL not in crawler.price_reads


async def test_services_which_are_not_a_list_fail(crawler: AzureCrawler, price_page: PricePage) -> None:
    response = price_page(crawler.FREE_SERVICES_URL, "azure-prices-page-1.json", {})

    with pytest.raises(CatalogueFormatError):
        [offer for offer in crawler._free_services(response)]
