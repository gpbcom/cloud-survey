from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.ibm.crawler import IBMCloudCrawler
from crawler.cloud.ibm.enums import IbmFreeTab
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


@pytest.fixture
def crawler() -> IBMCloudCrawler:
    crawler = IBMCloudCrawler()
    crawler.use_prices(CloudProvider.IBM, {}, 2.0)
    return crawler


async def read(crawler: IBMCloudCrawler, response: Response) -> Dict[str, FreeTier]:
    results: List[Union[PriceItem, Request]] = [result async for result in crawler._parse_prices(response)]
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
async def found(crawler: IBMCloudCrawler, price_page: PricePage) -> Dict[str, FreeTier]:
    return await read(crawler, price_page(crawler.FREE_URL, "ibm-cloud-free.html", {crawler.FREE_META: True}))


def test_the_tabs_read_are_named_by_their_labels() -> None:
    assert [tab.value for tab in IbmFreeTab] == ["Always-free", "Free trial"]


async def test_the_price_crawl_also_requests_the_free_tier_page(crawler: IBMCloudCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert requests[-1].url == crawler.FREE_URL
    assert requests[-1].meta[crawler.FREE_META] is True


async def test_an_always_free_card_is_an_always_free_offer(found: Dict[str, FreeTier]) -> None:
    speech = found["always-free/ibm-watson-speech-to-text"]

    assert speech.kind is FreeTierKind.ALWAYS_FREE
    assert speech.service == "IBM Watson® Speech to Text"
    assert (speech.quantity, speech.unit, speech.period) == (Decimal(500), PriceUnit.MINUTE, "month")
    assert speech.source_kind is PriceSourceKind.PAGE
    cloudant = found["always-free/ibm-cloudant"]
    assert (cloudant.quantity, cloudant.unit) == (Decimal(1), PriceUnit.GIB)


async def test_a_trial_card_lasts_the_days_it_states(found: Dict[str, FreeTier]) -> None:
    secrets = found["trial-days/ibm-cloud-secrets-manager"]
    assert (secrets.kind, secrets.duration_days, secrets.quantity) == (FreeTierKind.TRIAL_DAYS, 30, None)
    mongo = found["trial-days/ibm-cloud-hyper-protect-dbaas-for-mongodb"]
    assert (mongo.duration_days, mongo.quantity, mongo.unit) == (30, Decimal(2), PriceUnit.GIB)


async def test_the_featured_tab_is_not_read(found: Dict[str, FreeTier]) -> None:
    assert not [offer for offer in found.values() if offer.service == "IBM Cloud® Logs"]
    assert len([key for key in found if key.startswith("always-free/")]) == 17
    assert len([key for key in found if key.startswith("trial-days/")]) == 6


async def test_the_sign_up_credit_lasts_30_days(found: Dict[str, FreeTier]) -> None:
    credit = found["account/credit"]

    assert (credit.kind, credit.quantity, credit.currency, credit.duration_days) == (
        FreeTierKind.CREDIT,
        Decimal(200),
        "USD",
        30,
    )


async def test_the_page_is_one_source(crawler: IBMCloudCrawler, found: Dict[str, FreeTier]) -> None:
    source = crawler.price_reads[crawler.FREE_URL]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(found))


async def test_a_page_without_tabs_is_not_recorded(crawler: IBMCloudCrawler, price_page: PricePage) -> None:
    assert await read(crawler, price_page(crawler.FREE_URL, "aws-free.html", {crawler.FREE_META: True})) == {}
    assert crawler.FREE_URL not in crawler.price_reads
