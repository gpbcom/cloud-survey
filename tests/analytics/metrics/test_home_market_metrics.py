from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Dict, List, Optional, Sequence
from unittest.mock import AsyncMock, MagicMock

from analytics.metrics.home.home_market_metrics import HomeMarketMetrics
from models.cloud.enums import CloudProvider, MarketPlayer, MarketRegion, MarketSegment
from models.drivers.enums import MetricSource, ProviderMetric
from models.stats.market_report import MarketReport
from models.stats.market_share import MarketShare
from models.stats.market_statistics import MarketStatistics
from models.stats.provider_revenue import ProviderRevenue

NOW = datetime(2026, 11, 4, tzinfo=UTC)


def report(
    period: str,
    players: Sequence[MarketPlayer] = (),
    segment: MarketSegment = MarketSegment.PUBLIC_IAAS,
    revenues: Sequence[ProviderRevenue] = (),
    value: float = 10.0,
) -> MarketReport:
    return MarketReport(
        period=period,
        region=MarketRegion.CHINA,
        segment=segment,
        shares=[MarketShare(player=player, share_pct=value) for player in players],
        revenues=list(revenues),
        source_url="https://example.com",
        title="A title",
        published=date(2026, 1, 1),
    )


def storage(stored: Dict[str, List[MarketReport]]) -> MagicMock:
    async def read(name: str) -> Optional[MarketStatistics]:
        if name not in stored:
            return None
        return MarketStatistics(source=name, crawled_at=NOW, reports=stored[name])

    mock = MagicMock()
    mock.statistics.read = AsyncMock(side_effect=read)
    mock.metrics.replace_source = AsyncMock(return_value=3)
    return mock


async def test_a_half_year_lands_on_its_closing_quarter() -> None:
    values = await HomeMarketMetrics().measure(storage({"idc-china": [report("2022H1", [MarketPlayer.ALIBABA])]}), NOW)

    assert [(v.provider, v.metric, v.period, v.value, v.source) for v in values] == [
        (CloudProvider.ALIBABA, ProviderMetric.CHINA_SHARE_IDC, "2022Q2", 10.0, MetricSource.HOME_MARKETS)
    ]


async def test_a_year_lands_on_its_last_quarter_and_a_quarter_stays() -> None:
    reports = [report("2022", [MarketPlayer.TENCENT]), report("2023Q2", [MarketPlayer.TENCENT])]

    values = await HomeMarketMetrics().measure(storage({"idc-china": reports}), NOW)

    assert [v.period for v in values] == ["2022Q4", "2023Q2"]


async def test_a_quarter_wins_over_the_year_closing_on_it() -> None:
    reports = [
        report("2022Q4", [MarketPlayer.TENCENT], MarketSegment.CLOUD_INFRASTRUCTURE, value=16),
        report("2022", [MarketPlayer.TENCENT], MarketSegment.CLOUD_INFRASTRUCTURE, value=15),
    ]

    (value,) = await HomeMarketMetrics().measure(storage({"canalys-china": reports}), NOW)

    assert value.value == 16


async def test_each_firm_has_its_own_metric() -> None:
    china = [report("2022", [MarketPlayer.ALIBABA])]
    canalys = [report("2022", [MarketPlayer.ALIBABA], MarketSegment.CLOUD_INFRASTRUCTURE)]

    values = await HomeMarketMetrics().measure(storage({"idc-china": china, "canalys-china": canalys}), NOW)

    assert {v.metric for v in values} == {ProviderMetric.CHINA_SHARE_IDC, ProviderMetric.CHINA_SHARE_CANALYS}


async def test_a_player_which_is_not_a_provider_and_another_segment_give_nothing() -> None:
    reports = [
        report("2022", [MarketPlayer.TOP_FIVE, MarketPlayer.KINGSOFT]),
        report("2022", [MarketPlayer.ALIBABA], MarketSegment.AI_CLOUD),
    ]

    assert await HomeMarketMetrics().measure(storage({"idc-china": reports}), NOW) == []


async def test_a_revenue_gives_its_measure() -> None:
    revenue = ProviderRevenue(player=MarketPlayer.VK, amount_bn=0.3)

    (value,) = await HomeMarketMetrics().measure(storage({"cnews-russia": [report("2020", revenues=[revenue])]}), NOW)

    assert (value.provider, value.metric, value.value) == (
        CloudProvider.VK_CLOUD,
        ProviderMetric.RUSSIA_IAAS_REVENUE,
        0.3,
    )


async def test_the_hosted_domains_of_a_provider() -> None:
    reports = [report("2010Q2", [MarketPlayer.OVHCLOUD], MarketSegment.HOSTED_DOMAINS)]

    (value,) = await HomeMarketMetrics().measure(storage({"webhosting-info": reports}), NOW)

    assert (value.provider, value.metric) == (CloudProvider.OVH, ProviderMetric.HOME_HOSTED_DOMAINS_SHARE)


async def test_a_source_never_crawled_gives_nothing_and_refresh_stores_it() -> None:
    mock = storage({})

    assert await HomeMarketMetrics().refresh(mock, NOW) == 3
    mock.metrics.replace_source.assert_awaited_once_with(MetricSource.HOME_MARKETS, [])
