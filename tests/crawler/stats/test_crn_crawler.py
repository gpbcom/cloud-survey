from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pytest
from scrapling.spiders import Request, Response

from crawler.exception import CatalogueFormatError
from crawler.stats.crn import CrnMarketShareCrawler
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.market_report import MarketReport

URL = "https://www.crn.com/news/cloud/2025/cloud-market-share-q2-2025"
ORACLE, IBM, ALIBABA = MarketPlayer.ORACLE, MarketPlayer.IBM, MarketPlayer.ALIBABA
TENCENT, HUAWEI = MarketPlayer.TENCENT, MarketPlayer.HUAWEI
AMAZON, GOOGLE = MarketPlayer.AMAZON, MarketPlayer.GOOGLE


def page(url: str, content: str) -> Response:
    return Response(
        url=url, content=content.encode(), status=200, reason="OK", cookies={}, headers={}, request_headers={}
    )


def article(
    paragraphs: List[str],
    title: str = "Cloud Market Share Q2 2025: Microsoft Dips",
    published: str = "August 7, 2025, 10:00 AM EDT",
    url: str = URL,
) -> Response:
    body = "".join(item if item.startswith("<") else f"<p>{item}</p>" for item in paragraphs)
    html = (
        f'<html><head><meta name="publisheddate" content="{published}"></head>'
        f"<body><h1>{title}</h1><main>{body}</main></body></html>"
    )
    return page(url, html)


def read(paragraphs: List[str], title: Optional[str] = None) -> Dict[Tuple[str, MarketPlayer], float]:
    crawler = CrnMarketShareCrawler()
    response = article(paragraphs, title) if title else article(paragraphs)
    list(crawler.extract_reports(response))
    return {key: share.share_pct for key, share in crawler.shares.items()}


