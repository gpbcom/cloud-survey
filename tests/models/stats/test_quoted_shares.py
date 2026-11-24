from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Dict, List, Optional

import pytest
from pydantic import ValidationError

from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.market_report import MarketReport
from models.stats.market_share import MarketShare
from models.stats.market_statistics import MarketStatistics

SYNERGY_URL = "https://www.srgresearch.com/articles/a"
CRN_URL = "https://www.crn.com/news/cloud/2025/a"
CHART_URL = "https://srgresearch-public.s3.amazonaws.com/uploads/CIS.jpg"
AMAZON, ORACLE, IBM = MarketPlayer.AMAZON, MarketPlayer.ORACLE, MarketPlayer.IBM
BIG_THREE, MICROSOFT, GOOGLE = MarketPlayer.BIG_THREE, MarketPlayer.MICROSOFT, MarketPlayer.GOOGLE


def report(
    period: str,
    shares: List[MarketShare],
    url: str = SYNERGY_URL,
    size: Optional[float] = 100.0,
    segment: MarketSegment = MarketSegment.CLOUD_INFRASTRUCTURE,
    region: MarketRegion = MarketRegion.WORLDWIDE,
) -> MarketReport:
    return MarketReport(
        period=period,
        region=region,
        segment=segment,
        market_size_bn=size,
        shares=shares,
        source_url=url,
        title="An article",
        published=date(2025, 8, 7),
    )


def statistics(*reports: MarketReport) -> MarketStatistics:
    return MarketStatistics(source="A firm", crawled_at=datetime(2026, 11, 4, tzinfo=UTC), reports=list(reports))


def share(player: MarketPlayer, value: float, url: Optional[str] = None) -> MarketShare:
    return MarketShare(player=player, share_pct=value, source_url=url)


def shares_of(result: MarketStatistics, period: str) -> Dict[MarketPlayer, float]:
    found = next(item for item in result.reports if item.period == period)
    return {item.player: item.share_pct for item in found.shares}


