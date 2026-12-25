from __future__ import annotations

import asyncio
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import AsyncGenerator, Callable, Dict, List, Optional, Sequence, Tuple, Union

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
from models.cloud.enums import CloudProvider, PriceFactKind, PriceSourceKind, PriceUnit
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


def prices(items: Sequence[Union[PriceItem, Request, Dict[str, JsonValue]]]) -> List[ServicePrice]:
    found: List[ServicePrice] = []
    for item in items:
        model = item.get("model") if isinstance(item, dict) else None
        if isinstance(model, ServicePrice):
            found.append(model)
    return found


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


async def test_every_tracking_variant_of_a_page_is_indexed_under_the_service_of_the_page() -> None:
    target = ArchiveTarget(url="www.alibabacloud.com/product/", match="prefix", contains="pric")
    crawler = WaybackPriceCrawler(CloudProvider.ALIBABA, [target], ArchiveConfig())
    (listing,) = [request async for request in crawler.start_requests()]
    page = "https://www.alibabacloud.com/product/oss/pricing"
    rows = [
        ["urlkey", "timestamp", "original"],
        ["com,alibabacloud)/product/oss/pricing", "20200101000000", page],
        ["com,alibabacloud)/product/oss/pricing?spm=a3c0i.1", "20200201000000", f"{page}?spm=a3c0i.1"],
        ["com,alibabacloud)/product/oss/pricing?spm=a3c0i.2&tab=gpu", "20200301000000", f"{page}?spm=a3c0i.2&tab=gpu"],
    ]

    requests = [
        item
        async for item in crawler.parse(answer(listing.url, json.dumps(rows), dict(listing.meta)))
        if isinstance(item, Request)
    ]

    assert [request.url.split("url=")[1].split("&")[0] for request in requests] == [
        "https%3A%2F%2Fwww.alibabacloud.com%2Fproduct%2Foss%2Fpricing",
        "https%3A%2F%2Fwww.alibabacloud.com%2Fproduct%2Foss%2Fpricing%3Fspm%3Da3c0i.1",
        "https%3A%2F%2Fwww.alibabacloud.com%2Fproduct%2Foss%2Fpricing%3Fspm%3Da3c0i.2%26tab%3Dgpu",
    ]
    assert [request.meta[WaybackPriceMeta.SERVICE] for request in requests] == [
        "www.alibabacloud.com/product/oss/pricing",
        "www.alibabacloud.com/product/oss/pricing",
        "www.alibabacloud.com/product/oss/pricing?tab=gpu",
    ]
    assert crawler._service("http://intl.aliyun.com:80/pricing/ecs?") == "intl.aliyun.com:80/pricing/ecs?"
    assert crawler.listed_services == {
        "www.alibabacloud.com/product/oss/pricing",
        "www.alibabacloud.com/product/oss/pricing?spm=a3c0i.1",
        "www.alibabacloud.com/product/oss/pricing?tab=gpu",
        "www.alibabacloud.com/product/oss/pricing?spm=a3c0i.2&tab=gpu",
    }


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://www.exoscale.com/pricing/", "exoscale.com/pricing"),
        ("https://www.exoscale.com/pricing/?utm_content=nvidia-a5000&amp;utm_source=getdeploy", "exoscale.com/pricing"),
        ("http://www.exoscale.com:80/pricing?gclid=abc&tab=gpu", "exoscale.com/pricing?tab=gpu"),
        ("https://gcore.com/pricing/cloud?tab=id_ai", "gcore.com/pricing/cloud?tab=id_ai"),
        (
            "https://www.alibabacloud.com/product/ecs/pricing?spm=a3c0i.7911826.6791778070.41.4419&scm=20140722.1",
            "alibabacloud.com/product/ecs/pricing",
        ),
        (
            "https://intl.aliyun.com/pricing?aly_as=Hk9_NOYh&userCode=okjhlpr5&tab=ecs",
            "intl.aliyun.com/pricing?tab=ecs",
        ),
        (
            "https://intl.cloud.tencent.com/pricing/cvm/calculator?from_qcintl=click_common_pricing_left&ext1=Pricing",
            "intl.cloud.tencent.com/pricing/cvm/calculator?ext1=pricing",
        ),
        (
            "https://www.volcengine.com/pricing?product=ECS&tab=2&_vtm_=a441938.b75322.0_0.0_0.0.1_1481413104121050846",
            "volcengine.com/pricing?product=ecs&tab=2",
        ),
    ],
)
def test_the_tracking_parameters_of_a_page_are_left_out_of_its_key(
    wayback: WaybackPriceCrawler, url: str, key: str
) -> None:
    assert wayback._page_key(url) == key


