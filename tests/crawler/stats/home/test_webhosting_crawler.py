from __future__ import annotations

import json
from typing import List

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.exception import CatalogueFormatError
from crawler.factory import CrawlerFactory
from crawler.stats.hosting.crawler import WebhostingInfoCrawler
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.hosting.hosting_catalog import HostingCatalog

CDX = "https://web.archive.org/cdx/search/cdx?url=x"
CAPTURE = "https://web.archive.org/web/20100116id_/http://www.webhosting.info/webhosts/tophosts/Country/CN"
OLD_LAYOUT = (
    "<table><tr><td>1</td><td>1</td><td>GANDI.NET</td><td>19.0607 %</td><td>195,298</td></tr>"
    "<tr><td>2</td><td>2</td><td>OVH.NET</td><td>9.907 %</td><td>101,508</td></tr></table>"
)
NEW_LAYOUT = "<tr><td>1</td><td>OVH.NET</td><td>41.9803 %</td><td>1,371,671</td></tr>"


def reader() -> WebhostingInfoCrawler:
    catalog = HostingCatalog.model_validate(
        {
            "countries": {"FR": "france", "CN": "china", "DE": "germany"},
            "hosts": [
                {"host": "OVH.NET", "player": "ovhcloud"},
                {"host": "HICHINA.COM", "player": "alibaba", "since": "2009-12-29", "before": "hichina"},
                {"host": "DTAG.DE", "player": "deutsche-telekom"},
                {"host": "T-ONLINE.DE", "player": "deutsche-telekom"},
            ],
        }
    )
    return WebhostingInfoCrawler(catalog=catalog)


def capture(body: str, code: str = "FR", timestamp: str = "20150103160323") -> Response:
    return Response(
        url=CAPTURE,
        content=body.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={"code": code, "timestamp": timestamp},
    )


def listing(rows: List[List[str]]) -> Response:
    content = json.dumps([["timestamp", "original"], *rows]).encode()
    return Response(url=CDX, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={})


def table(original: str = "http://www.webhosting.info:80/webhosts/tophosts/Country/FR") -> str:
    return original


async def requests_of(response: Response) -> List[Request]:
    crawler = reader()
    return [item async for item in crawler.parse(response) if isinstance(item, Request)]


class TestTables:
    def test_the_layout_of_2004_is_read(self) -> None:
        (report,) = reader().extract_reports(capture(OLD_LAYOUT, timestamp="20040609072335"))

        assert report.period == "2004Q2"
        assert report.region is MarketRegion.FRANCE
        assert report.segment is MarketSegment.HOSTED_DOMAINS
        assert [(share.player, share.share_pct) for share in report.shares] == [(MarketPlayer.OVHCLOUD, 9.907)]

    def test_the_layout_of_2015_is_read(self) -> None:
        (report,) = reader().extract_reports(capture(NEW_LAYOUT))

        assert report.period == "2015Q1"
        assert report.shares[0].share_pct == 41.9803

    def test_a_share_is_not_credited_to_a_later_owner(self) -> None:
        row = "<td>1</td><td>HICHINA.COM</td><td>15.8 %</td><td>10</td>"
        (before,) = reader().extract_reports(capture(row, "CN", "20090115000000"))
        (after,) = reader().extract_reports(capture(row, "CN", "20100115000000"))

        assert before.shares[0].player is MarketPlayer.HICHINA
        assert after.shares[0].player is MarketPlayer.ALIBABA

    def test_the_domains_of_a_player_are_summed_over_the_two_pages(self) -> None:
        crawler = reader()
        list(crawler.extract_reports(capture("<td>DTAG.DE</td><td>1.5 %</td><td>10</td>", "DE")))

        (report,) = crawler.extract_reports(capture("<td>T-ONLINE.DE</td><td>0.5 %</td><td>10</td>", "DE"))

        assert [(share.player, share.share_pct) for share in report.shares] == [(MarketPlayer.DEUTSCHE_TELEKOM, 2.0)]

    def test_no_crawled_provider_gives_nothing(self) -> None:
        assert list(reader().extract_reports(capture("<td>GANDI.NET</td><td>19 %</td><td>10</td>"))) == []

    def test_a_page_without_a_table_gives_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        assert list(reader().extract_reports(capture("<p>Service unavailable</p>"))) == []
        assert "No row" in caplog.text

    def test_a_page_of_no_country_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        assert list(reader().extract_reports(capture(NEW_LAYOUT, "XX"))) == []
        assert "not a table" in caplog.text


class TestListing:
    async def test_the_last_capture_of_each_quarter_and_page_is_read(self) -> None:
        rows = [
            ["20100102214343", table()],
            ["20100305131819", table()],
            ["20100414131403", table()],
            ["20100305000000", table() + "?pi=2&ob=RANK&oo=ASC"],
        ]

        requests = await requests_of(listing(rows))

        assert [request.url.split("/web/")[1][:8] for request in requests] == ["20100305", "20100414", "20100305"]
        assert requests[0].meta["code"] == "FR"

    @pytest.mark.parametrize("query", ["?ob=RANK&oo=DESC", "?ob=MARKET&oo=ASC", "?pi=3&ob=RANK&oo=ASC"])
    async def test_another_sort_or_a_further_page_is_left_out(self, query: str) -> None:
        assert await requests_of(listing([["20100102214343", table() + query]])) == []

    async def test_a_malformed_row_is_left_out(self) -> None:
        rows: List[JsonValue] = [["only one"], ["20100102214343", table()]]
        assert len(await requests_of(listing(rows))) == 1  # type: ignore[arg-type]

    async def test_a_listing_which_is_not_json_rows_is_refused(self) -> None:
        response = Response(url=CDX, content=b"{}", status=200, reason="OK", cookies={}, headers={}, request_headers={})
        with pytest.raises(CatalogueFormatError):
            await requests_of(response)


class TestCrawl:
    async def test_the_crawl_starts_from_a_listing_per_country(self) -> None:
        urls = [request.url async for request in reader().start_requests()]
        assert len(urls) == 3
        assert "Country/FR" in urls[0]

    def test_it_ignores_robots_and_is_registered(self) -> None:
        assert not WebhostingInfoCrawler.robots_txt_obey
        assert CrawlerFactory.STATISTICS_MAP["webhosting-info"] is WebhostingInfoCrawler

    def test_the_catalogue_of_the_project_is_valid(self) -> None:
        assert WebhostingInfoCrawler().catalog.mapping_of("OVH.NET") is not None
