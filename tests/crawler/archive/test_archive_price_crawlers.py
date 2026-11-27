from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import AsyncGenerator, Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.archive.aws_prices.crawler import AwsArchivePriceCrawler
from crawler.archive.wayback_prices.crawler import WaybackPriceCrawler
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from crawler.cloud.base import PriceItem
from crawler.exception import PriceDownloadError
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.survey.offer_version import OfferVersion
from models.cloud.enums import CloudProvider, PriceFactKind, PriceSourceKind
from models.cloud.prices.facts.service_price import ServicePrice

FIXTURES = Path(__file__).parents[2] / "fixtures" / "prices"
PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]
PAGE = (
    "<html><body><h3>Instances</h3><table><tr><th>Type</th><th>Price</th></tr>"
    "<tr><td>small</td><td>$0.10 per hour</td></tr></table></body></html>"
)


def answer(url: str, body: Union[str, bytes], meta: Dict[str, JsonValue]) -> Response:
    content = body.encode() if isinstance(body, str) else body
    return Response(
        url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
    )


def prices(items: List[Union[PriceItem, Request, Dict[str, JsonValue]]]) -> List[ServicePrice]:
    return [item["model"] for item in items if isinstance(item, dict) and isinstance(item.get("model"), ServicePrice)]


@pytest.fixture
def archive(monkeypatch: pytest.MonkeyPatch) -> AwsArchivePriceCrawler:
    crawler = AwsArchivePriceCrawler(
        "AmazonEC2", OfferVersion(version="20151209144527", begins=date(2015, 12, 1)), ["eu-west-3", "us-east-9"]
    )
    crawler.use_prices(CloudProvider.AWS, {}, 2.0)
    streamed: List[str] = []

    async def lines(url: str) -> AsyncGenerator[str]:
        streamed.append(url)
        for line in (FIXTURES / "aws-ec2-eu-west-3.csv").read_text().splitlines():
            yield line

    monkeypatch.setattr(crawler, "_stream_lines", lines)
    return crawler


async def test_the_archive_reads_the_version_region_index(archive: AwsArchivePriceCrawler) -> None:
    (request,) = [request async for request in archive._price_requests()]

    assert request.url == (
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20151209144527/region_index.json"
    )


async def test_the_archive_streams_the_regions_asked_and_marks_the_prices(
    archive: AwsArchivePriceCrawler, price_page: PricePage
) -> None:
    index = price_page(
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20151209144527/region_index.json",
        "aws-ec2-region-index.json",
        {archive.PRICE_OFFER: "AmazonEC2"},
    )

    found = prices([item async for item in archive._parse_prices(index)])

    assert found
    assert {price.source_kind for price in found} == {PriceSourceKind.LIST_VERSION}
    assert {price.region for price in found} == {"eu-west-3"}
    (source,) = archive.price_reads.values()
    assert (source.version, source.rows) == ("20151209144527", len(found))
    assert source.source_key.endswith("/eu-west-3/index.csv")


async def test_the_archive_reads_every_region_not_read_yet_and_records_the_whole_version(
    monkeypatch: pytest.MonkeyPatch, price_page: PricePage
) -> None:
    index_url = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20261028180352/region_index.json"
    read = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20261028180352/il-central-1/index.csv"
    crawler = AwsArchivePriceCrawler(
        "AmazonEC2", OfferVersion(version="20261028180352", begins=date(2026, 10, 1)), [], done={read: 12}
    )
    crawler.use_prices(CloudProvider.AWS, {}, 2.0)
    streamed: List[str] = []

    async def lines(url: str) -> AsyncGenerator[str]:
        streamed.append(url)
        for line in (FIXTURES / "aws-ec2-eu-west-3.csv").read_text().splitlines():
            yield line

    monkeypatch.setattr(crawler, "_stream_lines", lines)

    found = prices(
        [item async for item in crawler._parse_prices(price_page(index_url, "aws-ec2-region-index.json", {}))]
    )

    assert found
    assert [url.split("/")[-2] for url in streamed] == ["eu-west-3"]
    assert set(crawler.price_reads) == {streamed[0], index_url}
    assert crawler.price_reads[index_url].rows == len(found)


INDEX = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20261028180352/region_index.json"


def two_files(files_at_once: int) -> AwsArchivePriceCrawler:
    crawler = AwsArchivePriceCrawler(
        "AmazonEC2", OfferVersion(version="20261028180352", begins=date(2026, 10, 1)), [], files_at_once=files_at_once
    )
    crawler.use_prices(CloudProvider.AWS, {}, 2.0)
    return crawler


