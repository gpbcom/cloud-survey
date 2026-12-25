from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pytest
from pydantic import JsonValue
from scrapling.spiders import Response

from crawler.archive.wayback_prices.crawler import WaybackPriceCrawler
from crawler.archive.wayback_prices.enums import WaybackPriceMeta
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.cloud.enums import CloudProvider, PriceModel, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice

FIXTURES = Path(__file__).parents[3] / "fixtures" / "archive"
ORIGINAL = "https://www.aliyun.com/price/detail/ecs"
SERVICE = "www.aliyun.com/price/detail/ecs"
TIMESTAMP = "20261220080210"
CAPTURE = f"https://web.archive.org/web/{TIMESTAMP}id_/{ORIGINAL}"

type Expected = Tuple[str, Decimal, PriceUnit, Decimal, Optional[str], Optional[Decimal], Optional[Decimal]]


@pytest.fixture
def crawler() -> WaybackPriceCrawler:
    target = ArchiveTarget(url="www.aliyun.com/price/", match="prefix")
    return WaybackPriceCrawler(CloudProvider.ALIBABA, [target], ArchiveConfig(request_delay_ms=500))


def read(crawler: WaybackPriceCrawler, body: bytes) -> List[ServicePrice]:
    meta: Dict[str, JsonValue] = {
        WaybackPriceMeta.STAGE: WaybackPriceMeta.CAPTURE.value,
        WaybackPriceMeta.TIMESTAMP: TIMESTAMP,
        WaybackPriceMeta.ORIGINAL: ORIGINAL,
        WaybackPriceMeta.SERVICE: SERVICE,
    }
    capture = Response(
        url=CAPTURE, content=body, status=200, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
    )
    return crawler._capture_prices(capture)


def test_the_embedded_price_tables_of_a_detail_page_give_keyed_prices(crawler: WaybackPriceCrawler) -> None:
    found = {fact.sku_key: fact for fact in read(crawler, (FIXTURES / "aliyun-detail-ecs-trimmed.html").read_bytes())}

    expected: List[Expected] = [
        # Instances: series I by vCPU and memory, then the families of series II and III (`n/a` cells left out).
        ("aliyun/instances/cn-qingdao/windows/ecs-1/non-io/ecs.t1.small/0", Decimal("0.13"), PriceUnit.HOUR,
         Decimal(1), "ecs.t1.small", Decimal(1), Decimal(1)),
        ("aliyun/instances/cn-qingdao/windows/ecs-1/non-io/ecs.t1.small/1", Decimal(30), PriceUnit.MONTH,
         Decimal(1), "ecs.t1.small", Decimal(1), Decimal(1)),
        ("aliyun/instances/cn-qingdao/windows/ecs-1/non-io/ecs.s1.small/0", Decimal("0.25"), PriceUnit.HOUR,
         Decimal(1), "ecs.s1.small", Decimal(1), Decimal(2)),
        ("aliyun/instances/cn-qingdao/windows/ecs-1/non-io/ecs.s1.small/1", Decimal(66), PriceUnit.MONTH,
         Decimal(1), "ecs.s1.small", Decimal(1), Decimal(2)),
        ("aliyun/instances/cn-qingdao/windows/ecs-2/io/ecs.n1.tiny/0", Decimal("0.19"), PriceUnit.HOUR,
         Decimal(1), "ecs.n1.tiny", Decimal(1), Decimal(1)),
        ("aliyun/instances/cn-qingdao/windows/ecs-2/io/ecs.n1.tiny/1", Decimal(56), PriceUnit.MONTH,
         Decimal(1), "ecs.n1.tiny", Decimal(1), Decimal(1)),
        ("aliyun/instances/cn-qingdao/windows/ecs-2/io/ecs.n1.small/0", Decimal("0.28"), PriceUnit.HOUR,
         Decimal(1), "ecs.n1.small", Decimal(1), Decimal(2)),
        ("aliyun/instances/cn-qingdao/windows/ecs-2/io/ecs.n1.small/1", Decimal(80), PriceUnit.MONTH,
         Decimal(1), "ecs.n1.small", Decimal(1), Decimal(2)),
        ("aliyun/instances/ap-northeast-1/windows/ecs-3/io/ecs.n4.small/0", Decimal("0.31"), PriceUnit.HOUR,
         Decimal(1), "ecs.n4.small", Decimal(1), Decimal(2)),
        ("aliyun/instances/ap-northeast-1/windows/ecs-3/io/ecs.n4.small/1", Decimal(187), PriceUnit.MONTH,
         Decimal(1), "ecs.n4.small", Decimal(1), Decimal(2)),
        # Disks: per their size, monthly and hourly.
        ("aliyun/disks/cn-qingdao/system40G/cloud/month", Decimal("10.8"), PriceUnit.GIB_MONTH, Decimal(40),
         None, None, None),
        ("aliyun/disks/cn-qingdao/system40G/cloud/hour", Decimal("0.0152"), PriceUnit.GIB_HOUR, Decimal(40),
         None, None, None),
        ("aliyun/disks/cn-qingdao/system40G/cloud_ssd/month", Decimal(40), PriceUnit.GIB_MONTH, Decimal(40),
         None, None, None),
        ("aliyun/disks/cn-qingdao/system40G/cloud_ssd/hour", Decimal("0.056"), PriceUnit.GIB_HOUR, Decimal(40),
         None, None, None),
        ("aliyun/disks/cn-qingdao/data1G/cloud_ssd/month", Decimal(1), PriceUnit.GIB_MONTH, Decimal(1),
         None, None, None),
        ("aliyun/disks/cn-qingdao/data1G/cloud_ssd/hour", Decimal("0.0014"), PriceUnit.GIB_HOUR, Decimal(1),
         None, None, None),
        ("aliyun/disks/cn-qingdao/system1G/cloud_ssd/month", Decimal(1), PriceUnit.GIB_MONTH, Decimal(1),
         None, None, None),
        ("aliyun/disks/cn-qingdao/system1G/cloud_ssd/hour", Decimal("0.0014"), PriceUnit.GIB_HOUR, Decimal(1),
         None, None, None),
        # Bandwidth: a fixed bandwidth by the month, the Mbps over 5 (tiered), by the hour, and the traffic.
        ("aliyun/bandwidth/cn-qingdao/Month/1", Decimal("20.7"), PriceUnit.UNIT_MONTH, Decimal(1),
         None, None, None),
        ("aliyun/bandwidth/cn-qingdao/Month/6+", Decimal(72), PriceUnit.UNIT_MONTH, Decimal(1), None, None, None),
        ("aliyun/bandwidth/cn-qingdao/Hour/1-5", Decimal("0.05625"), PriceUnit.UNIT_HOUR, Decimal(1),
         None, None, None),
        ("aliyun/bandwidth/cn-qingdao/Hour/6+", Decimal("0.225"), PriceUnit.UNIT_HOUR, Decimal(1), None, None, None),
        ("aliyun/bandwidth/cn-qingdao/GB/1", Decimal("0.72"), PriceUnit.GIB, Decimal(1), None, None, None),
    ]  # fmt: skip

    assert {
        key: (fact.price, fact.unit, fact.unit_factor, fact.instance_type, fact.vcpu, fact.memory_gib)
        for key, fact in found.items()
    } == {key: tuple(values) for key, *values in expected}
    assert {(fact.currency, fact.model, fact.term, fact.service) for fact in found.values()} == {
        ("CNY", PriceModel.ON_DEMAND, PriceTerm.NONE, SERVICE)
    }
    assert {(fact.source_kind, fact.source_url, fact.captured) for fact in found.values()} == {
        (PriceSourceKind.WAYBACK, CAPTURE, date(2026, 12, 20))
    }


