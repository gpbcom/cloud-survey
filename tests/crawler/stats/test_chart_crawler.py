from __future__ import annotations

from typing import Dict, List, Tuple, Union

import numpy
import pytest
from pydantic import JsonValue
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QImage
from scrapling.spiders import Request, Response

from crawler.exception import ChartCatalogFileError
from crawler.factory import CrawlerFactory
from crawler.stats.charts.chart_catalog_loader import ChartCatalogLoader
from crawler.stats.charts.crawler import SynergyChartCrawler
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.charts.chart_catalog import ChartCatalog
from models.stats.charts.chart_spec import ChartSpec
from models.stats.charts.stated_share import StatedShare
from models.stats.market_report import MarketReport

ARTICLE = "an-article"
ARTICLE_URL = f"https://www.srgresearch.com/articles/{ARTICLE}"
IMAGE = "CIS_Q217.png"
IMAGE_URL = f"https://srgresearch-public.s3.amazonaws.com/uploads/{IMAGE}"
AMAZON, IBM, ORACLE = MarketPlayer.AMAZON, MarketPlayer.IBM, MarketPlayer.ORACLE
CIS = MarketSegment.CLOUD_INFRASTRUCTURE
PUBLIC = MarketSegment.PUBLIC_IAAS_PAAS


def page(url: str, content: bytes) -> Response:
    return Response(url=url, content=content, status=200, reason="OK", cookies={}, headers={}, request_headers={})


def article(body: str = "Amazon has a 27% market share in Q1.", image: str = IMAGE) -> Response:
    html = (
        f'<html><body><div class="article"><h2>A title</h2><div>RENO, NV, May 30, 2013</div><p>{body}</p>'
        f'<img src="{IMAGE_URL.replace(IMAGE, image)}"></div></body></html>'
    )
    return page(ARTICLE_URL, html.encode())


def bars_image(width: int = 200) -> bytes:
    pixels = numpy.full((300, 400, 3), 255, numpy.uint8)
    pixels[40:60, 50 : 50 + width] = (0, 0, 200)
    data = pixels.tobytes()
    image = QImage(data, 400, 300, 1200, QImage.Format.Format_RGB888)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return buffer.data().data()


def chart(vintage: str = "2017Q2", period: str = "2017Q2", **fields: JsonValue) -> ChartSpec:
    base: Dict[str, JsonValue] = {
        "article": ARTICLE,
        "image": IMAGE,
        "vintage": vintage,
        "kind": "bars",
        "size": [400, 300],
        "period": period,
        "x_axis": [[0, 50], [30, 350]],
        "series": {"amazon": "#0000c8"},
        "rows": {"amazon": 50},
    }
    return ChartSpec.model_validate({**base, **fields})


def crawler(charts: Tuple[ChartSpec, ...] = (), stated: Tuple[StatedShare, ...] = ()) -> SynergyChartCrawler:
    return SynergyChartCrawler(catalog=ChartCatalog(charts=list(charts), stated=list(stated)))


def stated(**fields: JsonValue) -> StatedShare:
    base: Dict[str, JsonValue] = {
        "article": ARTICLE,
        "quote": "a 27% market share",
        "period": "2013Q1",
        "shares": {"amazon": 27},
    }
    return StatedShare.model_validate({**base, **fields})


class TestStatedFigures:
    def test_a_quote_the_article_says_gives_its_figures(self) -> None:
        reader = crawler(stated=(stated(segment="public-iaas-paas", market_bn=2.0),))

        (report,) = reader.extract_reports(article())

        assert (report.period, report.segment) == ("2013Q1", PUBLIC)
        assert report.share_of(AMAZON).share_pct == 27  # type: ignore[union-attr]
        assert report.share_of(AMAZON).source_url == ARTICLE_URL  # type: ignore[union-attr]
        assert report.market_size_bn == 2.0
        assert report.published.isoformat() == "2013-05-30"

    def test_a_quote_no_longer_said_gives_nothing(self, caplog: pytest.LogCaptureFixture) -> None:
        reader = crawler(stated=(stated(),))

        assert list(reader.extract_reports(article("Amazon leads the market."))) == []
        assert "no longer says" in caplog.text

    def test_an_approximate_statement_is_marked(self) -> None:
        (report,) = crawler(stated=(stated(approximate=True),)).extract_reports(article())

        assert report.share_of(AMAZON).approximate  # type: ignore[union-attr]