async def test_the_region_files_of_a_version_are_read_at_once(
    monkeypatch: pytest.MonkeyPatch, price_page: PricePage
) -> None:
    crawler = two_files(2)
    started: List[str] = []
    both = asyncio.Event()

    async def lines(url: str) -> AsyncGenerator[str]:
        started.append(url.split("/")[-2])
        if len(started) == 2:
            both.set()
        await asyncio.wait_for(both.wait(), timeout=2)
        for line in (FIXTURES / "aws-ec2-eu-west-3.csv").read_text().splitlines():
            yield line

    monkeypatch.setattr(crawler, "_stream_lines", lines)

    found = prices([item async for item in crawler._parse_prices(price_page(INDEX, "aws-ec2-region-index.json", {}))])

    assert sorted(started) == ["eu-west-3", "il-central-1"], "each file waited for the other to start"
    assert {price.region for price in found} == {"eu-west-3", "il-central-1"}
    assert crawler.price_reads[INDEX].rows == len(found), "the whole version is recorded"
    assert crawler.price_stream_lock._value == 2


async def test_a_share_reads_its_regions_only_and_never_records_the_whole_version(
    monkeypatch: pytest.MonkeyPatch, price_page: PricePage
) -> None:
    crawler = AwsArchivePriceCrawler(
        "AmazonEC2", OfferVersion(version="20261028180352", begins=date(2026, 10, 1)), [], share=1, shares=2
    )
    crawler.use_prices(CloudProvider.AWS, {}, 2.0)
    streamed: List[str] = []

    async def lines(url: str) -> AsyncGenerator[str]:
        streamed.append(url.split("/")[-2])
        for line in (FIXTURES / "aws-ec2-eu-west-3.csv").read_text().splitlines():
            yield line

    monkeypatch.setattr(crawler, "_stream_lines", lines)

    found = prices([item async for item in crawler._parse_prices(price_page(INDEX, "aws-ec2-region-index.json", {}))])

    assert found
    assert streamed == ["il-central-1"], "the second of the two sorted regions"
    assert INDEX not in crawler.price_reads, "the backfill records the version once every share is read"


async def test_a_file_that_breaks_is_reported_and_the_others_are_read(
    monkeypatch: pytest.MonkeyPatch, price_page: PricePage
) -> None:
    crawler = two_files(4)

    async def lines(url: str) -> AsyncGenerator[str]:
        if "il-central-1" in url:
            raise PriceDownloadError(crawler.name, url, "connection reset")
        for line in (FIXTURES / "aws-ec2-eu-west-3.csv").read_text().splitlines():
            yield line

    monkeypatch.setattr(crawler, "_stream_lines", lines)

    found = prices([item async for item in crawler._parse_prices(price_page(INDEX, "aws-ec2-region-index.json", {}))])

    assert {price.region for price in found} == {"eu-west-3"}
    assert [url.split("/")[-2] for url in crawler.price_failures] == ["il-central-1"]
    assert INDEX not in crawler.price_reads, "a version with a failed file is not recorded whole"


@pytest.fixture
def wayback() -> WaybackPriceCrawler:
    target = ArchiveTarget(url="www.civo.com/pricing", service="Civo pricing")
    config = ArchiveConfig(request_delay_ms=500, wayback_step_months=3)
    return WaybackPriceCrawler(
        CloudProvider.CIVO,
        [target],
        config,
        done={"https://web.archive.org/web/20190801000000id_/https://www.civo.com/pricing": 3},
    )


async def test_one_capture_per_step_is_requested_and_the_read_ones_are_skipped(wayback: WaybackPriceCrawler) -> None:
    rows = [
        ["timestamp", "original"],
        ["20190507000000", "https://www.civo.com/pricing"],
        ["20190612000000", "https://www.civo.com/pricing"],
        ["20190801000000", "https://www.civo.com/pricing"],
        ["20190901000000", "https://www.civo.com/pricing"],
        ["20191201000000", "https://www.civo.com/pricing"],
    ]
    meta: Dict[str, JsonValue] = {
        WaybackPriceMeta.STAGE: WaybackPriceMeta.INDEX.value,
        WaybackPriceMeta.SERVICE: "Civo pricing",
    }

    requests = [
        item
        async for item in wayback.parse(
            answer("https://web.archive.org/cdx/search/cdx", str(rows).replace("'", '"'), meta)
        )
    ]

    assert [request.url for request in requests if isinstance(request, Request)] == [
        "https://web.archive.org/web/20190507000000id_/https://www.civo.com/pricing",
        "https://web.archive.org/web/20191201000000id_/https://www.civo.com/pricing",
    ]


