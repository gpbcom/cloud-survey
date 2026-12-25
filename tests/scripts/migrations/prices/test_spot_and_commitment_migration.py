from __future__ import annotations

import asyncio
import importlib.util
import os
import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Dict, List, Tuple

import asyncpg
import orjson
import pytest
from sqlalchemy.engine import make_url

from models.cloud.enums import CloudProvider, PriceModel, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.price_field_check import RawValue
from models.configuration.storage.settings import StorageSettings
from scripts.migrate_database import DatabaseMigrator
from storage.repositories.prices.price_records import PriceRecords

TEST_DATABASE_VARIABLE = "STORAGE_TEST_DATABASE_URL"
MIGRATION = Path(__file__).parents[4] / "scripts" / "migrations" / "versions" / "0032_spot_and_commitment_models.py"
RECORDS = PriceRecords()


def migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("spot_and_commitment_models", MIGRATION)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def price(
    provider: CloudProvider, key: str, attributes: Dict[str, str], model: PriceModel, term: PriceTerm
) -> ServicePrice:
    return ServicePrice.model_validate(
        {
            "provider": provider,
            "sku_key": key,
            "service": "Compute Engine" if provider is CloudProvider.GCP else "Virtual Machines",
            "family": "Compute",
            "region": "europe-west1",
            "attributes": attributes,
            "unit": PriceUnit.HOUR,
            "unit_raw": "1 hour",
            "price": Decimal("0.021907"),
            "currency": "USD",
            "model": model,
            "term": term,
            "source_url": "https://example.test/prices",
            "source_kind": PriceSourceKind.API,
        }
    )


def stored(fact: ServicePrice) -> Dict[str, RawValue]:
    """The values of a price as the database gives them back: numerics at their column scale, enumerations as text."""
    values: Dict[str, RawValue] = {name: getattr(fact, name) for name in RECORDS.PRICE_COLUMNS[:-1]}
    for name, scale in (("price", "0.000000000001"), ("unit_factor", "0.000001"), ("tier_start", "0.000001")):
        values[name] = Decimal(str(values[name])).quantize(Decimal(scale))
    for name in ("provider", "unit", "model", "term", "source_kind"):
        values[name] = str(getattr(fact, name).value)
    return values


COMMITMENT_1Y = {"description": "Commitment v1: N2 Cpu in Johannesburg for 1 Year"}
CASES: List[Tuple[CloudProvider, str, Dict[str, str], PriceModel, PriceTerm]] = [
    (CloudProvider.GCP, "2EE1-B98B-865B/0", COMMITMENT_1Y, PriceModel.COMMITMENT, PriceTerm.ONE_YEAR),
    (
        CloudProvider.GCP,
        "4F50-DBAD-D6C2/0",
        {"description": "Commitment v1: N2 Cpu in Johannesburg for 3 Years"},
        PriceModel.COMMITMENT,
        PriceTerm.THREE_YEARS,
    ),
    (
        CloudProvider.GCP,
        "DA9E-5280-2C7D/0",
        {"description": "Commitment - 3 years - dollar based VCF BYOL: VMware Engine VE2 Standard 112 Node"},
        PriceModel.COMMITMENT,
        PriceTerm.THREE_YEARS,
    ),
    (
        CloudProvider.GCP,
        "1B35-7EB3-EEE9/0",
        {"description": "Spot Preemptible E2 Custom Instance Core running in Iowa"},
        PriceModel.SPOT,
        PriceTerm.NONE,
    ),
    (
        CloudProvider.GCP,
        "7FF6-38DF-A63D/0",
        {"description": "Commitment fee for domain with TLD .best"},
        PriceModel.ON_DEMAND,
        PriceTerm.NONE,
    ),
    (
        CloudProvider.GCP,
        "0001-SPOT-LIGHT/0",
        {"description": "Spotlight Instance Core"},
        PriceModel.ON_DEMAND,
        PriceTerm.NONE,
    ),
    (CloudProvider.AZURE, "azure/spot", {"skuName": "D2s v3 Spot"}, PriceModel.SPOT, PriceTerm.NONE),
    (CloudProvider.AZURE, "azure/low", {"skuName": "D2s v3 Low Priority"}, PriceModel.SPOT, PriceTerm.NONE),
    (CloudProvider.AZURE, "azure/vm", {"skuName": "D2s v3"}, PriceModel.ON_DEMAND, PriceTerm.NONE),
]


def test_a_relabelled_price_is_read_unchanged_by_the_next_crawl() -> None:
    before = price(CloudProvider.GCP, "2EE1-B98B-865B/0", COMMITMENT_1Y, PriceModel.ON_DEMAND, PriceTerm.NONE)
    after = before.model_copy(update={"model": PriceModel.COMMITMENT, "term": PriceTerm.ONE_YEAR})

    new = migration().relabelled(RECORDS, stored(before), RECORDS.price_fingerprint(before), "commitment", "1y")

    assert new == RECORDS.price_fingerprint(after)
    assert new != RECORDS.price_fingerprint(before)


