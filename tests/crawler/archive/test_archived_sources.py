from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Dict, List, Set, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.archive.archived_sources.crawler import ArchivedSourceCrawler
from crawler.archive.archived_sources.enums import ArchivedSourceMeta
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from crawler.cloud.azure.crawler import AzureCrawler
from crawler.cloud.base import PriceItem
from crawler.cloud.ovh.crawler import OVHcloudCrawler
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.cloud.enums import CloudProvider, PriceFactKind, PriceSourceKind
from models.cloud.prices.facts.service_price import ServicePrice

FIXTURES = Path(__file__).parents[2] / "fixtures" / "prices"
SOURCE = AzureCrawler.PRICES_URL + "&%24filter=serviceFamily+eq+%27Compute%27+and+priceType+eq+%27Consumption%27"
NEXT = "https://prices.azure.com:443/api/retail/prices?api-version=2023-01-01-preview&$skip=1000"
OVH_CLOUD = "https://eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR"
CAPTURE = "https://web.archive.org/web/{timestamp}id_/{url}"
CONFIG = ArchiveConfig(request_delay_ms=500, source_window_days=31, source_free_parameters=["_", "$skip"])


def answer(url: str, body: bytes, meta: Dict[str, JsonValue], status: int = 200) -> Response:
    return Response(
        url=url, content=body, status=status, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
    )


def capture_meta(timestamp: str, original: str, service: str) -> Dict[str, JsonValue]:
    return {
        WaybackPriceMeta.STAGE: WaybackPriceMeta.CAPTURE.value,
        WaybackPriceMeta.TIMESTAMP: timestamp,
        WaybackPriceMeta.ORIGINAL: original,
        WaybackPriceMeta.SERVICE: service,
    }


def prices(items: List[Union[PriceItem, Request]]) -> List[ServicePrice]:
    return [item["model"] for item in items if isinstance(item, dict) and isinstance(item["model"], ServicePrice)]


def requests(items: List[Union[PriceItem, Request]]) -> List[Request]:
    return [item for item in items if isinstance(item, Request)]


async def live_keys(crawler: Union[AzureCrawler, OVHcloudCrawler], pages: List[Response]) -> Set[str]:
    _ = [request async for request in crawler._price_requests()]
    found: List[ServicePrice] = []
    for page in pages:
        found.extend(prices([item async for item in crawler._parse_prices(page)]))
    return {fact.sku_key for fact in found}


def azure_live() -> AzureCrawler:
    crawler = AzureCrawler()
    crawler.use_prices(CloudProvider.AZURE, {}, 2.0)
    return crawler


def ovh_live() -> OVHcloudCrawler:
    crawler = OVHcloudCrawler()
    crawler.use_prices(CloudProvider.OVH, {}, 2.0)
    return crawler


@pytest.fixture
async def azure() -> ArchivedSourceCrawler:
    target = ArchiveTarget(url="prices.azure.com/api/retail/prices", match="prefix", kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.AZURE, [target], CONFIG, azure_live())
    _ = [request async for request in crawler.start_requests()]
    return crawler


async def test_a_paginated_capture_is_replayed_whole_with_the_live_keys(azure: ArchivedSourceCrawler) -> None:
    first_url = CAPTURE.format(timestamp="20240301000000", url=SOURCE)
    page_one = (FIXTURES / "azure-prices-page-1.json").read_bytes()
    page_two = (FIXTURES / "azure-prices-page-2.json").read_bytes()
    first = [
        item
        async for item in azure._read_capture(
            answer(first_url, page_one, capture_meta("20240301000000", SOURCE, SOURCE.removeprefix("https://")))
        )
    ]

    (follow,) = requests(first)
    assert prices(first)
    assert azure.price_reads.get(first_url) is None
    assert follow.url == CAPTURE.format(timestamp="20240301000000", url=NEXT)
    assert follow.priority > azure.PRIMARY_PRIORITY
    follow_url = CAPTURE.format(timestamp="20240310000000", url=NEXT)
    found = prices(first) + prices(
        [item async for item in azure._read_follow_up(answer(follow_url, page_two, dict(follow.meta)))]
    )

    expected = await live_keys(
        azure_live(),
        [
            answer(SOURCE, page_one, {AzureCrawler.PRICE_SOURCE: SOURCE}),
            answer(NEXT, page_two, {AzureCrawler.PRICE_SOURCE: SOURCE}),
        ],
    )
    assert len(expected) > 5
    assert {fact.sku_key for fact in found} == expected
    assert {(fact.source_kind, fact.source_url, fact.captured) for fact in found} == {
        (PriceSourceKind.ARCHIVED_SOURCE, first_url, date(2024, 3, 1))
    }
    assert azure.complete == 1
    assert azure.whole == set()
    assert azure.price_reads[first_url].rows == len(found)
    assert azure.snapshots[first_url] == (SOURCE.removeprefix("https://"), "2024-03-01")