async def test_a_capture_is_read_like_the_live_page(wayback: WaybackPriceCrawler) -> None:
    url = "https://web.archive.org/web/20190507000000id_/https://www.civo.com/pricing"
    meta: Dict[str, JsonValue] = {
        WaybackPriceMeta.STAGE: WaybackPriceMeta.CAPTURE.value,
        WaybackPriceMeta.TIMESTAMP: "20190507000000",
        WaybackPriceMeta.ORIGINAL: "https://www.civo.com/pricing",
        WaybackPriceMeta.SERVICE: "Civo pricing",
    }

    (fact,) = prices([item async for item in wayback._read_capture(answer(url, PAGE, meta))])

    assert fact.sku_key.startswith("page/pricing/")
    assert (fact.source_kind, fact.source_url, fact.captured) == (PriceSourceKind.WAYBACK, url, date(2019, 5, 7))
    assert (fact.provider, fact.service) == (CloudProvider.CIVO, "Civo pricing")
    assert wayback.price_reads[url].version == "20190507000000"


async def test_the_former_aws_price_script_gives_machine_prices() -> None:
    config = ArchiveConfig(legacy_regions={"us-east": "us-east-1"})
    target = ArchiveTarget(url="a0.awsstatic.com/pricing/1/ec2/linux-od.min.js", parser="aws-ec2-script", kind="files")
    crawler = WaybackPriceCrawler(CloudProvider.AWS, [target], config)
    url = "https://web.archive.org/web/20140309122659id_/http://a0.awsstatic.com/pricing/1/ec2/linux-od.min.js"
    meta: Dict[str, JsonValue] = {
        WaybackPriceMeta.STAGE: WaybackPriceMeta.CAPTURE.value,
        WaybackPriceMeta.TIMESTAMP: "20140309122659",
        WaybackPriceMeta.ORIGINAL: "http://a0.awsstatic.com/pricing/1/ec2/linux-od.min.js",
        WaybackPriceMeta.SERVICE: "Amazon Elastic Compute Cloud",
        WaybackPriceMeta.PARSER: "aws-ec2-script",
    }
    script = (Path(__file__).parents[2] / "fixtures" / "archive" / "aws-ec2-linux-od-2014.js").read_bytes()

    found = prices([item async for item in crawler._read_capture(answer(url, script, meta))])

    assert [(fact.sku_key, fact.vcpu, fact.price) for fact in found] == [
        ("legacy/ec2/us-east-1/m3.medium/linux", Decimal(1), Decimal("0.113")),
        ("legacy/ec2/us-east-1/m3.large/linux", Decimal(2), Decimal("0.225")),
    ]
    assert found[0].attributes["operation"] == "RunInstances"
    assert (found[0].os, found[0].captured, found[0].source_url) == ("Linux", date(2014, 3, 9), url)


async def test_the_captures_after_the_last_day_of_a_target_are_not_read() -> None:
    target = ArchiveTarget(url="www.civo.com/pricing", until=date(2019, 9, 30))
    crawler = WaybackPriceCrawler(
        CloudProvider.CIVO, [target], ArchiveConfig(request_delay_ms=500, wayback_step_months=1)
    )
    (index,) = [request async for request in crawler.start_requests()]
    rows = [
        ["timestamp", "original"],
        ["20190801000000", "https://www.civo.com/pricing"],
        ["20191001000000", "https://www.civo.com/pricing"],
    ]

    requests = [item async for item in crawler.parse(answer(index.url, str(rows).replace("'", '"'), dict(index.meta)))]

    assert [request.url for request in requests if isinstance(request, Request)] == [
        "https://web.archive.org/web/20190801000000id_/https://www.civo.com/pricing"
    ]


def cdx(rows: List[List[str]]) -> str:
    return str([["timestamp", "original"], *rows]).replace("'", '"')