def test_the_attributes_and_tiers_of_the_embedded_prices_follow_the_live_crawl(
    crawler: WaybackPriceCrawler,
) -> None:
    found = {fact.sku_key: fact for fact in read(crawler, (FIXTURES / "aliyun-detail-ecs-trimmed.html").read_bytes())}

    instance = found["aliyun/instances/cn-qingdao/windows/ecs-2/io/ecs.n1.tiny/0"]
    step = found["aliyun/disks/cn-qingdao/system1G/cloud_ssd/month"]
    monthly, hourly = found["aliyun/bandwidth/cn-qingdao/Month/6+"], found["aliyun/bandwidth/cn-qingdao/Hour/1-5"]

    assert (instance.family, instance.region, instance.os, instance.attributes) == (
        "instances",
        "cn-qingdao",
        "windows",
        {"group": "ecs-2/io"},
    )
    assert instance.unit_raw == "包量 (元/小时)"
    assert (step.family, step.attributes, step.tier_start) == (
        "disks",
        {"category": "cloud_ssd", "use": "system"},
        Decimal(40),
    )
    assert (monthly.family, monthly.tier_start, monthly.tier_end, monthly.unit_raw) == (
        "bandwidth",
        Decimal(5),
        None,
        "元 / Mbps / 月",
    )
    assert monthly.attributes == {"mbps": "6+", "formula": "112.5+ (n-5)*72"}
    assert (hourly.tier_start, hourly.tier_end) == (Decimal(0), Decimal(5))


def test_every_price_cell_of_the_saved_ecs_detail_page_is_read_once(crawler: WaybackPriceCrawler) -> None:
    found = read(crawler, (FIXTURES / "aliyun-detail-ecs-2026.html").read_bytes())

    # Counted on the page's JSON: the cells holding an amount (or a formula), the `n/a` ones left out.
    assert Counter(fact.family for fact in found) == {"instances": 2144, "disks": 228, "bandwidth": 116}
    assert len({fact.sku_key for fact in found}) == len(found)
    assert {fact.region for fact in found} == {
        "cn-qingdao",
        "cn-beijing",
        "cn-hangzhou",
        "cn-shanghai",
        "cn-shenzhen",
        "cn-hongkong",
        "ap-southeast-1",
        "us-west-1",
        "us-east-1",
        "eu-central-1",
        "ap-northeast-1",
        "me-east-1",
        "ap-southeast-2",
    }
    # The disks, the bandwidth and the 40 vCPU `sn2` rows (a size the family never had: no instance type named).
    assert sum(fact.instance_type is None for fact in found) == 228 + 116 + 20


@pytest.mark.parametrize(
    "script",
    [
        "var PRICE_ARRAY_CONFIG = [{broken",
        '<textarea class="schemaData">{"priceArray": </textarea>',
    ],
)
def test_unreadable_embedded_data_leaves_the_page_tables(crawler: WaybackPriceCrawler, script: str) -> None:
    page = (
        f"<html><body><script>{script}</script><h3>Instances</h3><table><tr><th>Type</th><th>Price</th></tr>"
        "<tr><td>small</td><td>$0.10 per hour</td></tr></table></body></html>"
    )

    (fact,) = read(crawler, page.encode())

    assert fact.sku_key.startswith("page/price/detail/ecs/")
    assert fact.price == Decimal("0.10")