@pytest.mark.parametrize(
    ("recorded", "listed"),
    [
        (
            "https://intl.cloud.tencent.com/pricing/cvm?regionId%5C%5Cu003d15%5C%5Cu0026zoneId%5C%5Cu003d150001",
            "https://intl.cloud.tencent.com/pricing/cvm?regionId\\\\u003d15\\\\u0026zoneId\\\\u003d150001",
        ),
        (
            "https://cloud.ru/documents/tariffs/%D1%82%D0%B0%D1%80%D0%B8%D1%84",
            "https://cloud.ru/documents/tariffs/тариф",
        ),
        (
            "https://cloud.ru/documents/tariffs/тариф",
            "https://cloud.ru/documents/tariffs/%D0%A2%D0%B0%D1%80%D0%B8%D1%84",
        ),
    ],
)
async def test_a_capture_recorded_under_its_escaped_address_is_not_read_again(recorded: str, listed: str) -> None:
    timestamp = "20230521235741"
    done = {WaybackPriceCrawler.CAPTURE_URL.format(timestamp=timestamp, url=recorded): 0}
    target = ArchiveTarget(url=WaybackPriceCrawler.SCHEME.sub("", listed))
    crawler = WaybackPriceCrawler(CloudProvider.TENCENT, [target], ArchiveConfig(wayback_step_months=0), done)
    (index,) = [request async for request in crawler.start_requests()]
    body = json.dumps([["timestamp", "original"], [timestamp, listed], ["20240101000000", listed]])

    requests = [
        item async for item in crawler.parse(answer(index.url, body, dict(index.meta))) if isinstance(item, Request)
    ]

    assert crawler._page_key(recorded) == crawler._page_key(listed)
    assert [request.meta[WaybackPriceMeta.TIMESTAMP] for request in requests] == ["20240101000000"]


async def test_a_page_listing_skips_the_static_assets_and_the_excluded_pages() -> None:
    page = ArchiveTarget(url="www.ctyun.cn/", match="prefix", exclude=[r"^ctyun\.cn/price/product/(css|fonts|js)/"])
    files = ArchiveTarget(url="g.alicdn.com/aliyun/", match="prefix", kind="files")
    config = ArchiveConfig(asset_extensions=["js", "css", "woff"])
    crawler = WaybackPriceCrawler(CloudProvider.CTYUN, [page, files], config)
    page_listing, files_listing = [request async for request in crawler.start_requests()]
    pages = [
        "https://www.ctyun.cn",
        "https://www.ctyun.cn/price/",
        "https://www.ctyun.cn/price/product/vm",
        "https://www.ctyun.cn/price/product/js/vm/module.js",
        "https://www.ctyun.cn/h5/price/static/css/app.css?73b9f87a",
        "https://www.ctyun.cn/price/product/fonts/element-icons.ff18efd1.woff",
        "https://www.ctyun.cn/price/product/js/edge/",
        "https://g.alicdn.com/aliyun/ecs-price/js_price/diskPrice.js",
    ]
    body = json.dumps([["urlkey", "timestamp", "original"], *[[url, "20230101000000", url] for url in pages]])

    listed = {
        str(listing.meta[WaybackPriceMeta.TARGET]): [
            item.meta[WaybackPriceMeta.SERVICE]
            async for item in crawler.parse(answer(listing.url, body, dict(listing.meta)))
            if isinstance(item, Request)
        ]
        for listing in (page_listing, files_listing)
    }

    assert listed[page.key()] == ["www.ctyun.cn", "www.ctyun.cn/price/", "www.ctyun.cn/price/product/vm"]
    assert "g.alicdn.com/aliyun/ecs-price/js_price/diskPrice.js" in listed[files.key()]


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