class TestReadingAnArticle:
    def test_the_dated_lines_of_a_section_give_each_quarter(self) -> None:
        shares = read(
            [
                "<p><strong>No. 5: Oracle</strong></p>",
                "<p><strong>Q2 2025 Market Share: 3 percent</strong></p>",
                "<p><strong>Q1 2025 Market Share: 3 percent</strong></p>",
                "<p><strong>Q2 2024 Market Share: 2 percent</strong></p>",
            ]
        )

        assert shares == {("2025Q2", ORACLE): 3, ("2025Q1", ORACLE): 3, ("2024Q2", ORACLE): 2}

    def test_a_section_heading_can_be_a_title(self) -> None:
        shares = read(["<h2>No. 3: Google Cloud</h2>", "<p>Q2 2025 Market Share: 16 percent</p>"])

        assert shares == {("2025Q2", GOOGLE): 16}

    def test_a_section_states_its_share_without_naming_its_player(self) -> None:
        shares = read(
            [
                "<p><strong>No. 5: IBM</strong></p>",
                "The Armonk, N.Y.-based technology conglomerate won 3 percent of the global market, down from "
                "4 percent share year over year.",
            ]
        )

        assert shares == {("2025Q2", IBM): 3}, "the share of the quarter, not the year-earlier one"

    @pytest.mark.parametrize(
        "line",
        [
            "IBM: 2 percent",
            "IBM Market Share: 2 Percent",
            "IBM Market Share Q2 2025: 2%",
            "IBM Q2 2025 Market Share: 2 Percent",
        ],
    )
    def test_the_lines_of_the_other_leaders(self, line: str) -> None:
        assert read([line]) == {("2025Q2", IBM): 2}

    def test_a_stated_quarter_is_taken_as_written(self) -> None:
        assert read(["Tencent Market Share Q4 2022: 2%"]) == {("2022Q4", TENCENT): 2}

    def test_a_sentence_gives_its_share_to_each_name_before_it(self) -> None:
        shares = read(
            ["Chinese IT giants Huawei and Tencent also achieved about 2 percent market share in the quarter."]
        )

        assert shares == {("2025Q2", HUAWEI): 2, ("2025Q2", TENCENT): 2}

    def test_the_combined_share_of_the_leaders_is_not_the_share_of_each(self, caplog: pytest.LogCaptureFixture) -> None:
        shares = read(["AWS, Microsoft and Google accounted for and won 65 percent of the worldwide market."])

        assert shares == {}
        assert "not plausible" not in caplog.text, "not a figure to warn about"

    def test_an_implausible_share_is_left_out(self) -> None:
        assert read(["Oracle: 60 percent"]) == {}

    def test_each_clause_keeps_its_own_share(self) -> None:
        shares = read(["Tencent tied for sixth place at 3 percent market share, then Oracle at 2 percent share."])

        assert shares == {("2025Q2", TENCENT): 3, ("2025Q2", ORACLE): 2}

    def test_the_list_of_those_with_one_percent(self) -> None:
        shares = read(
            ["The other cloud companies with a market share of around 1 percent include Akamai, IBM and Snowflake."]
        )

        assert shares == {("2025Q2", IBM): 1}

    def test_the_list_keeps_the_quarter_it_states(self) -> None:
        shares = read(["The other vendors that had a global cloud market share of 1 percent for Q4 2024 were IBM."])

        assert shares == {("2024Q4", IBM): 1}

    @pytest.mark.parametrize(
        "sentence",
        [
            "Oracle has hovered around 3 percent global share for the past several years.",
            "Alibaba has consistently won 4 percent market share for the past several years.",
            "All three companies won around 2 percent share of the global market.",
            "Oracle reported total cloud revenue of $6.7 billion, up 27 percent year over year.",
            "CRM giant Salesforce won 3 percent share of the market.",
            "Alibaba holds a significant market share, with 33 percent in China.",
        ],
    )
    def test_nothing_is_read_from_a_past_level_a_pronoun_or_another_figure(self, sentence: str) -> None:
        assert read([sentence]) == {}, "a quarter stays empty rather than guessed"

    def test_an_approximate_share_is_marked(self) -> None:
        crawler = CrnMarketShareCrawler()
        list(crawler.extract_reports(article(["Both Oracle and Tencent won approximately 2 percent share."])))

        assert crawler.shares[("2025Q2", ORACLE)].approximate
        list(crawler.extract_reports(article(["IBM: 2 percent"])))
        assert not crawler.shares[("2025Q2", IBM)].approximate

    def test_a_year_missing_from_the_title_comes_from_the_text(self) -> None:
        shares = read(
            ["IBM won 3 percent share in the second quarter of 2024.", "Oracle: 2 percent"],
            title="Cloud Market Share In Q2: Microsoft Drops",
        )

        assert shares == {("2024Q2", IBM): 3, ("2024Q2", ORACLE): 2}

    def test_an_article_about_no_quarter_gives_nothing(self) -> None:
        assert read(["Oracle: 3 percent"], title="Hyper-scale cloud providers gained share") == {}

    def test_a_report_carries_its_article(self) -> None:
        crawler = CrnMarketShareCrawler()

        (report,) = crawler.extract_reports(article(["Oracle: 3 percent"]))

        assert isinstance(report, MarketReport)
        assert (report.period, report.region, report.segment) == (
            "2025Q2",
            MarketRegion.WORLDWIDE,
            MarketSegment.CLOUD_INFRASTRUCTURE,
        )
        assert report.source_url == URL
        assert report.title == "Cloud Market Share Q2 2025: Microsoft Dips"
        assert report.published.isoformat() == "2025-08-07"
        assert report.shares[0].source_url == URL

    def test_an_unreadable_date_is_a_format_error(self) -> None:
        with pytest.raises(CatalogueFormatError):
            list(CrnMarketShareCrawler().extract_reports(article(["Oracle: 3 percent"], published="soon")))


