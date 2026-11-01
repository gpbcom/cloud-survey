from __future__ import annotations

import json
from typing import Dict, List, Union

from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.archive.aws_versions.crawler import AwsVersionSurveyCrawler
from crawler.archive.aws_versions.enums import AwsVersionMeta
from models.archive.config.archive_config import ArchiveConfig

OFFERS = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json"


def document(url: str, body: Dict[str, JsonValue], status: int = 200, **meta: JsonValue) -> Response:
    return Response(
        url=url,
        content=json.dumps(body).encode(),
        status=status,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta=meta,
    )


async def parsed(crawler: AwsVersionSurveyCrawler, response: Response) -> List[Union[Dict[str, JsonValue], Request]]:
    return [item async for item in crawler.parse(response)]


async def test_the_offer_index_leads_to_each_version_index() -> None:
    crawler = AwsVersionSurveyCrawler(ArchiveConfig())
    (start,) = [request async for request in crawler.start_requests()]
    offers = {
        "offers": {
            "AmazonEC2": {"versionIndexUrl": "/offers/v1.0/aws/AmazonEC2/index.json"},
            "broken": {"offerCode": "broken"},
        }
    }

    requests = await parsed(crawler, document(OFFERS, offers, **dict(start.meta)))

    assert start.url == OFFERS
    assert [request.url for request in requests if isinstance(request, Request)] == [
        "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/index.json"
    ]
    assert isinstance(requests[0], Request)
    assert requests[0].meta[AwsVersionMeta.OFFER] == "AmazonEC2"


async def test_a_version_index_is_summarized() -> None:
    crawler = AwsVersionSurveyCrawler(ArchiveConfig())
    versions = {
        "versions": {
            "20151209144527": {"versionEffectiveBeginDate": "2015-12-01T00:00:00Z"},
            "20261029175634": {"versionEffectiveBeginDate": "2026-10-01T00:00:00Z"},
            "20160101000000": {"versionEffectiveBeginDate": ""},
        }
    }

    (item,) = await parsed(crawler, document(OFFERS, versions, **{AwsVersionMeta.OFFER: "AmazonEC2"}))

    assert item == {
        "offer": "AmazonEC2",
        "versions": 3,
        "first": "2015-12-01",
        "last": "2026-10-01",
        "history": [
            {"version": "20151209144527", "begins": "2015-12-01"},
            {"version": "20261029175634", "begins": "2026-10-01"},
        ],
    }
    assert crawler.offers == 1


async def test_a_failed_index_gives_nothing() -> None:
    crawler = AwsVersionSurveyCrawler(ArchiveConfig())

    assert await parsed(crawler, document(OFFERS, {}, status=503, **{AwsVersionMeta.OFFER: "AmazonEC2"})) == []
