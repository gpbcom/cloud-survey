from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path
from typing import Dict, List, Union
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.archive.common_crawl.crawler import CommonCrawlPriceCrawler
from crawler.archive.common_crawl.enums import CommonCrawlMeta
from crawler.cloud.base import PriceItem
from crawler.cloud.ovh.crawler import OVHcloudCrawler
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.cloud.enums import CloudProvider, PriceSourceKind
from models.cloud.prices.facts.service_price import ServicePrice

FIXTURES = Path(__file__).parents[2] / "fixtures" / "prices"
COLLINFO = "https://index.commoncrawl.org/collinfo.json"
API = "https://index.commoncrawl.org/CC-MAIN-2019-04-index"
OVH_CLOUD = "https://eu.api.ovh.com/1.0/order/catalog/public/cloud?ovhSubsidiary=FR"
PAGE = (
    "<html><body><h3>Instances</h3><table><tr><th>Type</th><th>Price</th></tr>"
    "<tr><td>small</td><td>$0.10 per hour</td></tr></table></body></html>"
)


def warc(body: bytes, http_headers: str = "Content-Type: text/html\r\n", warc_headers: str = "") -> bytes:
    """Build a gzipped WARC response record, as Common Crawl stores one."""
    http = f"HTTP/1.1 200 OK\r\n{http_headers}\r\n".encode() + body
    head = (
        "WARC/1.0\r\nWARC-Type: response\r\nWARC-Target-URI: https://www.civo.com/pricing\r\n"
        f"{warc_headers}Content-Length: {len(http)}\r\n\r\n"
    )
    return gzip.compress(head.encode() + http + b"\r\n\r\n")


def answer(url: str, body: bytes, meta: Dict[str, JsonValue], status: int = 200) -> Response:
    return Response(
        url=url, content=body, status=status, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
    )


def index_lines(rows: List[Dict[str, str]]) -> bytes:
    return "\n".join(json.dumps(row) for row in rows).encode()


def capture(
    timestamp: str, digest: str, offset: str = "100", url: str = "https://www.civo.com/pricing"
) -> Dict[str, str]:
    return {
        "timestamp": timestamp,
        "url": url,
        "status": "200",
        "digest": digest,
        "length": "250",
        "offset": offset,
        "filename": f"crawl-data/CC-MAIN-2019-04/segments/1/warc/{timestamp}.warc.gz",
    }


def prices(items: List[Union[PriceItem, Request]]) -> List[ServicePrice]:
    return [item["model"] for item in items if isinstance(item, dict) and isinstance(item["model"], ServicePrice)]


@pytest.fixture
def civo() -> CommonCrawlPriceCrawler:
    config = ArchiveConfig.model_validate({"common_crawl": {"request_delay_ms": 2000, "backfill_per_year": 1}})
    target = ArchiveTarget(url="www.civo.com/pricing", service="Civo pricing")
    done = {f"{API}?from=20190110000000&to=20190110000000&url=https://www.civo.com/pricing": 1}
    return CommonCrawlPriceCrawler(CloudProvider.CIVO, [target], config, None, done)


async def index_request(crawler: CommonCrawlPriceCrawler) -> Request:
    (collections,) = [request async for request in crawler.start_requests()]
    crawls = [
        {"id": "CC-MAIN-2020-05", "cdx-api": "https://index.commoncrawl.org/CC-MAIN-2020-05-index"},
        {"id": "CC-MAIN-2019-09", "cdx-api": "https://index.commoncrawl.org/CC-MAIN-2019-09-index"},
        {"id": "CC-MAIN-2019-04", "cdx-api": API},
    ]
    found = [item async for item in crawler.parse(answer(COLLINFO, json.dumps(crawls).encode(), collections.meta))]
    requests = [item for item in found if isinstance(item, Request)]
    assert [request.meta[CommonCrawlMeta.CRAWL] for request in requests] == ["CC-MAIN-2019-04", "CC-MAIN-2020-05"]
    return requests[0]


async def test_the_first_crawl_of_each_year_is_asked_for_the_successful_captures(civo: CommonCrawlPriceCrawler) -> None:
    request = await index_request(civo)
    query = parse_qs(urlparse(request.url).query)

    assert request.url.startswith(API + "?")
    assert query["url"] == ["www.civo.com/pricing"]
    assert query["filter"] == ["=status:200"]
    assert query["output"] == ["json"]
    assert civo.download_delay == pytest.approx(2.0)