async def test_a_page_captured_too_far_from_its_capture_leaves_it_incomplete(azure: ArchivedSourceCrawler) -> None:
    first_url = CAPTURE.format(timestamp="20240301000000", url=SOURCE)
    page_one = (FIXTURES / "azure-prices-page-1.json").read_bytes()
    first = [
        item
        async for item in azure._read_capture(
            answer(first_url, page_one, capture_meta("20240301000000", SOURCE, "prices.azure.com/api/retail/prices"))
        )
    ]
    (follow,) = requests(first)

    late = CAPTURE.format(timestamp="20240901000000", url=NEXT)
    found = prices(first) + prices(
        [item async for item in azure._read_follow_up(answer(late, b"{}", dict(follow.meta)))]
    )

    assert found
    assert azure.complete == 0
    assert first_url in azure.price_reads


async def test_an_exact_capture_of_the_live_request_is_merged_whole_with_the_live_keys() -> None:
    target = ArchiveTarget(url=OVH_CLOUD.removeprefix("https://"), kind="source", whole=True)
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], CONFIG, ovh_live())
    _ = [request async for request in crawler.start_requests()]
    body = (FIXTURES / "ovhcloud-cloud.json").read_bytes()
    url = CAPTURE.format(timestamp="20230115000000", url=OVH_CLOUD)

    items = [
        item
        async for item in crawler._read_capture(
            answer(url, body, capture_meta("20230115000000", OVH_CLOUD, target.url))
        )
    ]

    expected = await live_keys(ovh_live(), [answer(OVH_CLOUD, body, {OVHcloudCrawler.PRICE_CATALOG: "cloud"})])
    assert len(expected) > 5
    assert {fact.sku_key for fact in prices(items)} == expected
    assert crawler.whole == {(target.url, "2023-01-15")}


async def test_a_prefix_replays_only_the_urls_copying_a_live_request() -> None:
    target = ArchiveTarget(url="eu.api.ovh.com/1.0/order/catalog/public/", match="prefix", kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], CONFIG, ovh_live())
    (listing,) = [request async for request in crawler.start_requests()]
    rows = [
        ["urlkey", "timestamp", "original"],
        ["a", "20200101000000", OVH_CLOUD],
        ["b", "20200101000000", "https://eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=GB"],
        ["c", "20200101000000", OVH_CLOUD + "&_=1577836800"],
        ["d", "20200101000000", "https://eu.api.ovh.com/1.0/order/catalog/public/vps?ovhSubsidiary=FR"],
        ["e", "20200101000000", "https://eu.api.ovh.com/1.0/order/catalog/formatted/cloud?ovhSubsidiary=FR"],
    ]

    listed = [
        item
        async for item in crawler.parse(answer(listing.url, json.dumps(rows).encode(), dict(listing.meta)))
        if isinstance(item, Request)
    ]

    assert [request.meta[WaybackPriceMeta.SERVICE] for request in listed] == [
        OVH_CLOUD.removeprefix("https://"),
        OVH_CLOUD.removeprefix("https://") + "&_=1577836800",
        "eu.api.ovh.com/1.0/order/catalog/public/vps?ovhSubsidiary=FR",
    ]


async def test_the_captures_already_read_are_not_asked_again() -> None:
    target = ArchiveTarget(url=OVH_CLOUD.removeprefix("https://"), kind="source")
    done = {CAPTURE.format(timestamp="20230115000000", url=OVH_CLOUD): 120}
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], CONFIG, ovh_live(), done)
    (index,) = [request async for request in crawler.start_requests()]
    rows = [["timestamp", "original"], ["20230115000000", OVH_CLOUD], ["20230301000000", OVH_CLOUD]]

    asked = [
        item
        async for item in crawler.parse(answer(index.url, json.dumps(rows).encode(), dict(index.meta)))
        if isinstance(item, Request)
    ]

    assert [request.url for request in asked] == [CAPTURE.format(timestamp="20230301000000", url=OVH_CLOUD)]


async def test_a_page_asked_by_post_cannot_be_followed(azure: ArchivedSourceCrawler) -> None:
    post = Request("https://cloud.baidu.com/api/calculator/bccFlavor", method="POST", json={"region": "bj"})
    get = Request(NEXT, meta={AzureCrawler.PRICE_SOURCE: SOURCE}, callback=azure_live()._parse_prices)

    assert azure._follow_request(post, "chain", "20240301000000") is None
    request = azure._follow_request(get, "chain", "20240301000000")
    assert request is not None
    assert request.meta[ArchivedSourceMeta.CALLBACK] == "_parse_prices"
    assert request.meta[ArchivedSourceMeta.LIVE_META] == {AzureCrawler.PRICE_SOURCE: SOURCE}