FRAMED_PAGE = (
    "<html><body><h4>E2 machine types</h4>"
    '<devsite-iframe><iframe src="/compute/all-pricing_00fad5.frame" class="framebox inherit-locale"></iframe>'
    "</devsite-iframe>"
    "<h4>Licences</h4><table><tr><th>Item</th><th>Price</th></tr><tr><td>small</td><td>$0.10 per hour</td></tr>"
    "</table></body></html>"
)
FRAME = (
    "<html><body><table><thead><tr><th><strong>Item</strong></th><th><strong>On-demand price</strong></th>"
    "</tr></thead><tbody><tr><td>Predefined vCPUs</td>"
    '<td cloud-pricer region="ctrl.region" rate="ctrl.rate" io-hourly="$0.021811 / vCPU hour" '
    'io-monthly="$15.92 / vCPU month" lon-hourly="$0.028103 / vCPU hour"></td></tr></tbody></table></body></html>'
)
CLOUDX_PAGE = (
    "<html><body><h4>E2 machine types</h4><cloudx-pricing-table layout=\"{'rows': [{'header': True, 'cells': "
    "['Item', 'On-demand price (USD)', 'Spot price* (USD)']}, {'cells': ['Predefined vCPUs', {'priceByRegion': "
    "{'europewest4': '0.037412', 'uscentral1': '0.03398'}, 'decimalPlaces': 6, 'format': '%{price}% / vCPU "
    "%{rate}%'}, {'priceByRegion': {'uscentral1': '0.003086'}, 'decimalPlaces': 6, 'format': '%{price}% / vCPU "
    "%{rate}%'}]}]}\"></cloudx-pricing-table>"
    "<h4>C3 standard machine types</h4><cloudx-pricing-table layout=\"{'rows': [{'header': True, 'cells': "
    "['Machine type', 'Virtual CPUs', 'Memory', 'Price (USD)', '1 year commitment price (USD)']}, {'cells': "
    "['c3-standard-4', '4', '16', {'priceByRegion': {'uscentral1': '0.20888'}, 'decimalPlaces': 6}, "
    "{'priceByRegion': {'uscentral1': '0.131594'}, 'decimalPlaces': 6, 'format': ''}]}]}\"></cloudx-pricing-table>"
    "<h4>Disks</h4><cloudx-pricing-table layout=\"{'rows': [{'header': True, 'cells': ['Type', 'Price (USD)']}, "
    "{'cells': ['Balanced', {'priceByRegion': {'uscentral1': 73}, 'decimalPlaces': 4, 'format': "
    "'%{price/730}% / GB hour'}]}, {'cells': ['Standard', {'taxonomy': 'GCP.Compute.Persistent_Disk', "
    "'format': '%{price}% per GB'}]}]}\"></cloudx-pricing-table></body></html>"
)


def google_crawler() -> WaybackPriceCrawler:
    crawler = WaybackPriceCrawler(
        CloudProvider.GCP,
        [ArchiveTarget(url="cloud.google.com/compute/all-pricing")],
        ArchiveConfig(wayback_step_months=0),
    )
    crawler.download_delay = 0
    crawler.frame_indexes["cloud.google.com/compute/all-pricing_00fad5.frame"] = frozenset(
        {"cloud.google.com/compute/all-pricing_00fad5.frame"}
    )
    return crawler


async def google_capture(crawler: WaybackPriceCrawler, timestamp: str) -> Request:
    (index,) = [request async for request in crawler.start_requests()]
    rows = [[timestamp, "https://cloud.google.com/compute/all-pricing"]]
    (capture,) = [
        item
        async for item in crawler.parse(answer(index.url, cdx(rows), dict(index.meta)))
        if isinstance(item, Request)
    ]
    return capture


async def test_the_tables_of_a_frame_are_read_at_the_capture_time_under_the_page_heading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crawler = google_crawler()
    capture = await google_capture(crawler, "20200701095842")
    asked: List[str] = []

    async def frame(url: str, timestamp: str) -> Optional[str]:
        asked.append(url)
        return FRAME

    monkeypatch.setattr(crawler, "_fetch_frame", frame)

    items = [item async for item in crawler._read_capture(answer(capture.url, FRAMED_PAGE, dict(capture.meta)))]

    found = {(fact.family, fact.price) for fact in prices(items)}
    assert asked == [
        "https://web.archive.org/web/20200701095842id_/https://cloud.google.com/compute/all-pricing_00fad5.frame"
    ]
    assert found == {("E2 machine types", Decimal("0.021811")), ("Licences", Decimal("0.10"))}
    assert all(fact.sku_key.startswith("page/compute/all-pricing/") for fact in prices(items))
    assert items[-1] == {
        crawler.PRICE_KIND_KEY: PriceFactKind.SETTLED.value,
        crawler.SETTLED_SERVICE_KEY: "cloud.google.com/compute/all-pricing",
        crawler.SETTLED_DAY_KEY: "2020-07-01",
    }
    assert crawler.price_reads[capture.url].rows == 2


