from __future__ import annotations

import json
from datetime import date
from typing import Dict, List, Union
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.archive.wayback_survey.crawler import WaybackSurveyCrawler
from crawler.archive.wayback_survey.enums import SurveyMeta
from models.archive.config.archive_config import ArchiveConfig
from models.cloud.enums import CloudProvider

CDX = "https://web.archive.org/cdx/search/cdx"


@pytest.fixture
def config() -> ArchiveConfig:
    return ArchiveConfig.model_validate(
        {
            "request_delay_ms": 500,
            "max_urls": 3,
            "sample": 2,
            "providers": {
                "civo": [
                    {"url": "www.civo.com/pricing"},
                    {"url": "www.civo.com/", "match": "prefix", "contains": "pric", "kind": "api"},
                ],
                "scaleway": [{"url": "www.scaleway.com/en/pricing/"}],
            },
        }
    )


def answer(rows: List[List[str]], status: int = 200, **meta: JsonValue) -> Response:
    content = json.dumps(rows).encode() if rows else b""
    return Response(
        url=CDX, content=content, status=status, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
    )


def exact_meta() -> Dict[str, JsonValue]:
    return {
        SurveyMeta.PROVIDER: "civo",
        SurveyMeta.URL: "www.civo.com/pricing",
        SurveyMeta.MATCH: "exact",
        SurveyMeta.KIND: "page",
    }


async def parsed(crawler: WaybackSurveyCrawler, response: Response) -> List[Union[Dict[str, JsonValue], Request]]:
    return [item async for item in crawler.parse(response)]


async def test_one_cdx_query_per_target_of_the_providers_surveyed(config: ArchiveConfig) -> None:
    crawler = WaybackSurveyCrawler(config, [CloudProvider.CIVO])

    requests = [request async for request in crawler.start_requests()]

    assert len(requests) == 2
    exact, prefix = (parse_qs(urlparse(request.url).query) for request in requests)
    assert exact["url"] == ["www.civo.com/pricing"]
    assert exact["collapse"] == ["timestamp:6"]
    assert exact["filter"] == ["statuscode:200"]
    assert "matchType" not in exact
    assert prefix["matchType"] == ["prefix"]
    assert prefix["collapse"] == ["urlkey"]
    assert prefix["limit"] == ["3"]
    assert prefix["filter"] == ["statuscode:200", "original:.*pric.*"]
    assert requests[1].meta[SurveyMeta.CONTAINS] == "pric"
    assert crawler.download_delay == pytest.approx(0.5)


async def test_an_exact_target_counts_its_months(config: ArchiveConfig) -> None:
    crawler = WaybackSurveyCrawler(config)
    rows = [
        ["timestamp", "original"],
        ["20190507101010", "https://www.civo.com/pricing"],
        ["20190612000000", "https://www.civo.com/pricing"],
        ["20261008000000", "https://www.civo.com/pricing"],
    ]

    (item,) = await parsed(crawler, answer(rows, **exact_meta()))

    assert isinstance(item, dict)
    assert (item["captures"], item["first"], item["last"], item["truncated"]) == (3, "2019-05-07", "2026-10-08", False)


async def test_a_prefix_target_lists_its_urls_earliest_first(config: ArchiveConfig) -> None:
    crawler = WaybackSurveyCrawler(config)
    rows = [
        ["urlkey", "timestamp", "original"],
        ["com,civo)/pricing", "20190507000000", "https://www.civo.com/pricing"],
        ["com,civo)/blog/pricing", "20170101000000", "https://www.civo.com/blog/pricing"],
        ["com,civo)/pricing/k8s", "20210101000000", "https://www.civo.com/pricing/k8s"],
    ]
    meta = {**exact_meta(), SurveyMeta.URL: "www.civo.com/", SurveyMeta.MATCH: "prefix", SurveyMeta.CONTAINS: "pric"}

    (item,) = await parsed(crawler, answer(rows, **meta))

    assert isinstance(item, dict)
    assert (item["captures"], item["first"], item["last"], item["truncated"]) == (3, "2017-01-01", None, True)
    assert item["sample"] == ["https://www.civo.com/blog/pricing", "https://www.civo.com/pricing"]
    assert item["contains"] == "pric"


async def test_a_target_never_captured_is_reported_empty(config: ArchiveConfig) -> None:
    (item,) = await parsed(WaybackSurveyCrawler(config), answer([], **exact_meta()))

    assert isinstance(item, dict)
    assert (item["captures"], item["first"]) == (0, None)


async def test_a_failed_answer_gives_no_row(config: ArchiveConfig) -> None:
    assert await parsed(WaybackSurveyCrawler(config), answer([], status=503, **exact_meta())) == []


def test_a_malformed_timestamp_is_ignored(config: ArchiveConfig) -> None:
    crawler = WaybackSurveyCrawler(config)

    assert crawler._day("2019") is None
    assert crawler._day("20191399000000") is None
    assert crawler._day("20190507000000") == date(2019, 5, 7)