async def test_every_changed_capture_is_read_once_a_day_and_bounded_by_the_next_merged_one() -> None:
    done = {
        "https://web.archive.org/web/20190601120000id_/https://www.civo.com/pricing": 0,
        "https://web.archive.org/web/20190701000000id_/http://civo.com/pricing/": 4,
    }
    crawler = WaybackPriceCrawler(
        CloudProvider.CIVO, [ArchiveTarget(url="www.civo.com/pricing")], ArchiveConfig(wayback_step_months=0), done
    )
    (index,) = [request async for request in crawler.start_requests()]
    rows = [
        ["20190501000000", "https://www.civo.com/pricing"],
        ["20190501180000", "https://www.civo.com/pricing"],
        ["20190601000000", "https://www.civo.com/pricing"],
        ["20190615000000", "https://www.civo.com/pricing"],
        ["20190801000000", "https://www.civo.com/pricing"],
    ]

    requests = [item async for item in crawler.parse(answer(index.url, cdx(rows), dict(index.meta)))]

    assert "collapse=digest" in index.url
    assert [request.url for request in requests if isinstance(request, Request)] == [
        "https://web.archive.org/web/20190501000000id_/https://www.civo.com/pricing",
        "https://web.archive.org/web/20190615000000id_/https://www.civo.com/pricing",
        "https://web.archive.org/web/20190801000000id_/https://www.civo.com/pricing",
    ]
    assert crawler.bounds == {
        ("www.civo.com/pricing", "2019-05-01"): date(2019, 7, 1),
        ("www.civo.com/pricing", "2019-06-15"): date(2019, 7, 1),
        ("www.civo.com/pricing", "2019-08-01"): None,
    }


async def test_a_prefix_lists_its_pages_each_read_under_its_own_url() -> None:
    target = ArchiveTarget(url="www.combell.com/en/", match="prefix", contains="pric")
    crawler = WaybackPriceCrawler(CloudProvider.COMBELL, [target], ArchiveConfig(max_urls=50))
    (listing,) = [request async for request in crawler.start_requests()]
    rows = [
        ["urlkey", "timestamp", "original"],
        ["com,combell)/en/pricing", "20200101000000", "https://www.combell.com/en/pricing"],
        ["com,combell)/en/pricing", "20200301000000", "http://combell.com/en/pricing/"],
        ["com,combell)/en/vps/pricing", "20200201000000", "https://www.combell.com/en/vps/pricing"],
    ]

    requests = [
        item
        async for item in crawler.parse(answer(listing.url, str(rows).replace("'", '"'), dict(listing.meta)))
        if isinstance(item, Request)
    ]

    assert "matchType=prefix" in listing.url
    assert "limit=50" in listing.url
    assert "original%3A.%2Apric.%2A" in listing.url
    assert [request.meta[WaybackPriceMeta.SERVICE] for request in requests] == [
        "www.combell.com/en/pricing",
        "www.combell.com/en/vps/pricing",
    ]
    assert all(request.meta[WaybackPriceMeta.STAGE] == WaybackPriceMeta.INDEX.value for request in requests)


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://www.exoscale.com/pricing/", "exoscale.com/pricing"),
        ("https://www.exoscale.com/pricing/?utm_content=nvidia-a5000&amp;utm_source=getdeploy", "exoscale.com/pricing"),
        ("http://www.exoscale.com:80/pricing?gclid=abc&tab=gpu", "exoscale.com/pricing?tab=gpu"),
        ("https://gcore.com/pricing/cloud?tab=id_ai", "gcore.com/pricing/cloud?tab=id_ai"),
    ],
)
def test_the_tracking_parameters_of_a_page_are_left_out_of_its_key(
    wayback: WaybackPriceCrawler, url: str, key: str
) -> None:
    assert wayback._page_key(url) == key


async def test_a_snapshot_settles_after_the_prices_of_its_last_capture() -> None:
    crawler = WaybackPriceCrawler(
        CloudProvider.CIVO, [ArchiveTarget(url="www.civo.com/pricing")], ArchiveConfig(wayback_step_months=0)
    )
    (index,) = [request async for request in crawler.start_requests()]
    rows = [["20190501000000", "https://www.civo.com/pricing"]]
    (capture,) = [
        item
        async for item in crawler.parse(answer(index.url, cdx(rows), dict(index.meta)))
        if isinstance(item, Request)
    ]
    snapshot = ("www.civo.com/pricing", "2019-05-01")
    crawler.pending_captures[snapshot] += 1
    settled = {
        crawler.PRICE_KIND_KEY: PriceFactKind.SETTLED.value,
        crawler.SETTLED_SERVICE_KEY: snapshot[0],
        crawler.SETTLED_DAY_KEY: snapshot[1],
    }

    first = [item async for item in crawler._read_capture(answer(capture.url, PAGE, dict(capture.meta)))]
    second = [item async for item in crawler._read_capture(answer(capture.url, PAGE, dict(capture.meta)))]

    assert prices(first)
    assert settled not in first
    assert prices(second)
    assert second[-1] == settled
    assert crawler.pending_captures == {}
    assert crawler.snapshot_sources[snapshot] == [capture.url, capture.url]