async def test_a_frame_the_archive_cannot_give_leaves_the_page_prices_and_the_snapshot_settles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crawler = google_crawler()
    capture = await google_capture(crawler, "20210410210421")

    async def missing(url: str, timestamp: str) -> Optional[str]:
        return None

    monkeypatch.setattr(crawler, "_fetch_frame", missing)

    items = [item async for item in crawler._read_capture(answer(capture.url, FRAMED_PAGE, dict(capture.meta)))]

    assert [(fact.family, fact.price) for fact in prices(items)] == [("Licences", Decimal("0.10"))]
    assert items[-1][crawler.PRICE_KIND_KEY] == PriceFactKind.SETTLED.value  # type: ignore[index]


async def test_a_frame_the_capture_index_does_not_list_is_never_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    crawler = google_crawler()
    capture = await google_capture(crawler, "20200701095842")
    page = FRAMED_PAGE.replace(
        "</devsite-iframe>",
        '</devsite-iframe><devsite-iframe><iframe src="/compute/all-pricing_99beef.frame"></iframe></devsite-iframe>'
        '<devsite-iframe><iframe src="/products/calculator_77cafe.frame"></iframe></devsite-iframe>',
        1,
    )
    indexes: List[str] = []
    asked: List[str] = []

    async def ask(url: str) -> Optional[Tuple[str, str]]:
        indexes.append(url)
        rows = [["original"], ["https://cloud.google.com:443/compute/all-pricing_00fad5.frame?hl=ja"]]
        return url, json.dumps(rows)

    async def frame(url: str, timestamp: str) -> Optional[str]:
        asked.append(url)
        return FRAME

    crawler.frame_indexes.clear()
    monkeypatch.setattr(crawler, "_ask", ask)
    monkeypatch.setattr(crawler, "_fetch_frame", frame)

    for _ in range(2):
        items = [item async for item in crawler._read_capture(answer(capture.url, page, dict(capture.meta)))]

    assert len(indexes) == 2
    assert "url=cloud.google.com%2Fcompute%2Fall-pricing_&" in indexes[0]
    assert "url=cloud.google.com%2Fproducts%2Fcalculator_77cafe.frame&" in indexes[1]
    assert (
        asked
        == ["https://web.archive.org/web/20200701095842id_/https://cloud.google.com/compute/all-pricing_00fad5.frame"]
        * 2
    )
    assert ("E2 machine types", Decimal("0.021811")) in {(fact.family, fact.price) for fact in prices(items)}


@pytest.mark.parametrize(
    ("final", "drifted"),
    [
        ("https://web.archive.org/web/20200711170030id_/https://cloud-dot-devsite-v2-prod.appspot.com/x.frame", False),
        ("https://web.archive.org/web/20210410210421id_/https://cloud-dot-devsite-v2-prod.appspot.com/x.frame", True),
        ("https://cloud.google.com/x.frame", False),
    ],
)
def test_a_frame_captured_too_far_from_its_page_is_not_read(final: str, drifted: bool) -> None:
    assert google_crawler()._drifted(final, "20200701095842") is drifted


async def test_the_pricing_tables_of_the_2023_pages_are_read_as_tables() -> None:
    crawler = google_crawler()
    capture = await google_capture(crawler, "20230521000000")

    items = [item async for item in crawler._read_capture(answer(capture.url, CLOUDX_PAGE, dict(capture.meta)))]

    found = sorted((str(fact.family), fact.price, fact.currency, fact.unit) for fact in prices(items))
    assert found == [
        ("C3 standard machine types", Decimal("0.131594"), "USD", PriceUnit.HOUR),
        ("C3 standard machine types", Decimal("0.20888"), "USD", PriceUnit.HOUR),
        ("Disks", Decimal("0.1000"), "USD", PriceUnit.GIB_HOUR),
        ("E2 machine types", Decimal("0.003086"), "USD", PriceUnit.HOUR),
        ("E2 machine types", Decimal("0.03398"), "USD", PriceUnit.HOUR),
    ]
