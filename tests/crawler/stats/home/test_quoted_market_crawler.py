from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Dict, List, Type
from urllib.parse import urlparse

import pytest
from pydantic import JsonValue
from scrapling.spiders import Response

from conf import HOME_MARKETS_DIR
from crawler.exception import StatsCatalogFileError
from crawler.factory import CrawlerFactory
from crawler.stats.home.catalog_loader import StatsCatalogLoader
from crawler.stats.home.china.ai_cloud_china import AiCloudChinaCrawler
from crawler.stats.home.china.caict_china import CaictChinaCrawler
from crawler.stats.home.china.canalys_china import CanalysChinaCrawler
from crawler.stats.home.china.idc_china import IdcChinaCrawler
from crawler.stats.home.crawler import BaseQuotedMarketCrawler
from crawler.stats.home.europe.european_markets import EuropeanMarketsCrawler
from crawler.stats.home.russia.iks_russia import IksRussiaCrawler
from models.cloud.enums import MarketPlayer
from models.stats.home.quoted_catalog import QuotedCatalog

URL = "https://example.com/page"
OTHER_URL = "https://example.com/other"
CRAWLERS: List[Type[BaseQuotedMarketCrawler]] = [
    IdcChinaCrawler,
    CanalysChinaCrawler,
    CaictChinaCrawler,
    AiCloudChinaCrawler,
    IksRussiaCrawler,
    EuropeanMarketsCrawler,
]


def page(content: bytes, url: str = URL, status: int = 200) -> Response:
    return Response(
        url=url,
        content=content,
        status=status,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={"page": url},
    )


def figure(**fields: JsonValue) -> Dict[str, JsonValue]:
    base: Dict[str, JsonValue] = {
        "url": URL,
        "quotes": ["阿里云 36.7%"],
        "period": "2022H1",
        "region": "china",
        "segment": "public-iaas",
        "shares": {"alibaba": 36.7},
        "title": "A title",
        "published": "2022-06-10",
    }
    return {**base, **fields}


def crawler(*figures: Dict[str, JsonValue]) -> IdcChinaCrawler:
    return IdcChinaCrawler(catalog=QuotedCatalog.model_validate({"figures": list(figures)}))