async def test_one_changed_capture_a_day_is_read_by_byte_range(civo: CommonCrawlPriceCrawler) -> None:
    index = await index_request(civo)
    rows = [
        capture("20190110000000", "A"),
        capture("20190115000000", "B", offset="900"),
        capture("20190115180000", "C"),
        capture("20190120000000", "B"),
    ]

    found = [item async for item in civo.parse(answer(index.url, index_lines(rows), dict(index.meta)))]

    (record,) = [item for item in found if isinstance(item, Request)]
    assert (
        record.url == "https://data.commoncrawl.org/crawl-data/CC-MAIN-2019-04/segments/1/warc/20190115000000.warc.gz"
    )
    assert record._session_kwargs["headers"] == {"Range": "bytes=900-1149"}
    assert record.dont_filter


async def test_an_index_without_capture_is_not_an_error(civo: CommonCrawlPriceCrawler) -> None:
    index = await index_request(civo)

    found = [item async for item in civo.parse(answer(index.url, b'{"message": "No Captures"}', dict(index.meta), 404))]

    assert found == []


async def test_a_page_capture_is_read_from_its_warc_record(civo: CommonCrawlPriceCrawler) -> None:
    index = await index_request(civo)
    (record,) = [
        item
        async for item in civo.parse(answer(index.url, index_lines([capture("20190120000000", "B")]), dict(index.meta)))
        if isinstance(item, Request)
    ]
    chunked = f"{len(PAGE) - 20:x}\r\n{PAGE[:-20]}\r\n14\r\n{PAGE[-20:]}\r\n0\r\n\r\n".encode()
    body = warc(chunked, "Content-Type: text/html\r\nTransfer-Encoding: chunked\r\n")

    (fact,) = prices([item async for item in civo._read_capture(answer(record.url, body, dict(record.meta), 206))])

    key = f"{API}?from=20190120000000&to=20190120000000&url=https://www.civo.com/pricing"
    assert fact.sku_key.startswith("page/pricing/")
    assert (fact.source_kind, fact.source_url, fact.captured) == (PriceSourceKind.COMMONCRAWL, key, date(2019, 1, 20))
    assert civo.price_reads[key].version == "20190120000000"


def test_a_gzipped_body_is_decompressed_and_a_cut_one_left_out(civo: CommonCrawlPriceCrawler) -> None:
    body = gzip.compress(b'{"plans": []}')

    assert civo._warc_payload(warc(body, "Content-Encoding: gzip\r\n")) == (200, b'{"plans": []}')
    assert civo._warc_payload(warc(b"{}", warc_headers="WARC-Truncated: length\r\n")) is None
    assert civo._warc_payload(b"not a gzip member") is None


async def test_a_source_capture_is_replayed_with_the_live_keys() -> None:
    live = OVHcloudCrawler()
    live.use_prices(CloudProvider.OVH, {}, 2.0)
    target = ArchiveTarget(url=OVH_CLOUD.removeprefix("https://"), kind="source", whole=True)
    crawler = CommonCrawlPriceCrawler(CloudProvider.OVH, [target], ArchiveConfig(), live)
    _ = [request async for request in crawler.start_requests()]
    body = (FIXTURES / "ovhcloud-cloud.json").read_bytes()
    meta: Dict[str, JsonValue] = {
        "wayback_timestamp": "20210305000000",
        "wayback_original": OVH_CLOUD,
        "wayback_service": target.url,
        "archived_kind": "source",
        CommonCrawlMeta.API: API,
    }

    found = prices(
        [
            item
            async for item in crawler._read_capture(
                answer(
                    "https://data.commoncrawl.org/x.warc.gz",
                    warc(body, "Content-Type: application/json\r\n"),
                    meta,
                    206,
                )
            )
        ]
    )

    reference = OVHcloudCrawler()
    reference.use_prices(CloudProvider.OVH, {}, 2.0)
    page = answer(OVH_CLOUD, body, {OVHcloudCrawler.PRICE_CATALOG: "cloud"})
    expected = {fact.sku_key for fact in prices([item async for item in reference._parse_prices(page)])}
    assert len(expected) > 5
    assert {fact.sku_key for fact in found} == expected
    assert {fact.source_kind for fact in found} == {PriceSourceKind.ARCHIVED_SOURCE}
    assert crawler.whole == {(target.url, "2021-03-05")}


def test_common_crawl_s_robots_txt_is_obeyed_unless_the_user_chose_otherwise(civo: CommonCrawlPriceCrawler) -> None:
    config = ArchiveConfig.model_validate({"common_crawl": {"obey_robots": False}})
    target = ArchiveTarget(url="www.civo.com/pricing")

    assert civo.robots_txt_obey
    assert not CommonCrawlPriceCrawler(CloudProvider.CIVO, [target], config, None).robots_txt_obey
    assert civo.allowed_domains == {"index.commoncrawl.org", "data.commoncrawl.org"}
