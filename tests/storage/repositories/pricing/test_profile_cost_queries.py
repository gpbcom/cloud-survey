from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Dict, List, Optional

import pytest
from sqlalchemy import text

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.profiles.profile_cost_history import ProfileCostHistory
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.products.product import CloudProduct
from models.pricing.profiles.profile_cost import ProfileCost
from storage.repositories.pricing.internals.profiles.item_cost_parameters import ItemCostParameters
from storage.repositories.pricing.profile_cost_queries import ProfileCostQueries
from storage.storage import Storage

pytestmark = pytest.mark.db

SCALEWAY, OVH = CloudProvider.SCALEWAY, CloudProvider.OVH
SINCE = date(2025, 1, 1)


def day(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=UTC)


async def product(storage: Storage, provider: CloudProvider, name: str) -> int:
    async with storage.catalogues.writer(provider, datetime(2026, 10, 1, tzinfo=UTC), 60.0) as writer:
        await writer.add(CloudProduct(name=name, description=name, url=f"https://{provider.value}.example/{name}"))
        await writer.finish()
    pages = await storage.catalogues.live_pages(provider)
    return next(found for found, (named, _) in pages.items() if named == name)


async def insert(
    storage: Storage,
    provider: CloudProvider,
    sku: str,
    unit: str,
    price: str,
    since: datetime,
    until: Optional[datetime] = None,
    family: Optional[str] = None,
    vcpu: Optional[int] = None,
    product_id: Optional[int] = None,
) -> None:
    async with storage.database.connect() as connection, connection.begin():
        await connection.execute(
            text(
                "INSERT INTO service_prices (product_id, provider, sku_key, service, family, region, vcpu, attributes, "
                "unit, unit_raw, unit_factor, price, currency, model, term, tier_start, source_url, source_kind, "
                "fingerprint, valid_from, valid_to) VALUES (:product_id, :provider, :sku, 'Service', :family, "
                "'global', :vcpu, CAST('{}' AS jsonb), :unit, :unit, 1, :price, 'USD', 'on-demand', 'none', 0, "
                "'https://prices.example', 'api', :sku, :since, :until)"
            ),
            {
                "product_id": product_id,
                "provider": provider.value,
                "sku": sku,
                "family": family,
                "vcpu": vcpu,
                "unit": unit,
                "price": Decimal(price),
                "since": since,
                "until": until,
            },
        )


@pytest.fixture
async def priced(storage: Storage) -> Dict[str, int]:
    bucket = await product(storage, SCALEWAY, "Object Storage")
    await product(storage, OVH, "Compute")
    await storage.correspondences.create("Object storage", None, [bucket])
    await insert(storage, SCALEWAY, "sw/dev1", "hour", "0.06", day(2025, 6), day(2026, 1), "instances", 2)
    await insert(storage, SCALEWAY, "sw/dev1", "hour", "0.05", day(2026, 1), family="instances", vcpu=2)
    await insert(storage, SCALEWAY, "sw/stardust", "hour", "0.01", day(2025, 1), family="instances", vcpu=1)
    await insert(storage, SCALEWAY, "sw/s3", "gib-month", "0.02", day(2025, 9), product_id=bucket)
    await insert(storage, OVH, "ovh/b2", "hour", "0.04", day(2025, 1), family="instances", vcpu=2)
    return {"bucket": bucket}


def machine_parameters(providers: List[str], vcpu: Optional[Decimal]) -> ItemCostParameters:
    return ItemCostParameters(
        providers=providers,
        products=[],
        family="Instances",
        units=["hour", "month"],
        factors=[Decimal(1), Decimal(1) / Decimal(730)],
        models=["on-demand"],
        term="none",
        vcpu=vcpu,
        memory_gib=None,
        storage_gib=None,
        os=None,
        regions=[],
        cheapest=40,
        since=SINCE,
    )


def profile() -> UsageProfile:
    return UsageProfile.model_validate(
        {
            "name": "Web shop",
            "items": [
                {"label": "VM", "family": "instances", "unit": "hour", "quantity": "730", "minimums": {"vcpu": "2"}},
                {"label": "Bucket", "concept": "Object storage", "unit": "gib-month", "quantity": "100"},
            ],
        }
    )


async def test_the_cheapest_machine_meeting_the_minimums_is_followed_back(
    storage: Storage, priced: Dict[str, int]
) -> None:
    queries = ProfileCostQueries(storage.database)

    rows = await queries.item_costs(machine_parameters(["scaleway"], Decimal(2)), scanned=True)
    any_size = await queries.item_costs(machine_parameters(["scaleway"], None), scanned=True)

    months = {month: price for _, month, price in rows}
    assert min(months) == date(2025, 6, 30), "the closed row of the machine opens its history"
    assert months[date(2025, 12, 31)] == Decimal("0.06")
    assert months[date(2026, 1, 31)] == Decimal("0.05")
    assert {price for _, _, price in any_size} >= {Decimal("0.01")}, "without minimum the smallest machine counts"


async def test_a_concept_item_is_priced_from_its_products(storage: Storage, priced: Dict[str, int]) -> None:
    queries = ProfileCostQueries(storage.database)

    products = await queries.concept_products("object STORAGE", ["scaleway", "ovh-cloud"])
    parameters = machine_parameters(["scaleway", "ovh-cloud"], None)
    parameters["products"], parameters["family"] = products, None
    parameters["units"], parameters["factors"] = ["gib-month"], [Decimal(1)]
    rows = await queries.item_costs(parameters, scanned=False)

    assert products == [priced["bucket"]]
    assert {(provider, price) for provider, _, price in rows} == {("scaleway", Decimal("0.02"))}
    assert min(month for _, month, _ in rows) == date(2025, 9, 30)
    assert await queries.concept_products("Nothing", ["scaleway"]) == []


async def test_a_profile_is_priced_month_by_month_at_each_provider(storage: Storage, priced: Dict[str, int]) -> None:
    history = ProfileCostHistory(storage, PricingConfigLoader().load().evolution)

    costs = await history.run(profile(), [SCALEWAY, OVH, CloudProvider.AZURE], since=SINCE)

    assert [cost.provider for cost in costs] == [SCALEWAY, OVH], "a provider pricing no item is left out"
    scaleway, ovh = costs
    points = dict(scaleway.points)
    assert min(points) == date(2025, 9, 30), "a month counts once every item is priced"
    assert points[date(2025, 9, 30)] == pytest.approx(730 * 0.06 + 100 * 0.02)
    assert points[date(2026, 1, 31)] == pytest.approx(730 * 0.05 + 100 * 0.02)
    assert scaleway.missing == []
    assert scaleway.breakdown == [("VM", pytest.approx(36.5)), ("Bucket", pytest.approx(2.0))]
    assert ovh == ProfileCost(provider=OVH, missing=["Bucket"]), "an item never priced leaves no point"


async def test_a_profile_without_item_is_not_priced(storage: Storage, priced: Dict[str, int]) -> None:
    history = ProfileCostHistory(storage, PricingConfigLoader().load().evolution)

    assert await history.run(UsageProfile.model_validate({"name": "Empty"}), [SCALEWAY]) == []
