from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.pricing.comparison.comparison_loader import ComparisonLoader
from analytics.pricing.comparison.price_comparator import PriceComparator
from analytics.pricing.evolution.price_evolution import PriceEvolution
from analytics.pricing.profiles.profile_cost_history import ProfileCostHistory
from models.cloud.enums import CloudProvider, PriceUnit
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.enums import LeftOutReason, PriceLineMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.evolution.results.left_out_service import LeftOutService
from models.pricing.evolution.unit_duration import UnitDuration
from models.pricing.profiles.profile_cost import ProfileCost
from storage.repositories.pricing.price_evolution_queries import ItemPrice, SampledPrice

JAN, FEB, MAR = date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)
DURATIONS = {
    PriceUnit.HOUR: UnitDuration(hours=1),
    PriceUnit.MONTH: UnitDuration(hours=730),
}


@pytest.fixture(scope="module")
def comparator() -> PriceComparator:
    return PriceComparator(ComparisonLoader().load())


@pytest.fixture
def queries() -> MagicMock:
    mocked = MagicMock()
    mocked.named = AsyncMock(return_value=[(1, "amazon-web-services", "EC2")])
    mocked.equivalents = AsyncMock(
        return_value=[(2, "microsoft-azure", "Virtual Machines", "Virtual machines", "equivalent", 95, 1)]
    )
    mocked.units = AsyncMock(return_value=[("hour", 40), ("vcpu-hour", 3)])
    mocked.sample = AsyncMock(return_value=[])
    mocked.bridges = AsyncMock(return_value=[])
    mocked.items = AsyncMock(return_value=[])
    mocked.products = AsyncMock(return_value=[])
    mocked.dimensions = AsyncMock(return_value=[])
    return mocked


@pytest.fixture
def store() -> MagicMock:
    return MagicMock()


@pytest.fixture
def evolution(comparator: PriceComparator, queries: MagicMock, store: MagicMock) -> PriceEvolution:
    analysis = PriceEvolution(store, EvolutionConfig(max_lines=3, durations=DURATIONS), comparator)
    analysis.queries = queries
    return analysis


def sampled(
    product: int, provider: CloudProvider, sku: str, unit: str = "hour", region: str = "global"
) -> SampledPrice:
    return (product, provider.value, sku, unit, "api", "on-demand", "none", None, None, {}, None, region)


def months(group: str, *values: str) -> List[ItemPrice]:
    rows: List[ItemPrice] = []
    for month, value in zip([JAN, FEB, MAR], values, strict=False):
        ratio: Optional[Decimal] = None
        if rows:
            ratio = Decimal(value) / rows[-1][2]
        rows.append((group, month, Decimal(value), 10, ratio, 10 if ratio is not None else 0, False))
    return rows


async def test_a_service_and_its_equivalents_make_a_line_each(evolution: PriceEvolution, queries: MagicMock) -> None:
    queries.sample.return_value = [
        sampled(1, CloudProvider.AWS, "a/1"),
        sampled(2, CloudProvider.AZURE, "c/1", unit="month"),
    ]
    queries.items.return_value = months("1", "0.10", "0.09") + months("2", "0.12")
    query = PriceEvolutionQuery(
        product_ids=[1], equivalents=True, providers=[CloudProvider.AZURE], mode=PriceLineMode.MEDIAN
    )

    result = await evolution.run(query)

    assert result.unit == "USD per hour", "the monthly price is read in the unit of its family most common"
    assert [(line.label, line.equivalent, line.points) for line in result.lines] == [
        ("EC2", False, [(JAN, 0.10), (FEB, 0.09)]),
        ("Virtual Machines", True, [(JAN, 0.12)]),
    ]
    assert result.lines[1].note.startswith("Virtual machines · "), "an equivalent says its correspondence"
    assert queries.equivalents.await_args.args == ([1], ["microsoft-azure"], False)
    bridged = queries.bridges.await_args.args
    assert (bridged[0], bridged[1], bridged[6]) == ([2], ["microsoft-azure"], {"microsoft-azure": "eastus"}), (
        "the AWS API prices are never bridged to an archive"
    )
    parameters = queries.items.await_args.args[0]
    assert (parameters["groups"], parameters["sku_keys"]) == (["1", "2"], ["a/1", "c/1"])
    assert dict(zip(parameters["units"], parameters["factors"], strict=True)) == {
        "hour": Decimal(1),
        "month": Decimal(1) / Decimal(730),
    }
    assert result.message == ""
    assert result.sources == [
        "amazon-web-services: live prices since 2026-01",
        "microsoft-azure: live prices since 2026-01",
    ]


