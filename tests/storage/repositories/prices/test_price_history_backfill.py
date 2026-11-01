from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import List, Optional, Tuple

import pytest

from models.cloud.enums import CloudProvider, PriceSourceKind, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice
from storage.storage import Storage

pytestmark = pytest.mark.db

PROVIDER = CloudProvider.AWS.value
KINDS = [PriceSourceKind.LIST_VERSION.value, PriceSourceKind.WAYBACK.value, PriceSourceKind.DATASET.value]
LIVE_SOURCE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/us-east-1/index.csv"


def price(sku: str, amount: str, kind: PriceSourceKind = PriceSourceKind.LIST_VERSION) -> ServicePrice:
    return ServicePrice(
        provider=CloudProvider.AWS,
        sku_key=sku,
        service="Amazon EC2",
        region="us-east-1",
        unit=PriceUnit.HOUR,
        unit_raw="Hrs",
        price=Decimal(amount),
        currency="USD",
        source_url=LIVE_SOURCE if kind is PriceSourceKind.API else f"https://archive.example/{sku}",
        source_kind=kind,
    )


def day(year: int) -> datetime:
    return datetime(year, 1, 1, tzinfo=UTC)


async def snapshot(
    storage: Storage, run: str, year: int, prices: List[ServicePrice], live: datetime, until: Optional[int] = None
) -> Tuple[int, int]:
    await storage.prices.stage(run, prices)
    bound = day(until) if until is not None else None
    return await storage.prices.backfill(run, PROVIDER, day(year), KINDS, live, until=bound)


async def spans(storage: Storage, sku: str) -> List[Tuple[str, str, str]]:
    rows = await storage.prices.history(PROVIDER, sku)
    return [
        (
            row.valid_from.date().isoformat(),
            row.valid_to.date().isoformat() if row.valid_to else "now",
            format((row.price or Decimal(0)).normalize(), "f"),
        )
        for row in rows
    ]


@pytest.fixture
async def live(storage: Storage) -> datetime:
    await storage.prices.stage("live", [price("a", "0.10", PriceSourceKind.API)])
    await storage.prices.merge("live", PROVIDER, [LIVE_SOURCE])
    start = await storage.prices.live_start(PROVIDER, KINDS)
    assert start is not None
    return start


async def test_a_snapshot_ends_where_the_live_prices_start(storage: Storage, live: datetime) -> None:
    assert await snapshot(storage, "s2020", 2020, [price("a", "0.08"), price("b", "0.05")], live) == (0, 2)

    today = live.date().isoformat()
    assert await spans(storage, "a") == [("2020-01-01", today, "0.08"), (today, "now", "0.1")]
    assert await spans(storage, "b") == [("2020-01-01", today, "0.05")]


async def test_a_later_snapshot_splits_the_changed_and_ends_the_delisted(storage: Storage, live: datetime) -> None:
    await snapshot(storage, "s2020", 2020, [price("a", "0.08"), price("b", "0.05")], live)

    assert await snapshot(storage, "s2021", 2021, [price("a", "0.09")], live) == (2, 1)

    today = live.date().isoformat()
    assert await spans(storage, "a") == [
        ("2020-01-01", "2021-01-01", "0.08"),
        ("2021-01-01", today, "0.09"),
        (today, "now", "0.1"),
    ]
    assert await spans(storage, "b") == [("2020-01-01", "2021-01-01", "0.05")]


async def test_an_unchanged_snapshot_writes_nothing_and_an_older_one_comes_before(
    storage: Storage, live: datetime
) -> None:
    await snapshot(storage, "s2020", 2020, [price("a", "0.08")], live)

    assert await snapshot(storage, "s2021", 2021, [price("a", "0.08")], live) == (0, 0)
    assert await snapshot(storage, "s2019", 2019, [price("a", "0.07")], live) == (0, 1)

    assert (await spans(storage, "a"))[:2] == [
        ("2019-01-01", "2020-01-01", "0.07"),
        ("2020-01-01", live.date().isoformat(), "0.08"),
    ]


async def test_a_snapshot_after_the_live_start_is_skipped(storage: Storage, live: datetime) -> None:
    await storage.prices.stage("late", [price("a", "0.20")])

    assert await storage.prices.backfill("late", PROVIDER, datetime(2100, 1, 1, tzinfo=UTC), KINDS, live) == (0, 0)
    assert await spans(storage, "a") == [(live.date().isoformat(), "now", "0.1")]


async def test_a_capture_never_ends_the_rows_of_an_official_price_list(storage: Storage, live: datetime) -> None:
    await snapshot(storage, "s2020", 2020, [price("a", "0.08")], live)
    await storage.prices.stage("w2021", [price("legacy", "0.20", PriceSourceKind.WAYBACK)])

    assert await storage.prices.backfill("w2021", PROVIDER, day(2021), KINDS, live) == (0, 1)

    assert (await spans(storage, "a"))[0] == ("2020-01-01", live.date().isoformat(), "0.08")


async def test_a_source_read_up_to_a_day_ends_there(storage: Storage, live: datetime) -> None:
    await storage.prices.stage("w2019", [price("legacy", "0.20", PriceSourceKind.WAYBACK)])
    await storage.prices.backfill("w2019", PROVIDER, day(2019), KINDS, live)
    await snapshot(storage, "s2019", 2019, [price("a", "0.08")], live)

    ended = await storage.prices.end_backfill(PROVIDER, PriceSourceKind.WAYBACK.value, "Amazon EC2", day(2020))

    assert ended == 1
    assert await spans(storage, "legacy") == [("2019-01-01", "2020-01-01", "0.2")]
    assert (await spans(storage, "a"))[0] == ("2019-01-01", live.date().isoformat(), "0.08")


async def test_a_snapshot_read_in_between_changes_the_history_up_to_the_next_one(
    storage: Storage, live: datetime
) -> None:
    await snapshot(storage, "s2020", 2020, [price("a", "0.08"), price("b", "0.05")], live)
    await snapshot(storage, "s2022", 2022, [price("a", "0.08"), price("b", "0.05")], live)

    await snapshot(storage, "s2021", 2021, [price("a", "0.09"), price("c", "0.30")], live, until=2022)

    today = live.date().isoformat()
    assert (await spans(storage, "a"))[:3] == [
        ("2020-01-01", "2021-01-01", "0.08"),
        ("2021-01-01", "2022-01-01", "0.09"),
        ("2022-01-01", today, "0.08"),
    ]
    assert await spans(storage, "b") == [("2020-01-01", "2021-01-01", "0.05"), ("2022-01-01", today, "0.05")]
    assert await spans(storage, "c") == [("2021-01-01", "2022-01-01", "0.3")]


async def test_a_snapshot_read_in_between_joins_the_next_row_of_the_same_price(
    storage: Storage, live: datetime
) -> None:
    await snapshot(storage, "s2020", 2020, [price("a", "0.08")], live)
    await snapshot(storage, "s2022", 2022, [price("a", "0.09")], live)

    await snapshot(storage, "s2021", 2021, [price("a", "0.09")], live, until=2022)

    assert (await spans(storage, "a"))[:2] == [
        ("2020-01-01", "2021-01-01", "0.08"),
        ("2021-01-01", live.date().isoformat(), "0.09"),
    ]
