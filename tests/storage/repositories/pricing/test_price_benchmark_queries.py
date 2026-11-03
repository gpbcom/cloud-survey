from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Mapping, Optional

import pytest
from pydantic import JsonValue
from sqlalchemy import text

from storage.repositories.pricing.internals.benchmark.instance_history_parameters import InstanceHistoryParameters
from storage.repositories.pricing.internals.benchmark.instance_parameters import InstanceParameters
from storage.repositories.pricing.internals.benchmark.storage_series_parameters import StorageSeriesParameters
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries
from storage.storage import Storage

pytestmark = pytest.mark.db

AWS, GCP = "amazon-web-services", "google-cloud-platform"
S3_PATTERN = "^(TimedStorage-ByteHrs \\| .*per GB - first|First [0-9]+ TB / month of Storage Used \\| Storage)"


async def insert(
    storage: Storage,
    provider: str,
    sku: str,
    attributes: Mapping[str, JsonValue],
    price: str = "0.1",
    unit: str = "hour",
    **fields: Optional[str],
) -> None:
    async with storage.database.connect() as connection, connection.begin():
        await connection.execute(
            text(
                "INSERT INTO service_prices (provider, sku_key, service, region, instance_type, os, attributes, "
                "unit, unit_raw, unit_factor, price, currency, model, term, tier_start, source_url, source_kind, "
                "fingerprint, valid_from, valid_to) VALUES (:provider, :sku, :service, :region, :instance_type, "
                ":os, CAST(:attributes AS jsonb), :unit, :unit, 1, :price, 'USD', :model, 'none', 0, "
                "'https://prices.example', :kind, :sku, :since, :until)"
            ),
            {
                "provider": provider,
                "sku": sku,
                "service": fields.get("service") or "AmazonEC2",
                "region": fields.get("region") or "us-east-1",
                "instance_type": fields.get("instance_type"),
                "os": fields.get("os"),
                "attributes": json.dumps(dict(attributes)),
                "unit": unit,
                "price": Decimal(price),
                "model": fields.get("model") or "on-demand",
                "kind": fields.get("kind") or "api",
                "since": datetime.fromisoformat(fields.get("since") or "2026-10-01").replace(tzinfo=UTC),
                "until": datetime.fromisoformat(until).replace(tzinfo=UTC) if (until := fields.get("until")) else None,
            },
        )


@pytest.fixture
def queries(storage: Storage) -> PriceBenchmarkQueries:
    return PriceBenchmarkQueries(storage.database)


async def test_the_instances_keep_the_filtered_on_demand_prices_with_their_label(
    storage: Storage, queries: PriceBenchmarkQueries
) -> None:
    shared = {"operation": "RunInstances", "Tenancy": "Shared", "skuName": "m5"}
    await insert(storage, AWS, "kept", shared, instance_type="m5.large", os="Linux")
    await insert(storage, AWS, "kept-na", {**shared, "Pre Installed S/W": "NA"}, instance_type="m5.xlarge", os="Linux")
    await insert(storage, AWS, "dedicated", {**shared, "Tenancy": "Dedicated"}, instance_type="m5.large", os="Linux")
    await insert(storage, AWS, "sql", {**shared, "Pre Installed S/W": "SQL Web"}, instance_type="m5.large", os="Linux")
    await insert(storage, AWS, "windows", shared, instance_type="m5.large", os="Windows")
    await insert(storage, AWS, "reserved", shared, instance_type="m5.large", os="Linux", model="reserved")
    await insert(storage, AWS, "closed", shared, instance_type="m5.large", os="Linux", until="2026-10-15")
    parameters = InstanceParameters(
        provider=AWS,
        os=["Linux"],
        required=json.dumps({"operation": "RunInstances", "Tenancy": "Shared"}),
        absent=["Pre Installed S/W"],
        label_keys=["skuName", "operation"],
    )

    rows = await queries.instances(parameters)

    assert sorted((row[0], row[4], row[6]) for row in rows) == [
        ("m5.large", "kept", "m5 RunInstances"),
        ("m5.xlarge", "kept-na", "m5 RunInstances"),
    ]
    assert rows[0][2] == Decimal("0.1")