async def test_the_default_mode_chains_the_same_items(evolution: PriceEvolution, queries: MagicMock) -> None:
    queries.sample.return_value = [sampled(1, CloudProvider.AWS, "a/1")]
    queries.items.return_value = [
        ("1", JAN, Decimal("1.0"), 2, None, 0, True),
        ("1", FEB, Decimal("5.0"), 3, Decimal("1.0"), 2, False),
    ]

    result = await evolution.run(PriceEvolutionQuery(product_ids=[1]))

    assert result.mode is PriceLineMode.LIKE_FOR_LIKE
    assert result.lines[0].points == [(JAN, 5.0), (FEB, 5.0)], "a change of the mix of items moves no line"
    assert result.lines[0].archived_until == JAN
    assert "archived prices until 2026-01" in result.lines[0].note
    assert result.sources == ["amazon-web-services: archived prices 2026-01 to 2026-01, live after"]


async def test_without_service_each_provider_makes_a_line_of_its_category(
    evolution: PriceEvolution, queries: MagicMock
) -> None:
    queries.products.return_value = [
        (1, "amazon-web-services", "EC2"),
        (3, "amazon-web-services", "Lightsail"),
        (4, "scaleway", "Instances"),
    ]
    queries.sample.return_value = [
        sampled(1, CloudProvider.AWS, "a/1", unit="vcpu-hour"),
        sampled(3, CloudProvider.AWS, "l/1", unit="vcpu-hour"),
    ]
    queries.items.return_value = months("amazon-web-services", "0.10", "0.11")
    query = PriceEvolutionQuery(providers=[CloudProvider.AWS, CloudProvider.SCALEWAY], unit=PriceUnit.VCPU_HOUR)

    result = await evolution.run(query)

    assert queries.products.await_args.args == (["amazon-web-services", "scaleway"], "virtual-machines", 400)
    queries.units.assert_not_awaited()
    parameters = queries.items.await_args.args[0]
    assert parameters["groups"] == ["amazon-web-services", "amazon-web-services"], "grouped by provider"
    assert [(line.key, line.label) for line in result.lines] == [("provider:amazon-web-services", "virtual-machines")]
    assert result.left_out == [
        LeftOutService(provider=CloudProvider.SCALEWAY, name="virtual-machines", reason=LeftOutReason.OTHER_UNIT)
    ]
    assert result.unit == "USD per vcpu-hour"


async def test_the_lines_are_capped_and_a_single_month_is_said(evolution: PriceEvolution, queries: MagicMock) -> None:
    queries.named.return_value = [(index, "scaleway", f"S{index}") for index in range(1, 6)]
    queries.sample.return_value = [sampled(index, CloudProvider.SCALEWAY, f"s/{index}") for index in range(1, 6)]
    queries.items.return_value = [(str(index), JAN, Decimal("1"), 1, None, 0, False) for index in range(1, 6)]

    result = await evolution.run(PriceEvolutionQuery(product_ids=[1, 2, 3, 4, 5]))

    assert [line.label for line in result.lines] == ["S1", "S2", "S3"]
    assert result.left_out == [
        LeftOutService(provider=CloudProvider.SCALEWAY, name=name, reason=LeftOutReason.OVER_LINES)
        for name in ("S4", "S5")
    ]
    assert result.message.startswith("These prices have a single month of history so far")


async def test_nothing_priced_is_said(evolution: PriceEvolution, queries: MagicMock) -> None:
    queries.named.return_value = []

    result = await evolution.run(PriceEvolutionQuery(product_ids=[9]))

    assert (result.lines, result.message) == ([], "No priced service among those picked.")
    queries.named.return_value = [(9, "scaleway", "Instances")]
    unpriced = await evolution.run(PriceEvolutionQuery(product_ids=[9]))
    assert (unpriced.lines, unpriced.message) == ([], "The services picked have no price.")