def pdf(text: str) -> bytes:
    """Build the smallest PDF holding a line of text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body = b"%PDF-1.4\n"
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%s\nendobj\n" % (number, content)
    start = len(body)
    body += b"xref\n0 6\n0000000000 65535 f \n"
    body += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return body + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % start


class TestQuotes:
    def test_a_page_still_saying_its_words_gives_its_figures(self) -> None:
        (report,) = crawler(figure()).extract_reports(page("<p>阿里云 <b>36.7%</b></p>".encode()))

        assert report.period == "2022H1"
        assert report.published == date(2022, 6, 10)
        assert [(share.player, share.share_pct) for share in report.shares] == [(MarketPlayer.ALIBABA, 36.7)]

    def test_a_page_no_longer_saying_them_gives_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        assert list(crawler(figure()).extract_reports(page(b"<p>Nothing here</p>", status=403))) == []
        assert "no longer says" in caplog.text
        assert "403" in caplog.text

    def test_a_chinese_page_in_gb18030_is_read(self) -> None:
        assert list(crawler(figure()).extract_reports(page("<p>阿里云 36.7%</p>".encode("gb18030"))))

    def test_words_in_a_script_do_not_count(self) -> None:
        assert list(crawler(figure()).extract_reports(page("<script>阿里云 36.7%</script>".encode()))) == []

    def test_a_pdf_is_read(self) -> None:
        one = figure(quotes=["Alibaba has 36.7% of it"])
        assert list(crawler(one).extract_reports(page(pdf("Alibaba has 36.7% of it"))))

    def test_a_broken_pdf_gives_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        one = figure(quotes=["Alibaba has 36.7% of it"])
        assert list(crawler(one).extract_reports(page(b"%PDF-broken"))) == []
        assert "cannot be read" in caplog.text

    def test_a_page_of_no_figure_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        assert list(crawler(figure()).extract_reports(page(b"<p>x</p>", OTHER_URL))) == []
        assert "not in the" in caplog.text


class TestBrowser:
    async def test_a_page_marked_browser_is_requested_in_the_browser_session(self) -> None:
        reader = crawler(figure(browser=True), figure(url=OTHER_URL, period="2022H2"))

        requests = {request.url: request async for request in reader.start_requests()}

        assert requests[URL].sid == reader._browser_session_id()
        assert requests[OTHER_URL].sid != reader._browser_session_id()

    def test_the_browser_solves_a_challenge_and_starts_only_when_needed(self) -> None:
        assert IdcChinaCrawler.solve_cloudflare
        assert IdcChinaCrawler.lazy_browser


class TestReports:
    def test_a_share_inside_the_published_others_does_not_count_twice(self) -> None:
        others = figure(quotes=["Others 99%"], shares={"others": 99})
        inside = figure(url=OTHER_URL, quotes=["OVH 2.6%"], shares={"ovhcloud": 2.6}, part_of="others")
        reader = crawler(others, inside)
        list(reader.extract_reports(page(b"Others 99%")))

        (report,) = reader.extract_reports(page(b"OVH 2.6%", OTHER_URL))

        share = report.share_of(MarketPlayer.OVHCLOUD)
        assert share is not None
        assert share.part_of is MarketPlayer.OTHERS

    def test_a_second_page_only_adds_the_missing_players(self) -> None:
        second = figure(url=OTHER_URL, quotes=["Alibaba 40%, Huawei 11%"], shares={"alibaba": 40, "huawei": 11})
        reader = crawler(figure(), second)
        list(reader.extract_reports(page("阿里云 36.7%".encode())))

        (report,) = reader.extract_reports(page(b"Alibaba 40%, Huawei 11%", OTHER_URL))

        shares = {share.player: share for share in report.shares}
        assert shares[MarketPlayer.ALIBABA].share_pct == 36.7
        assert shares[MarketPlayer.ALIBABA].source_url is None
        assert shares[MarketPlayer.HUAWEI].source_url == OTHER_URL

    def test_a_band_stays_a_band(self) -> None:
        one = figure(quotes=["[20-30]%"], shares={}, bands={"amazon": [20, 30]})
        (report,) = crawler(one).extract_reports(page(b"Amazon [20-30]%"))
        (share,) = report.shares

        assert (share.share_pct, share.share_low_pct, share.share_high_pct, share.approximate) == (25, 20, 30, True)

    def test_a_revision_of_the_history_is_marked(self) -> None:
        (report,) = crawler(figure(methodology_break=True)).extract_reports(page("阿里云 36.7%".encode()))
        assert report.methodology_break

    async def test_the_crawl_starts_from_each_page_once(self) -> None:
        reader = crawler(figure(), figure(period="2022H2"))
        assert [request.url async for request in reader.start_requests()] == [URL]


class TestCatalogues:
    @pytest.mark.parametrize("kind", CRAWLERS)
    def test_each_catalogue_of_the_project_is_valid(self, kind: Type[BaseQuotedMarketCrawler]) -> None:
        catalog = kind().catalog
        assert catalog.figures
        assert not kind.robots_txt_obey

    @pytest.mark.parametrize("kind", CRAWLERS)
    def test_each_crawler_is_registered(self, kind: Type[BaseQuotedMarketCrawler]) -> None:
        assert CrawlerFactory.STATISTICS_MAP[kind.name] is kind

    def test_a_host_refusing_the_crawl_session_is_read_in_a_browser(self) -> None:
        refusing = ("omdia", "zhihu", "usinenouvelle", "usine-digitale")
        figures = [figure for kind in CRAWLERS for figure in kind().catalog.figures]
        listed = [figure for figure in figures if any(host in urlparse(figure.url).netloc for host in refusing)]
        assert listed
        assert all(figure.browser for figure in listed)

    def test_an_invalid_file_is_reported(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.yaml"
        path.write_text("figures: [{url: nowhere}]")
        with pytest.raises(StatsCatalogFileError, match="invalid"):
            StatsCatalogLoader().load(path, QuotedCatalog)

    def test_a_broken_file_is_reported(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.yaml"
        path.write_text("figures: [")
        with pytest.raises(StatsCatalogFileError, match="not valid YAML"):
            StatsCatalogLoader().load(path, QuotedCatalog)

    def test_a_missing_file_is_reported(self) -> None:
        with pytest.raises(StatsCatalogFileError, match="cannot be read"):
            StatsCatalogLoader().load(HOME_MARKETS_DIR / "nothing.yaml", QuotedCatalog)