async def test_without_live_crawler_nothing_is_replayed() -> None:
    target = ArchiveTarget(url=OVH_CLOUD.removeprefix("https://"), kind="source")
    crawler = ArchivedSourceCrawler(CloudProvider.OVH, [target], CONFIG, None)
    _ = [request async for request in crawler.start_requests()]
    url = CAPTURE.format(timestamp="20230115000000", url=OVH_CLOUD)

    items = [
        item
        async for item in crawler._read_capture(
            answer(url, b"{}", capture_meta("20230115000000", OVH_CLOUD, target.url))
        )
    ]

    assert prices(items) == []
    assert crawler.price_reads[url].rows == 0


@pytest.mark.parametrize(
    ("url", "first"),
    [
        ("prices.azure.com/api/retail/prices", True),
        ("prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&%24skip=0", True),
        ("prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&%24skip=219000", False),
        ("api.example.com/prices?page=1", True),
        ("api.example.com/prices?page=2", False),
    ],
)
async def test_only_the_first_page_of_a_paged_source_starts_a_replay(
    azure: ArchivedSourceCrawler, url: str, first: bool
) -> None:
    config = azure.config.model_copy(update={"source_page_starts": {"$skip": ["0"], "page": ["0", "1"]}})
    azure.config = config

    assert azure._first_page(url) is first


async def test_the_pages_of_a_capture_are_followed_by_waves_and_a_missing_wave_ends_it(
    azure: ArchivedSourceCrawler,
) -> None:
    azure.config = azure.config.model_copy(update={"source_follow_wave": 3})
    first_url = CAPTURE.format(timestamp="20240301000000", url=SOURCE)
    page_one = (FIXTURES / "azure-prices-page-1.json").read_bytes()
    first = [
        item
        async for item in azure._read_capture(
            answer(first_url, page_one, capture_meta("20240301000000", SOURCE, SOURCE.removeprefix("https://")))
        )
    ]
    (follow,) = requests(first)
    queued = [follow.copy() for _ in range(5)]
    for index, request in enumerate(queued):
        request.url = CAPTURE.format(timestamp="20240301000000", url=f"{NEXT}&n={index}")
    azure.chain_queue[first_url] = queued

    page_two = (FIXTURES / "azure-prices-page-2.json").read_bytes()
    found = [
        item
        async for item in azure._read_follow_up(
            answer(CAPTURE.format(timestamp="20240310000000", url=NEXT), page_two, dict(follow.meta))
        )
    ]
    wave = [request for request in requests(found) if "&n=" in request.url]
    assert len(wave) == 3
    assert len(azure.chain_queue[first_url]) == 2
    assert prices(found)

    for request in wave:
        _ = [item async for item in azure._read_follow_up(answer(request.url, b"", dict(request.meta), status=404))]

    assert first_url not in azure.chain_roots
    assert azure.complete == 0
    assert azure.price_reads[first_url].rows == len(prices(first)) + len(prices(found))


async def test_a_capture_settles_once_ended_and_its_last_callback_returns(azure: ArchivedSourceCrawler) -> None:
    first_url = CAPTURE.format(timestamp="20240301000000", url=SOURCE)
    snapshot = (SOURCE.removeprefix("https://"), "2024-03-01")
    azure.pending_captures[snapshot] = 1
    page_one = (FIXTURES / "azure-prices-page-1.json").read_bytes()
    first = [
        item
        async for item in azure._read_capture(
            answer(first_url, page_one, capture_meta("20240301000000", SOURCE, snapshot[0]))
        )
    ]
    (follow,) = requests(first)
    settled = {
        azure.PRICE_KIND_KEY: PriceFactKind.SETTLED.value,
        azure.SETTLED_SERVICE_KEY: snapshot[0],
        azure.SETTLED_DAY_KEY: snapshot[1],
    }
    assert settled not in first

    azure.chain_active[first_url] += 1
    page_two = (FIXTURES / "azure-prices-page-2.json").read_bytes()
    follow_url = CAPTURE.format(timestamp="20240310000000", url=NEXT)
    last = [item async for item in azure._read_follow_up(answer(follow_url, page_two, dict(follow.meta)))]

    assert prices(last)
    assert settled not in last
    assert first_url not in azure.chain_roots
    assert azure._left(first_url) == [settled]
    assert azure.snapshot_sources[snapshot] == [first_url]
    assert azure.chain_active == {}