async def test_the_detail_draws_each_price_as_steps_in_one_currency(
    evolution: PriceEvolution, queries: MagicMock, store: MagicMock
) -> None:
    queries.dimensions.return_value = [
        ("amazon-web-services", "a/1", "EC2 m5.large us-east-1", "hour", "USD", 3),
        ("amazon-web-services", "b/1", "EC2 m5.large eu-west-1", "hour", "USD", 1),
        ("amazon-web-services", "c/1", "EC2 m5.large cn-north-1", "hour", "CNY", 2),
    ]
    first, second = datetime(2020, 1, 1, tzinfo=UTC), datetime(2021, 1, 1, tzinfo=UTC)
    store.price_analysis.history_points = AsyncMock(
        return_value=[("a/1", first, Decimal("0.10")), ("a/1", second, Decimal("0.09")), ("b/1", second, Decimal("1"))]
    )

    result = await evolution.run(PriceEvolutionQuery(product_ids=[1, 2], mode=PriceLineMode.DETAIL))

    assert result.unit == "USD per hour"
    assert queries.dimensions.await_args.args[:2] == ([1], ["hour"])
    assert store.price_analysis.history_points.await_args.args == ("amazon-web-services", ["a/1", "b/1"])
    steps = result.lines[0].points
    assert steps[:3] == [(date(2020, 1, 1), 0.10), (date(2021, 1, 1), 0.10), (date(2021, 1, 1), 0.09)]
    assert [line.label for line in result.lines] == ["EC2 m5.large us-east-1", "EC2 m5.large eu-west-1"]
    assert result.left_out == [
        LeftOutService(
            provider=CloudProvider.AWS,
            name="EC2 m5.large cn-north-1",
            reason=LeftOutReason.OTHER_CURRENCY,
            detail="CNY",
        )
    ]
    assert (await evolution.run(PriceEvolutionQuery(mode=PriceLineMode.DETAIL))).message.startswith("Pick a service")


async def test_a_profile_draws_its_monthly_cost_per_provider(
    evolution: PriceEvolution, queries: MagicMock, store: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = UsageProfile.model_validate({"name": "Web shop", "items": []})
    store.usage_profiles.read = AsyncMock(return_value=profile)
    costs = [
        ProfileCost(
            provider=CloudProvider.AZURE, points=[(JAN, 100.0), (FEB, 90.0)], breakdown=[("VM", 60.0), ("Disk", 30.0)]
        ),
        ProfileCost(provider=CloudProvider.SCALEWAY, missing=["Disk"]),
    ]
    run = AsyncMock(return_value=costs)
    monkeypatch.setattr(ProfileCostHistory, "run", run)

    result = await evolution.run(PriceEvolutionQuery(profile="Web shop", providers=[CloudProvider.AZURE]))

    assert run.call_args.args == (profile, [CloudProvider.AZURE], [], None)
    assert result.unit == "USD per month"
    assert [(line.key, line.points, line.count) for line in result.lines] == [
        ("profile:microsoft-azure", [(JAN, 100.0), (FEB, 90.0)], 2)
    ]
    assert result.lines[0].note == "VM 60.00 USD · Disk 30.00 USD"
    assert result.left_out == [
        LeftOutService(
            provider=CloudProvider.SCALEWAY, name="Web shop", reason=LeftOutReason.MISSING_ITEM, detail="Disk"
        )
    ]
    assert result.sources == ["microsoft-azure: priced since 2026-01"]
    queries.sample.assert_not_awaited()


async def test_an_unknown_profile_is_said(evolution: PriceEvolution, store: MagicMock) -> None:
    store.usage_profiles.read = AsyncMock(return_value=None)

    result = await evolution.run(PriceEvolutionQuery(profile="Gone"))

    assert (result.lines, result.message) == ([], "The usage profile 'Gone' is not stored.")


def test_a_change_of_mix_gives_a_flat_like_for_like_line(evolution: PriceEvolution) -> None:
    rows: List[ItemPrice] = [
        ("g", JAN, Decimal("1.0"), 2, None, 0, False),
        ("g", FEB, Decimal("5.0"), 3, Decimal("1.0"), 2, False),
        ("g", MAR, Decimal("5.0"), 3, Decimal("1.0"), 3, False),
    ]

    chained = evolution._chain(rows, True)
    medians = evolution._chain(rows, False)

    assert chained["g"] == ([(JAN, 5.0), (FEB, 5.0), (MAR, 5.0)], 3, None, 0)
    assert medians["g"][0] == [(JAN, 1.0), (FEB, 5.0), (MAR, 5.0)], "the median jumps with the mix"


def test_a_missing_chain_restarts_at_the_months_median(evolution: PriceEvolution) -> None:
    rows: List[ItemPrice] = [
        ("g", JAN, Decimal("1.0"), 2, None, 0, True),
        ("g", FEB, Decimal("2.0"), 2, None, 0, False),
        ("g", MAR, Decimal("2.2"), 2, Decimal("1.1"), 2, False),
    ]

    points, items, archived, breaks = evolution._chain(rows, True)["g"]

    assert [value for _, value in points] == pytest.approx([1.0, 2.0, 2.2])
    assert (items, archived, breaks) == (2, JAN, 1)
    assert evolution._note((points, items, archived, breaks), True).endswith("same items month to month, 1 restarts")
