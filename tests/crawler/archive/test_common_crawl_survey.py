from __future__ import annotations

import json
from typing import Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.archive.common_crawl.enums import CommonCrawlMeta
from crawler.archive.common_crawl_survey.crawler import CommonCrawlSurveyCrawler
from crawler.archive.wayback_survey.crawler import WaybackSurveyCrawler
from crawler.archive.wayback_survey.enums import SurveyMeta
from models.archive.config.archive_config import ArchiveConfig
from models.cloud.enums import CloudProvider

COLLINFO = "https://index.commoncrawl.org/collinfo.json"
CRAWLS = [
    {"id": f"CC-MAIN-{year}-{week}", "cdx-api": f"https://index.commoncrawl.org/CC-MAIN-{year}-{week}-index"}
    for year, week in (("2018", "05"), ("2018", "09"), ("2021", "04"))
]


@pytest.fixture
def config() -> ArchiveConfig:
    return ArchiveConfig.model_validate(
        {
            "sample": 2,
            "common_crawl": {"survey_per_year": 1, "max_captures": 3, "providers": ["huawei-cloud"]},
            "providers": {
                "huawei-cloud": [
                    {"url": "portal-intl.huaweicloud.com/api/calculator/", "match": "prefix", "kind": "source"},
                    {"url": "www.huaweicloud.com/pricing.html"},
                ],
                "civo": [{"url": "www.civo.com/pricing"}],
            },
        }
    )


def answer(url: str, body: bytes, meta: Dict[str, JsonValue], status: int = 200) -> Response:
    return Response(
        url=url, content=body, status=status, reason="OK", cookies={}, headers={}, request_headers={}, meta=meta
    )


def lines(rows: List[List[str]]) -> bytes:
    return "\n".join(json.dumps({"timestamp": stamp, "url": url}) for stamp, url in rows).encode()


async def parsed(crawler: CommonCrawlSurveyCrawler, response: Response) -> List[Union[Dict[str, JsonValue], Request]]:
    return [item async for item in crawler.parse(response)]


async def index_requests(crawler: CommonCrawlSurveyCrawler) -> List[Request]:
    (collections,) = [request async for request in crawler.start_requests()]
    found = await parsed(crawler, answer(COLLINFO, json.dumps(CRAWLS).encode(), dict(collections.meta)))
    return [item for item in found if isinstance(item, Request)]


async def test_each_target_is_asked_in_the_first_crawl_of_each_year(config: ArchiveConfig) -> None:
    crawler = CommonCrawlSurveyCrawler(config)

    requests = await index_requests(crawler)

    assert crawler.providers == [CloudProvider.HUAWEI]
    assert [(request.meta[SurveyMeta.URL], request.meta[CommonCrawlMeta.CRAWL]) for request in requests] == [
        ("portal-intl.huaweicloud.com/api/calculator/", "CC-MAIN-2018-05"),
        ("portal-intl.huaweicloud.com/api/calculator/", "CC-MAIN-2021-04"),
        ("www.huaweicloud.com/pricing.html", "CC-MAIN-2018-05"),
        ("www.huaweicloud.com/pricing.html", "CC-MAIN-2021-04"),
    ]
    assert "matchType=prefix" in requests[0].url


async def test_a_target_s_row_counts_every_crawl_once_the_last_answered(config: ArchiveConfig) -> None:
    crawler = CommonCrawlSurveyCrawler(config)
    first, last = (await index_requests(crawler))[:2]
    api = "https://portal-intl.huaweicloud.com/api/calculator/"

    early = await parsed(
        crawler,
        answer(first.url, lines([["20180120000000", api + "a"], ["20180121000000", api + "a"]]), dict(first.meta)),
    )
    late = await parsed(
        crawler,
        answer(last.url, lines([["20210120000000", api + "b"], ["20210122000000", api + "c"]]), dict(last.meta)),
    )

    assert early == []
    (row,) = late
    assert isinstance(row, dict)
    assert (row["archive"], row["kind"], row["captures"], row["first"], row["last"]) == (
        "common-crawl",
        "source",
        3,
        "2018-01-20",
        None,
    )
    assert row["years"] == [2018, 2021]
    assert row["sample"] == [api + "a", api + "b"]


async def test_a_crawl_without_capture_answers_404_and_counts_nothing(config: ArchiveConfig) -> None:
    crawler = CommonCrawlSurveyCrawler(config)
    requests = await index_requests(crawler)
    page = "https://www.huaweicloud.com/pricing.html"

    await parsed(crawler, answer(requests[2].url, b'{"message": "No Captures"}', dict(requests[2].meta), 404))
    (row,) = await parsed(crawler, answer(requests[3].url, lines([["20210301000000", page]]), dict(requests[3].meta)))

    assert isinstance(row, dict)
    assert (row["captures"], row["first"], row["last"], row["years"]) == (1, "2021-03-01", "2021-03-01", [2021])


async def test_the_internet_archive_survey_counts_the_years_of_a_source(config: ArchiveConfig) -> None:
    crawler = WaybackSurveyCrawler(config)
    meta: Dict[str, JsonValue] = {
        SurveyMeta.PROVIDER: "huawei-cloud",
        SurveyMeta.URL: "portal-intl.huaweicloud.com/api/calculator/",
        SurveyMeta.MATCH: "prefix",
        SurveyMeta.KIND: "source",
    }
    rows = [
        ["urlkey", "timestamp", "original"],
        ["a", "20190101000000", "https://portal-intl.huaweicloud.com/api/calculator/a"],
        ["b", "20230101000000", "https://portal-intl.huaweicloud.com/api/calculator/b"],
    ]

    (row,) = [
        item async for item in crawler.parse(answer("https://web.archive.org/cdx", json.dumps(rows).encode(), meta))
    ]

    assert isinstance(row, dict)
    assert (row["kind"], row["archive"], row["captures"], row["years"]) == ("source", "wayback", 2, [2019, 2023])