def test_a_price_whose_stored_values_do_not_give_its_fingerprint_back_keeps_it() -> None:
    before = price(CloudProvider.AZURE, "azure/spot", {"skuName": "D2s v3 Spot"}, PriceModel.ON_DEMAND, PriceTerm.NONE)

    assert migration().relabelled(RECORDS, stored(before), "0123456789abcdef", "spot", "none") == "0123456789abcdef"


def test_the_volatile_attributes_stay_out_of_the_fingerprint() -> None:
    before = price(CloudProvider.AZURE, "azure/spot", {"skuName": "D2s v3 Spot"}, PriceModel.ON_DEMAND, PriceTerm.NONE)
    noisy = stored(before)
    noisy["attributes"] = {"skuName": "D2s v3 Spot", "text": "changes every crawl"}

    assert migration().fingerprint(RECORDS, noisy) == RECORDS.price_fingerprint(before)


async def server_rows(url: str, statement: str, database: str = "postgres") -> List[str]:
    server = make_url(url).set(drivername="postgresql", database=database)
    connection = await asyncpg.connect(server.render_as_string(hide_password=False))
    try:
        return [str(row[0]) for row in await connection.fetch(statement)]
    finally:
        await connection.close()


@pytest.fixture
def scratch_url() -> Iterator[str]:
    base = os.getenv(TEST_DATABASE_VARIABLE, "").strip()
    if not base:
        pytest.skip(f"Database test: set {TEST_DATABASE_VARIABLE}.")
    name = f"poc_crawler_migration_{uuid.uuid4().hex[:12]}"
    asyncio.run(server_rows(base, f'CREATE DATABASE "{name}" TEMPLATE template0'))
    try:
        yield make_url(base).set(database=name).render_as_string(hide_password=False)
    finally:
        asyncio.run(server_rows(base, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


async def insert(url: str, facts: List[ServicePrice]) -> None:
    columns = RECORDS.PRICE_COLUMNS
    names = ", ".join(columns)
    marks = ", ".join(
        f"${index}::jsonb" if name == "attributes" else f"${index}" for index, name in enumerate(columns, 1)
    )
    server = make_url(url).set(drivername="postgresql")
    connection = await asyncpg.connect(server.render_as_string(hide_password=False))
    try:
        for fact in facts:
            record = list(RECORDS.price_record(fact))
            record[columns.index("attributes")] = orjson.dumps(fact.attributes).decode()
            await connection.execute(f"INSERT INTO service_prices ({names}) VALUES ({marks})", *record)
            await connection.execute(
                f"INSERT INTO service_price_stage (run_id, {names}) VALUES ('run', {marks})", *record
            )
            await connection.execute("UPDATE service_prices SET compare_key = 'key' WHERE sku_key = $1", fact.sku_key)
    finally:
        await connection.close()


async def read(url: str, table: str) -> Dict[str, Tuple[str, str, str]]:
    server = make_url(url).set(drivername="postgresql")
    connection = await asyncpg.connect(server.render_as_string(hide_password=False))
    try:
        rows = await connection.fetch(f"SELECT sku_key, model, term, fingerprint FROM {table}")
    finally:
        await connection.close()
    return {row["sku_key"]: (row["model"], row["term"], row["fingerprint"]) for row in rows}


@pytest.mark.db
def test_the_spot_and_commitment_prices_are_relabelled_and_put_back(scratch_url: str) -> None:
    migrator = DatabaseMigrator(StorageSettings(url=scratch_url))
    migrator.upgrade("0031")
    before = [
        price(provider, key, attributes, PriceModel.ON_DEMAND, PriceTerm.NONE)
        for provider, key, attributes, _, _ in CASES
    ]
    asyncio.run(insert(scratch_url, before))
    expected = {
        key: (
            model.value,
            term.value,
            RECORDS.price_fingerprint(fact.model_copy(update={"model": model, "term": term})),
        )
        for (_, key, _, model, term), fact in zip(CASES, before, strict=True)
    }

    migrator.upgrade()

    for table in ("service_prices", "service_price_stage"):
        assert asyncio.run(read(scratch_url, table)) == expected
    keys = asyncio.run(
        server_rows(
            scratch_url,
            "SELECT sku_key FROM service_prices WHERE compare_key IS NULL ORDER BY 1",
            make_url(scratch_url).database or "",
        )
    )
    assert keys == sorted(key for _, key, _, model, _ in CASES if model is not PriceModel.ON_DEMAND)

    migrator.downgrade("0031")

    original = {fact.sku_key: ("on-demand", "none", RECORDS.price_fingerprint(fact)) for fact in before}
    for table in ("service_prices", "service_price_stage"):
        assert asyncio.run(read(scratch_url, table)) == original
