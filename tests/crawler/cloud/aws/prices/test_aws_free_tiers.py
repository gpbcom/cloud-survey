from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.aws.crawler import AWSCrawler
from crawler.cloud.aws.enums import AwsFreePlan, AwsFreeSource, AwsTagNamespace
from crawler.cloud.base import PriceItem
from crawler.exception import CatalogueFormatError
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]


async def read(crawler: AWSCrawler, response: Response) -> List[Union[PriceItem, Request]]:
    return [result async for result in crawler._parse_prices(response)]


def offers(results: List[Union[PriceItem, Request]]) -> Dict[str, FreeTier]:
    return {
        item["model"].free_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], FreeTier)
    }


@pytest.fixture
def crawler() -> AWSCrawler:
    crawler = AWSCrawler()
    crawler.use_prices(CloudProvider.AWS, {}, 2.0)
    return crawler


def page_meta(crawler: AWSCrawler, page: int) -> Dict[str, JsonValue]:
    return {crawler.FREE_META: AwsFreeSource.DIRECTORY.value, crawler.FREE_PAGE_META: page}


@pytest.fixture
async def directory(crawler: AWSCrawler, price_page: PricePage) -> List[Union[PriceItem, Request]]:
    first = await read(
        crawler, price_page(crawler._free_directory_url(0), "aws-free-tier-page-0.json", page_meta(crawler, 0))
    )
    second = await read(
        crawler, price_page(crawler._free_directory_url(1), "aws-free-tier-page-1.json", page_meta(crawler, 1))
    )
    return first + second


def test_the_free_tier_enums_are_the_directory_identifiers() -> None:
    assert AwsTagNamespace.FREE_TIER_PLAN == "GLOBAL#local-tags-free-tier-products-plan-type"
    assert AwsFreePlan.ALWAYS_FREE == "Always free"
    assert AwsFreePlan.SHORT_TERM_TRIAL == "Short-term trial"


async def test_the_price_crawl_also_requests_the_free_tier_sources(crawler: AWSCrawler) -> None:
    requests = [request async for request in crawler._price_requests()]

    assert [request.meta.get(crawler.FREE_META) for request in requests] == [
        None,
        AwsFreeSource.DIRECTORY,
        AwsFreeSource.PAGE,
        None,
    ]
    assert "acquisition-cards-interactive-free-tier-products-v2" in requests[1].url
    assert "page=0" in requests[1].url
    assert requests[2].url == crawler.FREE_PAGE_URL


async def test_the_first_directory_page_requests_the_following_ones(crawler: AWSCrawler, price_page: PricePage) -> None:
    results = await read(
        crawler, price_page(crawler._free_directory_url(0), "aws-free-tier-page-0.json", page_meta(crawler, 0))
    )

    requests = [result for result in results if isinstance(result, Request)]
    assert [request.meta[crawler.FREE_PAGE_META] for request in requests] == [1]
    assert crawler.FREE_TIER_SOURCE not in crawler.price_reads


async def test_the_directory_is_recorded_once_every_page_is_read(
    crawler: AWSCrawler, directory: List[Union[PriceItem, Request]]
) -> None:
    source = crawler.price_reads[crawler.FREE_TIER_SOURCE]

    assert source.status is PriceSourceStatus.FETCHED
    assert source.rows == len(offers(directory)) == 16


async def test_an_always_free_card_gives_one_offer_per_limit_line(
    directory: List[Union[PriceItem, Request]],
) -> None:
    found = offers(directory)

    requests = found["aws-lambda/free-requests-per-month"]
    assert requests.kind is FreeTierKind.ALWAYS_FREE
    assert requests.service == "AWS Lambda"
    assert (requests.quantity, requests.unit, requests.period) == (Decimal(1_000_000), PriceUnit.REQUEST, "month")
    assert requests.source_kind is PriceSourceKind.API
    compute = found["aws-lambda/up-to-gb-seconds-or-million-seconds-of-compute-time-per-month"]
    assert (compute.quantity, compute.unit) == (Decimal(400_000), PriceUnit.GIB_SECOND)
    storage = found["dynamodb/gb-of-storage"]
    assert (storage.quantity, storage.unit, storage.period) == (Decimal(25), PriceUnit.GIB, "month")


async def test_a_trial_lasts_the_months_or_days_its_card_says(directory: List[Union[PriceItem, Request]]) -> None:
    found = offers(directory)

    comprehend = found["amazon-comprehend/k-units-of-text-m-characters-for-each-api-per-month"]
    assert comprehend.kind is FreeTierKind.TRIAL_MONTHS
    assert comprehend.duration_days == 360
    assert comprehend.quantity == Decimal(50_000)
    macie = found["amazon-macie/days-of-free-automated-data-discovery"]
    assert macie.kind is FreeTierKind.TRIAL_DAYS
    assert macie.duration_days == 30
    device_farm = found["aws-device-farm"]
    assert device_farm.kind is FreeTierKind.TRIAL_DAYS
    assert (device_farm.quantity, device_farm.unit) == (Decimal(1000), PriceUnit.MINUTE)


async def test_a_card_without_limit_lines_is_one_offer(directory: List[Union[PriceItem, Request]]) -> None:
    found = offers(directory)

    assert found["aws-transform"].kind is FreeTierKind.ALWAYS_FREE
    assert found["aws-transform"].quantity is None
    assert found["amazon-open-search"].kind is FreeTierKind.ALWAYS_FREE
    assert found["amazon-open-search"].conditions == "Paid plan exclusive"


async def test_a_card_usable_with_the_credits_only_is_a_credit_offer(
    directory: List[Union[PriceItem, Request]],
) -> None:
    ec2 = offers(directory)["amazon-ec2/credits"]

    assert ec2.kind is FreeTierKind.CREDIT
    assert ec2.quantity is None
    assert ec2.conditions is not None
    assert "T3.micro" in ec2.conditions


async def test_the_free_tier_page_states_the_sign_up_credit(crawler: AWSCrawler, price_page: PricePage) -> None:
    results = await read(
        crawler, price_page(crawler.FREE_PAGE_URL, "aws-free.html", {crawler.FREE_META: AwsFreeSource.PAGE.value})
    )

    credit = offers(results)["account/credit"]
    assert (credit.kind, credit.quantity, credit.currency) == (FreeTierKind.CREDIT, Decimal(200), "USD")
    assert credit.duration_days == 180
    assert credit.service == "account"
    assert credit.source_kind is PriceSourceKind.PAGE
    assert crawler.price_reads[crawler.FREE_PAGE_URL].rows == 1


async def test_a_directory_page_without_entries_fails(crawler: AWSCrawler, price_page: PricePage) -> None:
    response = price_page(crawler._free_directory_url(0), "aws-offer-index.json", page_meta(crawler, 0))

    with pytest.raises(CatalogueFormatError):
        [fact for fact in crawler._free_directory(response)]
