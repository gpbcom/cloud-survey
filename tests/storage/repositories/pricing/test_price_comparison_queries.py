from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Dict, Optional

import pytest
from pydantic import JsonValue
from sqlalchemy import text

from analytics.pricing.comparison.comparison_fill import ComparisonFill
from models.cloud.enums import CloudProvider
from storage.repositories.pricing.price_comparison_queries import PriceComparisonQueries
from storage.storage import Storage

pytestmark = pytest.mark.db

AZURE, AWS, SCALEWAY = "microsoft-azure", "amazon-web-services", "scaleway"
KEY = "d2s-v3||||||hour"
SINCE, UNTIL = datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 3, 1, tzinfo=UTC)


async def insert(
    storage: Storage,
    provider: str,
    sku: str,
    kind: str,
    attributes: Optional[Dict[str, JsonValue]] = None,
    instance_type: Optional[str] = None,
    os: Optional[str] = None,
    until: Optional[datetime] = None,
    compare_key: Optional[str] = None,
) -> int:
    async with storage.database.connect() as connection, connection.begin():
        row = (
            await connection.execute(
                text(
                    "INSERT INTO service_prices (provider, sku_key, service, region, instance_type, os, attributes, "
                    "unit, unit_raw, unit_factor, price, currency, model, term, tier_start, source_url, source_kind, "
                    "fingerprint, valid_from, valid_to, compare_key) VALUES (:provider, :sku, 'VMs', 'global', "
                    ":instance_type, :os, CAST(:attributes AS jsonb), 'hour', 'hour', 1, 0.1, 'USD', 'on-demand', "
                    "'none', 0, 'https://prices.example', :kind, :sku, :since, :until, :compare_key) RETURNING id"
                ),
                {
                    "provider": provider,
                    "sku": sku,
                    "instance_type": instance_type,
                    "os": os,
                    "attributes": json.dumps(attributes or {}),
                    "kind": kind,
                    "since": SINCE,
                    "until": until,
                    "compare_key": compare_key,
                },
            )
        ).one()
    return int(row[0])


async def keys(storage: Storage) -> Dict[str, Optional[str]]:
    async with storage.database.connect() as connection:
        rows = (await connection.execute(text("SELECT sku_key, compare_key FROM service_prices"))).all()
    return {str(row[0]): None if row[1] is None else str(row[1]) for row in rows}


@pytest.fixture
async def prices(storage: Storage) -> Dict[str, int]:
    return {
        "archived": await insert(storage, AZURE, "wb/d2s", "wayback", {"row": "D2s v3", "table": "Dv3-series"}),
        "unnamed": await insert(storage, AZURE, "wb/total", "commoncrawl", {"row": "Price per hour"}),
        "live": await insert(storage, AZURE, "az/d2s", "api", instance_type="Standard_D2s_v3", os="linux"),
        "closed": await insert(storage, AZURE, "az/old", "api", instance_type="Standard_D2s_v3", until=UNTIL),
        "aws-archived": await insert(storage, AWS, "wb/m5", "wayback", {"row": "m5.large"}),
        "aws-live": await insert(storage, AWS, "aws/m5", "api", instance_type="m5.large"),
        "page": await insert(storage, SCALEWAY, "sw/page", "page", {"row": "DEV1-S"}),
        "scaleway-live": await insert(storage, SCALEWAY, "sw/dev1", "api", instance_type="DEV1-S"),
    }


async def test_the_queries_read_the_page_prices_without_key(storage: Storage, prices: Dict[str, int]) -> None:
    queries = PriceComparisonQueries(storage.database)

    providers = await queries.providers()
    batch = await queries.uncompared(AZURE, 0, 10)
    after = await queries.uncompared(AZURE, prices["archived"], 10)

    assert providers == [AWS, AZURE, SCALEWAY]
    assert [(row[0], row[1], row[7]) for row in batch] == [
        (prices["archived"], "wayback", {"row": "D2s v3", "table": "Dv3-series"}),
        (prices["unnamed"], "commoncrawl", {"row": "Price per hour"}),
    ]
    assert [row[0] for row in after] == [prices["unnamed"]]
    assert await queries.uncompared(AZURE, 0, 1) == batch[:1]


async def test_the_queries_write_and_reset_the_keys(storage: Storage, prices: Dict[str, int]) -> None:
    queries = PriceComparisonQueries(storage.database)

    written = await queries.write([prices["archived"], prices["live"]], [KEY, KEY])
    archived = await queries.archived()
    live = await queries.live_uncompared(AZURE, "", 10)
    erased = await queries.reset(AZURE)

    assert written == 2
    assert archived == [AZURE]
    assert [(row[0], row[5], row[8]) for row in live] == [], "the only current API price has its key"
    assert erased == 2
    assert (await keys(storage))["az/d2s"] is None
    assert [row[8] for row in await queries.live_uncompared(AZURE, "", 10)] == ["az/d2s"], "not the closed price"
    assert await queries.write([], []) == 0


async def test_the_fill_writes_the_page_keys_and_the_live_keys_of_archived_providers(
    storage: Storage, prices: Dict[str, int]
) -> None:
    fill = ComparisonFill(storage)

    await fill.fill()
    await fill.fill()
    stored = await keys(storage)

    assert stored["wb/d2s"] == KEY
    assert stored["wb/total"] == "", "a page price naming nothing is read once"
    assert stored["az/d2s"] == KEY, "the current API price of a provider with archived pages"
    assert stored["az/old"] is None, "a closed API price is never keyed"
    assert stored["wb/m5"] == "m5.large||||||hour"
    assert stored["aws/m5"] is None, "the AWS API prices stay unkeyed"
    assert stored["sw/page"] == "dev1-s||||||hour"
    assert stored["sw/dev1"] is None, "a provider without archived page keeps its API prices unkeyed"


async def test_a_single_fill_keys_the_live_prices_of_a_newly_archived_provider(
    storage: Storage, prices: Dict[str, int]
) -> None:
    await ComparisonFill(storage).fill([CloudProvider.AZURE])

    assert (await keys(storage))["az/d2s"] == KEY


async def test_a_reset_reads_the_keys_again(storage: Storage, prices: Dict[str, int]) -> None:
    fill = ComparisonFill(storage)
    await fill.fill([CloudProvider.AZURE])
    queries = PriceComparisonQueries(storage.database)
    await queries.write([prices["archived"], prices["live"]], ["stale", "stale"])

    unchanged = await fill.fill([CloudProvider.AZURE])
    written = await fill.fill([CloudProvider.AZURE], reset=True)
    stored = await keys(storage)

    assert unchanged == 0, "the keys written are not read again"
    assert written == 3, "the two page prices and the current API price"
    assert (stored["wb/d2s"], stored["az/d2s"], stored["wb/total"]) == (KEY, KEY, "")
    assert stored["sw/page"] is None, "the other providers are left alone"


async def analyzed(storage: Storage) -> int:
    async with storage.database.connect() as connection:
        statement = text("SELECT analyze_count FROM pg_stat_user_tables WHERE relname = 'service_prices'")
        return int((await connection.execute(statement)).scalar_one())


async def test_the_statistics_are_refreshed_only_after_many_rows(storage: Storage, prices: Dict[str, int]) -> None:
    fill = ComparisonFill(storage)
    before = await analyzed(storage)

    await fill.fill()
    after_small = await analyzed(storage)
    await fill.fill(changed=ComparisonFill.ANALYZE_AFTER)

    assert after_small == before, "a few keys leave the statistics to autovacuum"
    assert await analyzed(storage) == before + 1, "a backfill's many rows refresh them at once"
