from __future__ import annotations

from datetime import date
from typing import Dict

import pytest
from pydantic import JsonValue, ValidationError

from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.charts.chart_spec import ChartSpec
from models.stats.cnews.revenue_catalog import RevenueCatalog
from models.stats.home.quoted_catalog import QuotedCatalog
from models.stats.home.quoted_figure import QuotedFigure
from models.stats.hosting.host_mapping import HostMapping
from models.stats.market_report import MarketReport
from models.stats.market_share import MarketShare
from models.stats.provider_revenue import ProviderRevenue

URL = "https://example.com/page"


def figure(**fields: JsonValue) -> QuotedFigure:
    base: Dict[str, JsonValue] = {
        "url": URL,
        "quotes": ["Alibaba has 36.7%"],
        "period": "2022Q1",
        "region": "china",
        "segment": "public-iaas",
        "shares": {"alibaba": 36.7},
        "title": "A title",
        "published": "2022-06-10",
    }
    return QuotedFigure.model_validate({**base, **fields})


def report(*shares: MarketShare) -> MarketReport:
    return MarketReport(
        period="2024",
        region=MarketRegion.SPAIN,
        segment=MarketSegment.PUBLIC_IAAS,
        shares=list(shares),
        source_url=URL,
        title="A title",
        published=date(2026, 7, 21),
    )


class TestQuotedFigure:
    def test_a_valid_figure(self) -> None:
        assert figure().shares == {MarketPlayer.ALIBABA: 36.7}

    @pytest.mark.parametrize(
        "fields",
        [
            {"url": "ftp://example.com"},
            {"quotes": []},
            {"quotes": ["  "]},
            {"quotes": "not a list"},
            {"period": "2022-1"},
            {"region": "atlantis"},
            {"segment": "nothing"},
            {"shares": "not a mapping"},
            {"shares": {"alibaba": 101}},
            {"shares": {"nobody": 3}, "quotes": ["nobody has 3%"]},
            {"bands": "not a mapping"},
            {"bands": {"amazon": [30]}},
            {"bands": {"amazon": [40, 30]}},
            {"bands": {"amazon": [30, 140]}},
            {"market_bn": 0},
            {"currency": "CNY"},
            {"title": ""},
            {"part_of": "nobody"},
            {"browser": "sometimes"},
            {"published": "someday"},
            {"unknown": 1},
        ],
    )
    def test_an_invalid_field_is_rejected(self, fields: Dict[str, JsonValue]) -> None:
        with pytest.raises(ValidationError):
            figure(**fields)

    def test_a_share_its_quotes_do_not_state_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="do not state"):
            figure(shares={"alibaba": 36.8})

    def test_a_decimal_comma_and_a_broken_figure_are_read(self) -> None:
        assert figure(quotes=["Cloud.ru 29,7%, Selectel 11. 4%"], shares={"cloud-ru": 29.7, "selectel": 11.4}).shares

    def test_a_full_width_figure_is_read(self) -> None:
        assert figure(quotes=["达到45．5％"], shares={"alibaba": 45.5}).shares  # noqa: RUF001

    def test_a_year_and_a_half_year_are_periods(self) -> None:
        assert [figure(period=period).period for period in ("2022", "2022H1")] == ["2022", "2022H1"]

    def test_the_catalogue_lists_each_page_once(self) -> None:
        assert QuotedCatalog(figures=[figure(), figure(period="2022Q2")]).pages() == [URL]


class TestMarketReportBands:
    def test_bands_count_their_low_bound(self) -> None:
        bands = [
            MarketShare(player=player, share_pct=35, share_low_pct=30, share_high_pct=40) for player in MarketPlayer
        ]
        with pytest.raises(ValidationError):
            report(*bands)
        assert report(*bands[:3]).shares

    def test_a_published_others_share_is_kept(self) -> None:
        others = MarketShare(player=MarketPlayer.OTHERS, share_pct=29)
        leaders = [
            MarketShare(player=player, share_pct=20)
            for player in (MarketPlayer.AMAZON, MarketPlayer.MICROSOFT, MarketPlayer.GOOGLE)
        ]
        assert report(*leaders, others).others() == others

    def test_a_revenue_in_roubles(self) -> None:
        revenue = ProviderRevenue(player=MarketPlayer.VK, amount_bn=0.3)
        stored = report().model_copy(update={"revenues": [revenue], "currency": "RUB"})
        assert MarketReport.model_validate(stored.model_dump()).revenues == [revenue]

    def test_a_revenue_must_be_positive(self) -> None:
        with pytest.raises(ValidationError):
            ProviderRevenue(player=MarketPlayer.VK, amount_bn=0)


class TestHostMapping:
    def test_a_share_is_not_credited_to_a_later_owner(self) -> None:
        mapping = HostMapping(
            host="HICHINA.COM", player=MarketPlayer.ALIBABA, since=date(2009, 12, 29), before=MarketPlayer.HICHINA
        )
        assert mapping.player_on(date(2009, 1, 1)) is MarketPlayer.HICHINA
        assert mapping.player_on(date(2010, 1, 1)) is MarketPlayer.ALIBABA

    def test_a_host_owned_all_along(self) -> None:
        assert (
            HostMapping(host="OVH.NET", player=MarketPlayer.OVHCLOUD).player_on(date(2004, 1, 1))
            is MarketPlayer.OVHCLOUD
        )

    @pytest.mark.parametrize("host", ["ovh.net", "OVH", 3])
    def test_an_invalid_host_is_rejected(self, host: JsonValue) -> None:
        with pytest.raises(ValidationError):
            HostMapping.model_validate({"host": host, "player": "ovhcloud"})


class TestRevenueCatalog:
    def test_a_name_with_its_footnote_is_found(self) -> None:
        catalog = RevenueCatalog(names={"selectel": MarketPlayer.SELECTEL})
        assert catalog.player_of("Selectel**") is MarketPlayer.SELECTEL
        assert catalog.player_of("Softline") is None

    def test_a_name_must_be_in_lower_case(self) -> None:
        with pytest.raises(ValidationError):
            RevenueCatalog.model_validate({"names": {"Selectel": "selectel"}})


class TestChartSpecPeriods:
    def spec(self, periods: JsonValue) -> ChartSpec:
        return ChartSpec.model_validate(
            {
                "article": "an-article",
                "image": "chart.jpg",
                "vintage": "2025Q2",
                "kind": "trend",
                "size": [100, 100],
                "region": "europe",
                "stroke": 34,
                "periods": periods,
            }
        )

    def test_an_axis_of_years_lists_them(self) -> None:
        assert self.spec(["2017", "2025H1"]).quarters() == ["2017", "2025H1"]

    def test_an_invalid_period_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            self.spec(["later"])
