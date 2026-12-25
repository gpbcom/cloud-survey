from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Dict, List, Optional

import pytest
from sqlalchemy import text

from storage.repositories.pricing.price_series_queries import PriceSeriesQueries
from storage.storage import Storage

pytestmark = pytest.mark.db

SYSTEMS, EXCLUDED = ["linux"], ["%gpu%"]
SINCE = date(2026, 1, 1)


async def machine(
    storage: Storage,
    provider: str,
    sku: str,
    region: str,
    price: str,
    service: str = "Compute",
    os: str = "Linux",
    until: Optional[datetime] = None,
) -> None:
    async with storage.database.connect() as connection, connection.begin():
        await connection.execute(
            text(
                "INSERT INTO service_prices (provider, sku_key, service, region, vcpu, os, attributes, unit, unit_raw, "
                "unit_factor, price, currency, model, term, tier_start, source_url, source_kind, fingerprint, "
                "valid_from, valid_to) VALUES (:provider, :sku, :service, :region, 2, :os, "
                "CAST('{\"operation\": \"RunInstances\"}' AS jsonb), 'hour', 'hour', 1, :price, 'USD', 'on-demand', "
                "'none', 0, 'https://prices.example', 'api', :sku, :since, :until)"
            ),
            {
                "provider": provider,
                "sku": sku,
                "service": service,
                "region": region,
                "os": os,
                "price": Decimal(price),
                "since": datetime(2026, 1, 1, tzinfo=UTC),
                "until": until,
            },
        )


@pytest.fixture
async def machines(storage: Storage) -> PriceSeriesQueries:
    await machine(storage, "amazon-web-services", "a1", "us-east-1", "0.10")
    await machine(storage, "amazon-web-services", "a2", "us-east-1", "0.12")
    await machine(storage, "amazon-web-services", "a3", "eu-west-1", "0.20")
    await machine(storage, "amazon-web-services", "gone", "ap-south-1", "0.30", until=datetime(2026, 2, 1, tzinfo=UTC))
    await machine(storage, "amazon-web-services", "gpu", "sa-east-1", "0.90", service="Compute GPU")
    await machine(storage, "amazon-web-services", "win", "ca-central-1", "0.50", os="Windows")
    await machine(storage, "scaleway", "s1", "fr-par", "0.04")
    await machine(storage, "scaleway", "s2", "nl-ams", "0.08")
    return PriceSeriesQueries(storage.database)


async def test_the_regions_of_the_current_compute_prices_are_listed_most_priced_first(
    machines: PriceSeriesQueries,
) -> None:
    regions = await machines.compute_regions(SYSTEMS, EXCLUDED)

    assert regions == [
        ("amazon-web-services", "us-east-1", 2),
        ("amazon-web-services", "eu-west-1", 1),
        ("scaleway", "fr-par", 1),
        ("scaleway", "nl-ams", 1),
    ], "no ended price, no excluded service, no other system"


@pytest.mark.parametrize(
    ("regions", "medians"),
    [
        # Every region: per vCPU 0.05, 0.06, 0.10 and 0.15 (the price ended in February still counts in January).
        ([], {"amazon-web-services": Decimal("0.08"), "scaleway": Decimal("0.03")}),
        (["amazon-web-services|eu-west-1"], {"amazon-web-services": Decimal("0.10"), "scaleway": Decimal("0.03")}),
    ],
)
async def test_a_provider_with_regions_picked_keeps_only_those(
    machines: PriceSeriesQueries, regions: List[str], medians: Dict[str, Decimal]
) -> None:
    rows = await machines.compute(SYSTEMS, EXCLUDED, regions, SINCE)

    january = {provider: price for provider, month, _, price, _ in rows if month == date(2026, 1, 31)}
    assert {provider: round(price, 2) for provider, price in january.items()} == medians