async def test_the_components_are_the_on_demand_machine_cores_and_memory(
    storage: Storage, queries: PriceBenchmarkQueries
) -> None:
    for sku, description, unit in (
        ("core", "N2D AMD Instance Core running in Frankfurt", "hour"),
        ("ram", "N2 Instance Ram running in Frankfurt", "gib-hour"),
        ("n1", "N1 Predefined Instance Core running in Americas", "hour"),
        ("sole", "C3 Sole Tenancy Instance Core running in Frankfurt", "hour"),
        ("commit", "Commitment v1: N2 Cpu in Frankfurt for 1 Year", "hour"),
    ):
        await insert(
            storage, GCP, sku, {"description": description}, unit=unit, service="Compute Engine", region="europe-west3"
        )

    rows = await queries.components(GCP)

    assert sorted((row[0], row[1], row[5]) for row in rows) == [
        ("n1", "core", "n1"),
        ("n2", "ram", "ram"),
        ("n2d", "core", "core"),
    ]


async def test_the_storage_series_follows_live_and_archived_first_tier_prices(
    storage: Storage, queries: PriceBenchmarkQueries
) -> None:
    first = {"usageType": "TimedStorage-ByteHrs", "PriceDescription": "$0.0300 per GB - first 1 TB / month"}
    await insert(
        storage,
        AWS,
        "s3-2015",
        first,
        "0.03",
        "gib-month",
        service="AmazonS3",
        since="2015-10-01",
        until="2016-12-01",
        kind="list-version",
    )
    await insert(
        storage,
        AWS,
        "s3-2016",
        {**first, "PriceDescription": "$0.023 per GB - first 50 TB"},
        "0.023",
        "gib-month",
        service="AmazonS3",
        since="2016-12-01",
        kind="list-version",
    )
    await insert(
        storage,
        AWS,
        "s3-next",
        {**first, "PriceDescription": "$0.022 per GB - next 450 TB"},
        "0.022",
        "gib-month",
        service="AmazonS3",
        since="2016-12-01",
    )
    page = {"row": "First 1 TB / month of Storage Used", "column": "Storage (Designed for durability)"}
    await insert(
        storage,
        AWS,
        "s3-page",
        page,
        "0.14",
        "gib",
        service="aws.amazon.com/s3/pricing/",
        region="global",
        since="2010-12-02",
        until="2011-03-01",
        kind="wayback",
    )
    parameters = StorageSeriesParameters(
        provider=AWS,
        services=["AmazonS3", "aws.amazon.com/s3/pricing/"],
        regions=["us-east-1", "global"],
        units=["gib-month", "gib"],
        pattern=S3_PATTERN,
        since=date(2010, 12, 1),
        until=date(2017, 1, 31),
    )

    series = dict(await queries.storage_series(parameters))

    assert series[date(2010, 12, 31)] == Decimal("0.14")
    assert date(2012, 6, 30) not in series
    assert series[date(2016, 11, 30)] == Decimal("0.03")
    assert series[date(2017, 1, 31)] == Decimal("0.023"), "the next tier is left out"


async def test_the_latest_rate_of_each_currency_is_read(storage: Storage, queries: PriceBenchmarkQueries) -> None:
    async with storage.database.connect() as connection, connection.begin():
        await connection.execute(
            text(
                "INSERT INTO fx_rates (currency, day, usd_per_unit, source) VALUES "
                "('EUR', '2026-10-01', 1.10, 'test'), ('EUR', '2026-10-16', 1.12, 'test')"
            )
        )

    rates = await queries.fx()

    assert rates == {"EUR": Decimal("1.12"), "USD": Decimal(1)}
    assert await queries.product(AWS, "Amazon EC2") is None


async def test_the_instance_history_keeps_closed_rows_of_the_regions_and_types_asked(
    storage: Storage, queries: PriceBenchmarkQueries
) -> None:
    shared = {"operation": "RunInstances", "Tenancy": "Shared"}
    await insert(
        storage,
        AWS,
        "old",
        shared,
        "0.12",
        instance_type="m5.large",
        os="Linux",
        since="2018-01-01",
        until="2019-01-01",
        kind="list-version",
    )
    await insert(storage, AWS, "new", shared, "0.096", instance_type="m5.large", os="Linux", since="2019-01-01")
    await insert(storage, AWS, "other-type", shared, instance_type="c5.large", os="Linux")
    await insert(storage, AWS, "other-region", shared, instance_type="m5.large", os="Linux", region="eu-west-3")
    parameters = InstanceHistoryParameters(
        provider=AWS,
        os=["Linux"],
        required=json.dumps(shared),
        absent=[],
        label_keys=[],
        regions=["us-east-1"],
        items=["m5.large"],
    )

    spans = await queries.instance_history(parameters)

    assert [(span[4], span[2], span[7].year, None if span[8] is None else span[8].year) for span in spans] == [
        ("old", Decimal("0.12"), 2018, 2019),
        ("new", Decimal("0.096"), 2019, None),
    ]
