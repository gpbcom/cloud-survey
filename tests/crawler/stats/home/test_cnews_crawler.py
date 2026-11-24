from __future__ import annotations

from typing import Dict, List

import pytest
from scrapling.spiders import Response

from crawler.factory import CrawlerFactory
from crawler.stats.cnews.crawler import CnewsIaasCrawler
from models.cloud.enums import MarketPlayer, MarketRegion
from models.stats.cnews.revenue_catalog import RevenueCatalog
from models.stats.market_report import MarketReport

URL = "https://www.cnews.ru/reviews/oblachnye_servisy_2021/review_table/abc"


def reader() -> CnewsIaasCrawler:
    catalog = RevenueCatalog.model_validate(
        {
            "editions": [
                {"url": URL, "title": "CNews 2021", "published": "2021-06-01"},
                {"url": URL + "2", "title": "CNews 2022", "published": "2022-06-01"},
            ],
            "names": {"selectel": "selectel", "sbercloud": "cloud-ru"},
        }
    )
    return CnewsIaasCrawler(catalog=catalog)


def ranking(header: str, rows: str, edition: int = 0) -> Response:
    body = f"<table><tr>{header}</tr>{rows}</table>"
    return Response(
        url=URL,
        content=body.encode(),
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta={"edition": edition},
    )


THOUSANDS = (
    "<th>№ 2020</th><th>Компания</th><th>Выручка от оказания услуг IaaS в 2020 г., ₽тыс., включая НДС</th>"  # noqa: RUF001
    "<th>Выручка от оказания услуг IaaS в 2019г., ₽тыс., включая НДС</th>"  # noqa: RUF001
)
MILLIONS = (
    "<th>№ 2021</th><th>Название бренда</th><th>Город</th><th>Выручка IaaS в 2021 г., млн ₽, с НДС</th>"  # noqa: RUF001
    "<th>Выручка IaaS в 2020 г., млн ₽, с НДС</th>"  # noqa: RUF001
)


def revenues(reports: List[MarketReport], year: str) -> Dict[MarketPlayer, float]:
    report = next(report for report in reports if report.period == year)
    return {revenue.player: revenue.amount_bn for revenue in report.revenues}


class TestRankings:
    def test_the_columns_are_read_by_their_headers(self) -> None:
        rows = "<tr><td>4</td><td>Selectel*</td><td>3 496 934</td><td>2 340 506</td></tr>"

        reports = list(reader().extract_reports(ranking(THOUSANDS, rows)))

        assert revenues(reports, "2020") == {MarketPlayer.SELECTEL: pytest.approx(3.496934)}
        assert revenues(reports, "2019") == {MarketPlayer.SELECTEL: pytest.approx(2.340506)}
        assert reports[0].region is MarketRegion.RUSSIA
        assert reports[0].currency == "RUB"

    def test_a_column_in_millions(self) -> None:
        rows = "<tr><td>3</td><td>Selectel</td><td>Москва</td><td>10 717</td><td>8 537</td></tr>"

        reports = list(reader().extract_reports(ranking(MILLIONS, rows)))

        assert revenues(reports, "2021") == {MarketPlayer.SELECTEL: pytest.approx(10.717)}

    def test_a_year_keeps_its_first_published_figure(self) -> None:
        crawler = reader()
        list(
            crawler.extract_reports(
                ranking(THOUSANDS, "<tr><td>4</td><td>Selectel</td><td>3 496 934</td><td>1</td></tr>")
            )
        )

        rows = "<tr><td>3</td><td>Selectel</td><td>Москва</td><td>5 001</td><td>3 422</td></tr>"
        reports = list(crawler.extract_reports(ranking(MILLIONS, rows, edition=1)))

        assert [report.period for report in reports] == ["2021"]
        assert crawler.revenues[("2020", MarketPlayer.SELECTEL)][1].amount_bn == pytest.approx(3.496934)

    def test_a_prior_year_column_fills_a_gap_and_is_marked(self) -> None:
        reports = list(
            reader().extract_reports(
                ranking(THOUSANDS, "<tr><td>6</td><td>SberCloud</td><td>2 574 000</td><td>145 000</td></tr>")
            )
        )
        report = next(report for report in reports if report.period == "2019")

        assert report.revenues[0].restated
        assert report.revenues[0].player is MarketPlayer.CLOUD_RU

    def test_a_company_not_followed_and_a_missing_figure_give_nothing(self) -> None:
        rows = (
            "<tr><td>1</td><td>Softline</td><td>10</td><td>9</td></tr>"
            "<tr><td>2</td><td>Selectel</td><td>н/д</td><td>-</td></tr>"
        )
        assert list(reader().extract_reports(ranking(THOUSANDS, rows))) == []

    def test_a_table_of_another_service_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        header = "<th>Компания</th><th>Выручка от SaaS-проектов в 2024 г., ₽ млн</th>"  # noqa: RUF001
        assert list(reader().extract_reports(ranking(header, "<tr><td>Selectel</td><td>5</td></tr>"))) == []
        assert "no IaaS revenue columns" in caplog.text

    def test_a_column_without_a_unit_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        header = "<th>Компания</th><th>Выручка IaaS в 2024 г.</th>"  # noqa: RUF001
        assert list(reader().extract_reports(ranking(header, "<tr><td>Selectel</td><td>5</td></tr>"))) == []
        assert "has no unit" in caplog.text

    def test_a_page_without_a_table_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        page = Response(
            url=URL,
            content=b"<p>x</p>",
            status=404,
            reason="",
            cookies={},
            headers={},
            request_headers={},
            meta={"edition": 0},
        )
        assert list(reader().extract_reports(page)) == []
        assert "No table" in caplog.text

    def test_a_page_of_no_edition_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        assert list(reader().extract_reports(ranking(THOUSANDS, "", edition=9))) == []
        assert "not an edition" in caplog.text


class TestCrawl:
    async def test_the_crawl_starts_from_each_edition(self) -> None:
        assert len([request async for request in reader().start_requests()]) == 2

    def test_it_ignores_robots_and_is_registered(self) -> None:
        assert not CnewsIaasCrawler.robots_txt_obey
        assert CrawlerFactory.STATISTICS_MAP["cnews-russia"] is CnewsIaasCrawler

    def test_the_catalogue_of_the_project_is_valid(self) -> None:
        catalog = CnewsIaasCrawler().catalog
        assert catalog.player_of("VK Cloud Solutions (Mail.Ru) (7)") is MarketPlayer.VK
        assert catalog.player_of("Яндекс.Облако**") is MarketPlayer.YANDEX