class TestMergedWith:
    def test_the_players_missing_are_added_with_their_source(self) -> None:
        main = statistics(report("2025Q2", [share(AMAZON, 30)]))
        quoted = statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL)], CRN_URL, None))

        result = main.merged_with(quoted)

        (merged,) = result.reports
        assert shares_of(result, "2025Q2") == {AMAZON: 30, ORACLE: 3}
        assert merged.market_size_bn == 100, "the figures of the report stay"
        assert merged.source_url == SYNERGY_URL
        assert merged.share_of(ORACLE).source_url == CRN_URL  # type: ignore[union-attr]
        assert merged.share_of(AMAZON).source_url is None  # type: ignore[union-attr]

    def test_a_figure_of_the_firm_itself_is_never_replaced(self) -> None:
        main = statistics(report("2025Q2", [share(AMAZON, 30)]))
        quoted = statistics(report("2025Q2", [share(AMAZON, 31, CRN_URL)], CRN_URL, None))

        assert shares_of(main.merged_with(quoted), "2025Q2") == {AMAZON: 30}

    def test_a_quarter_only_the_publication_covers_gets_a_report(self) -> None:
        main = statistics(report("2025Q2", [share(AMAZON, 30)]))
        quoted = statistics(report("2026Q3", [share(ORACLE, 4, CRN_URL)], CRN_URL, None))

        result = main.merged_with(quoted)

        assert [item.period for item in result.reports] == ["2025Q2", "2026Q3"]
        assert result.reports[1].source_url == CRN_URL

    def test_merging_again_gives_the_same_result(self) -> None:
        main = statistics(report("2025Q2", [share(AMAZON, 30)]))
        quoted = statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL)], CRN_URL, None))

        once = main.merged_with(quoted)

        assert once.merged_with(quoted).reports == once.reports

    def test_a_corrected_or_withdrawn_figure_does_not_stay(self) -> None:
        main = statistics(report("2025Q2", [share(AMAZON, 30)]))
        once = main.merged_with(statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL)], CRN_URL, None)))

        corrected = once.merged_with(statistics(report("2025Q2", [share(ORACLE, 4, CRN_URL)], CRN_URL, None)))
        withdrawn = once.merged_with(statistics())

        assert shares_of(corrected, "2025Q2")[ORACLE] == 4
        assert ORACLE not in shares_of(withdrawn, "2025Q2")

    def test_a_report_made_of_quoted_shares_goes_when_they_go(self) -> None:
        quoted = statistics(report("2026Q3", [share(ORACLE, 4, CRN_URL)], CRN_URL, None))
        once = statistics().merged_with(quoted)

        assert once.reports
        assert once.merged_with(statistics()).reports == []

    def test_a_leader_inside_the_big_three_stays_inside_it(self) -> None:
        main = statistics(report("2025Q2", [share(BIG_THREE, 60)]))
        quoted = statistics(report("2025Q2", [share(AMAZON, 30, CRN_URL), share(ORACLE, 3, CRN_URL)], CRN_URL, None))

        (merged,) = main.merged_with(quoted).reports

        assert merged.share_of(AMAZON).part_of is BIG_THREE  # type: ignore[union-attr]
        assert merged.share_of(ORACLE).part_of is None  # type: ignore[union-attr]
        others = merged.others()
        assert others is not None
        assert others.share_pct == 37, "the leader is not counted twice"

    def test_the_top_level_shares_never_pass_100_percent(self) -> None:
        main = statistics(report("2025Q2", [share(AMAZON, 99)]))
        quoted = statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL), share(IBM, 1, CRN_URL)], CRN_URL, None))

        assert shares_of(main.merged_with(quoted), "2025Q2") == {AMAZON: 99, IBM: 1}

    def test_a_home_market_is_left_alone(self) -> None:
        quoted = statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL)], CRN_URL, None, region=MarketRegion.CHINA))

        assert statistics().merged_with(quoted).reports == []

    def test_europe_joins_the_reports(self) -> None:
        quoted = statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL)], CRN_URL, None, region=MarketRegion.EUROPE))

        assert [one.region for one in statistics().merged_with(quoted).reports] == [MarketRegion.EUROPE]

    def test_each_market_keeps_its_figures(self) -> None:
        quoted = statistics(
            report("2013Q2", [share(AMAZON, 28, CRN_URL)], CRN_URL, 2.25, segment=MarketSegment.PUBLIC_IAAS_PAAS)
        )

        (merged,) = statistics().merged_with(quoted).reports

        assert merged.segment is MarketSegment.PUBLIC_IAAS_PAAS

    def test_a_trusted_source_wins_over_the_next_one(self) -> None:
        first = statistics(report("2025Q2", [share(ORACLE, 3, CRN_URL)], CRN_URL, None))
        second = statistics(
            report("2025Q2", [share(ORACLE, 3.4, CHART_URL), share(IBM, 1.6, CHART_URL)], CHART_URL, None)
        )

        merged = statistics(report("2025Q2", [share(AMAZON, 30)])).merged_with(first, second)

        assert shares_of(merged, "2025Q2") == {AMAZON: 30, ORACLE: 3, IBM: 1.6}
        assert merged.reports[0].share_of(IBM).source_url == CHART_URL  # type: ignore[union-attr]

    def test_a_missing_market_size_is_filled_but_a_known_one_stays(self) -> None:
        quoted = statistics(report("2015Q2", [share(ORACLE, 2, CHART_URL)], CHART_URL, 5.59))

        filled = statistics(report("2015Q2", [share(AMAZON, 29)], size=None)).merged_with(quoted)
        kept = statistics(report("2015Q2", [share(AMAZON, 29)], size=6.0)).merged_with(quoted)

        assert filled.reports[0].market_size_bn == 5.59
        assert kept.reports[0].market_size_bn == 6.0

    def test_a_report_only_a_source_covers_keeps_its_perimeter_mark(self) -> None:
        early = report("2012Q2", [share(AMAZON, 27.2, CHART_URL)], CHART_URL, 1.53).model_copy(
            update={"methodology_break": True}
        )

        (merged,) = statistics().merged_with(statistics(early)).reports

        assert merged.methodology_break


class TestShareSource:
    def test_a_share_has_no_source_of_its_own_by_default(self) -> None:
        assert share(ORACLE, 3).source_url is None

    def test_a_source_must_be_an_address(self) -> None:
        with pytest.raises(ValidationError):
            MarketShare(player=ORACLE, share_pct=3, source_url="crn.com")