class TestCharts:
    def test_an_article_leads_to_its_chart_once(self) -> None:
        reader = crawler(charts=(chart(), chart(period="2016Q2")))

        assert [request.url for request in reader._article_requests(article())] == [IMAGE_URL]
        assert list(reader._article_requests(article())) == [], "once"

    def test_a_chart_gone_from_its_article_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        reader = crawler(charts=(chart(),))

        assert list(reader._article_requests(article(image="other.png"))) == []
        assert "no longer shows the chart" in caplog.text

    def test_a_chart_gives_approximate_shares_with_their_image(self) -> None:
        reader = crawler(charts=(chart(),))
        list(reader.extract_reports(article()))

        (report,) = reader.extract_reports(page(IMAGE_URL, bars_image()))

        share = report.share_of(AMAZON)
        assert share is not None
        assert share.share_pct == pytest.approx(20)
        assert share.approximate
        assert share.source_url == IMAGE_URL
        assert report.title == "A title"

    def test_the_earliest_chart_of_a_quarter_wins_whichever_is_read_first(self) -> None:
        early, late = chart(vintage="2018Q1"), chart(vintage="2024Q2", image="late.png")
        reader = crawler(charts=(early, late))

        list(reader.extract_reports(page(IMAGE_URL.replace(IMAGE, "late.png"), bars_image(300))))
        (report,) = reader.extract_reports(page(IMAGE_URL, bars_image(150)))

        assert report.share_of(AMAZON).share_pct == pytest.approx(15)  # type: ignore[union-attr]
        assert list(reader.extract_reports(page(IMAGE_URL.replace(IMAGE, "late.png"), bars_image(300)))) == []

    def test_an_earlier_chart_read_later_replaces_the_streamed_report(self) -> None:
        reader = crawler(charts=(chart(vintage="2018Q1"), chart(vintage="2024Q2", image="late.png")))
        (late,) = reader.extract_reports(page(IMAGE_URL.replace(IMAGE, "late.png"), bars_image(300)))
        assert reader._stream_report(late) is not None

        (early,) = reader.extract_reports(page(IMAGE_URL, bars_image(150)))
        streamed = reader._stream_report(early)

        assert streamed is not None, "same number of shares, a better one: the runner keeps the last version"
        assert reader._stream_report(early) is None, "nothing new"

    def test_a_stated_figure_wins_over_a_chart(self) -> None:
        reader = crawler(charts=(chart(period="2013Q1"),), stated=(stated(),))
        list(reader.extract_reports(article()))

        assert list(reader.extract_reports(page(IMAGE_URL, bars_image()))) == []
        assert reader.shares[("2013Q1", MarketRegion.WORLDWIDE, CIS, AMAZON)].share_pct == 27

    def test_a_chart_of_the_later_perimeter_wins_over_an_earlier_one(self) -> None:
        old = chart(vintage="2013Q2", period="2013Q2", perimeter=True, image="old.png")
        new = chart(vintage="2014Q2", period="2013Q2")
        reader = crawler(charts=(old, new))

        (first,) = reader.extract_reports(page(IMAGE_URL.replace(IMAGE, "old.png"), bars_image(300)))
        (second,) = reader.extract_reports(page(IMAGE_URL, bars_image(150)))

        assert first.methodology_break
        assert not second.methodology_break
        assert second.share_of(AMAZON).share_pct == pytest.approx(15)  # type: ignore[union-attr]

    def test_a_revenue_chart_gives_the_market_size(self) -> None:
        reader = crawler(charts=(chart(market_bn=2.0, x_axis=[[0, 50], [1000, 350]]),))

        (report,) = reader.extract_reports(page(IMAGE_URL, bars_image()))

        assert report.market_size_bn == 2.0

    def test_a_market_line_only_fills_the_size(self) -> None:
        pixels = numpy.full((300, 400, 3), 255, numpy.uint8)
        for x in range(50, 351):
            pixels[99:102, x] = (0, 0, 200)
        data = pixels.tobytes()
        image = QImage(data, 400, 300, 1200, QImage.Format.Format_RGB888)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        line = ChartSpec.model_validate(
            {
                "article": ARTICLE,
                "image": IMAGE,
                "vintage": "2015Q3",
                "kind": "market-line",
                "size": [400, 300],
                "first": "2013Q1",
                "last": "2013Q2",
                "x_axis": [[0, 50], [1, 350]],
                "y_axis": [[6, 40], [0, 240]],
                "market_color": "#0000c8",
            }
        )

        reports = list(crawler(charts=(line,)).extract_reports(page(IMAGE_URL, buffer.data().data())))

        assert {report.period for report in reports} == {"2013Q1", "2013Q2"}
        assert all(report.shares == [] for report in reports)
        assert reports[0].market_size_bn == pytest.approx(4.2, abs=0.1)


class TestCrawl:
    async def test_the_crawl_starts_from_the_articles(self) -> None:
        reader = crawler(charts=(chart(),), stated=(stated(article="another"),))

        requests = [request async for request in reader.start_requests()]

        assert [request.url for request in requests] == [ARTICLE_URL, ARTICLE_URL.replace(ARTICLE, "another")]

    async def test_parse_requests_the_image_and_streams_the_stated_figures(self) -> None:
        reader = crawler(charts=(chart(),), stated=(stated(),))

        items: List[Union[Dict[str, JsonValue], Request]] = [item async for item in reader.parse(article())]

        assert [item.url for item in items if isinstance(item, Request)] == [IMAGE_URL]
        assert [item["period"] for item in items if isinstance(item, dict)] == ["2013Q1"]

    async def test_parse_streams_the_readings_of_an_image(self) -> None:
        reader = crawler(charts=(chart(),))

        items = [item async for item in reader.parse(page(IMAGE_URL, bars_image()))]

        assert [item["period"] for item in items if isinstance(item, dict)] == ["2017Q2"]

    def test_it_is_registered(self) -> None:
        assert CrawlerFactory.STATISTICS_MAP["synergy-charts"] is SynergyChartCrawler


class TestCatalogue:
    def test_the_catalogue_of_the_project_is_valid(self) -> None:
        catalog = ChartCatalogLoader().load()

        assert len(catalog.charts) > 20
        assert catalog.stated
        assert catalog.articles()

    def test_an_invalid_file_is_reported(self, tmp_path: pytest.TempPathFactory) -> None:
        path = tmp_path / "charts.yaml"  # type: ignore[operator]
        path.write_text("charts: [{article: a}]", encoding="utf-8")

        with pytest.raises(ChartCatalogFileError, match="invalid"):
            ChartCatalogLoader().load(path)

    def test_a_missing_file_is_reported(self, tmp_path: pytest.TempPathFactory) -> None:
        with pytest.raises(ChartCatalogFileError, match="cannot be read"):
            ChartCatalogLoader().load(tmp_path / "missing.yaml")  # type: ignore[operator]


class TestReportsAreValid:
    def test_every_report_is_a_market_report(self) -> None:
        reader = crawler(stated=(stated(),))

        assert all(isinstance(report, MarketReport) for report in reader.extract_reports(article()))
