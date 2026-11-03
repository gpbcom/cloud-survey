from __future__ import annotations

import math
from datetime import date
from typing import List

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.help_loader import PricingHelpLoader
from analytics.pricing.pricing_analysis import PricingAnalysis
from models.archive.history.key_reset import KeyReset
from models.archive.history.price_history import PriceHistory
from models.cloud.enums import CloudProvider, GeoBloc
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.data.change_month import ChangeMonth
from models.pricing.data.coverage_count import CoverageCount
from models.pricing.data.monthly_value import MonthlyValue
from models.pricing.data.pricing_data import PricingData
from models.pricing.enums import LeftOutReason, PricingCard, PricingColumn, PricingControl, PricingFinding

AWS, AZURE, OVH = CloudProvider.AWS, CloudProvider.AZURE, CloudProvider.OVH


def month_end(index: int) -> date:
    year, month = 2020 + index // 12, index % 12 + 1
    following = date(year + month // 12, month % 12 + 1, 1)
    return date.fromordinal(following.toordinal() - 1)


def series(provider: CloudProvider, prices: List[float]) -> List[MonthlyValue]:
    return [
        MonthlyValue(provider=provider, month=month_end(index), value=price, count=5)
        for index, price in enumerate(prices)
    ]


@pytest.fixture
def config() -> PricingConfig:
    return PricingConfig.model_validate(
        {
            "compute": {"systems": ["linux"]},
            "eu_regions": ["eu-%"],
            "events": [{"key": "data-act", "day": "2021-01-01", "title": "Data Act"}],
            "event_window_months": 6,
            "min_months": 24,
        }
    )


@pytest.fixture
def data() -> PricingData:
    aws = [0.10 * math.exp(-0.01 * index + 0.02 * math.sin(index)) for index in range(30)]
    azure = [0.12 * math.exp(-0.01 * index + 0.02 * math.sin(index - 1)) for index in range(30)]
    egress = [
        MonthlyValue(provider=AWS, month=month_end(index), value=price, region=region)
        for index in range(6, 18)
        for region, price in (("eu-west-1", 0.09 if index < 12 else 0.05), ("us-east-1", 0.09))
    ]
    return PricingData(
        coverage=[
            CoverageCount(provider=AWS, products=200, priced=150, stated=20),
            CoverageCount(provider=OVH, products=100, priced=50, stated=40),
        ],
        compute=[*series(AWS, aws), *series(AZURE, azure), *series(OVH, [0.2, 0.2])],
        egress=egress,
        changes=[
            ChangeMonth(provider=AWS, month=date(2020, 3, 1), increases=1, decreases=4, median=-0.1),
            ChangeMonth(provider=AWS, month=date(2026, 10, 1), increases=0, decreases=300, median=-0.01),
        ],
        free_tiers={AWS: 12},
    )


@pytest.fixture
def history() -> PriceHistory:
    return PriceHistory(key_resets=[KeyReset.model_validate({"since": "2026-10-29", "reason": "new keys"})])


def test_the_indicators_of_each_provider_and_bloc(
    config: PricingConfig, data: PricingData, history: PriceHistory
) -> None:
    report = PricingAnalysis(config, history).run(data)

    aws, ovh = report.of(AWS), report.of(OVH)
    assert aws is not None
    assert ovh is not None
    assert (aws.priced, aws.quote, aws.free_tiers) == (0.75, 0.1, 12)
    assert aws.compute == pytest.approx(data.compute[29].value)
    assert (aws.egress, aws.regions) == (pytest.approx(0.07), 2)
    eu = next(row for row in report.blocs if row.bloc is GeoBloc.EUROPEAN_UNION)
    assert (eu.providers, eu.products, eu.priced) == (1, 100, 0.5)
    assert report.month == month_end(29)


def test_the_compute_index_starts_at_100(config: PricingConfig, data: PricingData, history: PriceHistory) -> None:
    report = PricingAnalysis(config, history).run(data)

    points = report.series(AWS)
    assert points[0].value == pytest.approx(100)
    assert points[-1].value == pytest.approx(100 * data.compute[29].value / data.compute[0].value)


def test_the_months_of_a_key_reset_are_marked(config: PricingConfig, data: PricingData, history: PriceHistory) -> None:
    report = PricingAnalysis(config, history).run(data)

    assert [(row.month, row.reset) for row in report.changes] == [(date(2020, 3, 1), False), (date(2026, 10, 1), True)]


def test_only_long_indexes_are_compared_and_back_tested(
    config: PricingConfig, data: PricingData, history: PriceHistory
) -> None:
    report = PricingAnalysis(config, history).run(data)

    assert [(row.first, row.second) for row in report.reactions] == [(AWS, AZURE)]
    assert report.reactions[0].months == 29
    assert {row.provider for row in report.backtests} == {AWS, AZURE}
    assert all(row.forecasts == 18 for row in report.backtests)


def test_the_eu_effect_is_a_difference_in_differences(
    config: PricingConfig, data: PricingData, history: PriceHistory
) -> None:
    report = PricingAnalysis(config, history).run(data)

    (effect,) = report.events
    assert (effect.provider, effect.eu_regions, effect.other_regions) == (AWS, 1, 1)
    assert effect.eu_change == pytest.approx(math.log(0.05 / 0.09))
    assert effect.other_change == pytest.approx(0.0)
    assert effect.effect == pytest.approx(math.log(0.05 / 0.09))


def test_without_data_nothing_is_measured(config: PricingConfig, history: PriceHistory) -> None:
    report = PricingAnalysis(config, history).run(PricingData())

    assert report.providers == []
    assert report.month is None


def test_the_shipped_configuration_loads() -> None:
    config = PricingConfigLoader().load()

    assert config.egress
    assert [event.day.year for event in config.events] == [2024, 2025, 2027]


@pytest.mark.parametrize(
    ("group", "values"),
    [
        ("controls", list(PricingControl)),
        ("columns", list(PricingColumn)),
        ("cards", list(PricingCard)),
        ("reasons", list(LeftOutReason)),
        ("overview", list(PricingFinding)),
    ],
)
def test_every_control_column_and_card_is_explained(group: str, values: List[str]) -> None:
    help_texts = PricingHelpLoader().load()

    assert [value for value in values if help_texts.entry(group, str(value)) is None] == []