class TestSeveralArticles:
    def test_the_article_of_a_quarter_wins_over_what_another_says_of_it(self) -> None:
        crawler = CrnMarketShareCrawler()
        later = article(
            [
                "<p><strong>No. 5: Oracle</strong></p>",
                "Q2 2025 Market Share: 3 percent",
                "Q1 2025 Market Share: 2 percent",
            ]
        )
        own = article(["Oracle: 4 percent"], title="Cloud Market Share Q1 2025", url=f"{URL}-q1")

        list(crawler.extract_reports(later))
        list(crawler.extract_reports(own))

        assert crawler.shares[("2025Q1", ORACLE)].share_pct == 4
        assert crawler.shares[("2025Q1", ORACLE)].source_url == f"{URL}-q1"

    def test_it_also_wins_when_read_first(self) -> None:
        crawler = CrnMarketShareCrawler()
        own = article(["Oracle: 4 percent"], title="Cloud Market Share Q1 2025", url=f"{URL}-q1")
        later = article(
            [
                "<p><strong>No. 5: Oracle</strong></p>",
                "Q2 2025 Market Share: 3 percent",
                "Q1 2025 Market Share: 2 percent",
            ]
        )

        list(crawler.extract_reports(own))
        list(crawler.extract_reports(later))

        assert crawler.shares[("2025Q1", ORACLE)].share_pct == 4

    def test_a_report_gathers_every_article_of_its_quarter(self) -> None:
        crawler = CrnMarketShareCrawler()

        list(crawler.extract_reports(article(["Oracle: 3 percent"])))
        (report,) = crawler.extract_reports(article(["IBM: 2 percent"], url=f"{URL}-b"))

        assert {share.player for share in report.shares} == {ORACLE, IBM}

    def test_the_own_article_read_later_replaces_the_streamed_report(self) -> None:
        crawler = CrnMarketShareCrawler()
        (quoted,) = crawler.extract_reports(
            article(["Oracle Market Share Q1 2025: 2 percent"], title="Cloud Market Share Q2 2025")
        )
        assert crawler._stream_report(quoted) is not None

        (own,) = crawler.extract_reports(article(["Oracle: 3 percent"], title="Cloud Market Share Q1 2025"))
        streamed = crawler._stream_report(own)

        assert streamed is not None, "same number of shares, a better one: the runner keeps the last version"
        assert own.share_of(ORACLE).share_pct == 3  # type: ignore[union-attr]
        assert crawler._stream_report(own) is None, "nothing new"


class TestDiscovery:
    def test_the_index_leads_to_the_cloud_news_sitemaps_only(self) -> None:
        crawler = CrnMarketShareCrawler()
        index = page(
            crawler.SITEMAP_URL,
            "<sitemapindex><sitemap><loc>https://www.crn.com/cloud-news-sitemap.xml</loc></sitemap>"
            "<sitemap><loc>https://www.crn.com/cloud-news-storage-sitemap.xml</loc></sitemap>"
            "<sitemap><loc>https://www.crn.com/security-storage-sitemap.xml</loc></sitemap></sitemapindex>",
        )

        requests = list(crawler._sitemap_requests(index))

        assert [request.url for request in requests] == [
            "https://www.crn.com/cloud-news-sitemap.xml",
            "https://www.crn.com/cloud-news-storage-sitemap.xml",
        ]
        assert all(isinstance(request, Request) for request in requests)

    def test_a_sitemap_leads_to_the_quarterly_articles_only_and_once(self) -> None:
        crawler = CrnMarketShareCrawler()
        wanted = "https://www.crn.com/news/cloud/2026/cloud-market-share-q2-2026-google-gains-share"
        older = "https://www.crn.com/news/cloud/aws-microsoft-google-s-cloud-market-share-q1-2023"
        sitemap = page(
            "https://www.crn.com/cloud-news-sitemap.xml",
            f"<urlset><url><loc>{wanted}</loc></url><url><loc>{older}</loc></url>"
            "<url><loc>https://www.crn.com/news/cloud/2026/aws-earnings</loc></url>"
            "<url><loc>https://www.crn.com/news/networking/cloud-market-share-switches</loc></url></urlset>",
        )

        assert [request.url for request in crawler._sitemap_requests(sitemap)] == [wanted, older]
        assert list(crawler._sitemap_requests(sitemap)) == [], "once"

    async def test_parse_follows_a_sitemap_and_streams_an_article(self) -> None:
        crawler = CrnMarketShareCrawler()
        sitemap = page(crawler.SITEMAP_URL, "<x><loc>https://www.crn.com/cloud-news-sitemap.xml</loc></x>")

        followed = [item async for item in crawler.parse(sitemap)]
        streamed = [item async for item in crawler.parse(article(["Oracle: 3 percent"]))]

        assert [item.url for item in followed if isinstance(item, Request)] == [
            "https://www.crn.com/cloud-news-sitemap.xml"
        ]
        assert [item["period"] for item in streamed if isinstance(item, dict)] == ["2025Q2"]
