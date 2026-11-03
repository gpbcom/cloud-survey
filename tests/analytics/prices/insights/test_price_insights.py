from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from analytics.prices.costing.usage_profile_seeder import UsageProfileSeeder
from analytics.prices.costing.workload_coster import WorkloadCoster
from analytics.prices.insights.free_tier_atlas import FreeTierAtlas
from analytics.prices.insights.price_history import PriceHistory
from analytics.prices.insights.unit_price_comparer import UnitPriceComparer
from conf import PRICE_PROFILES_PATH
from models.cloud.enums import CloudProvider, FreeOfferOrigin, PriceModel, PriceTerm
from models.cloud.prices.facts.free_tier import FreeTier
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.products.product import CloudProduct
from storage.storage import Storage

SOURCE = "https://prices.example/list"


def price(
    sku: str,
    amount: str,
    service: str = "Compute",
    unit: str = "hour",
    vcpu: Optional[int] = None,
    memory: Optional[int] = None,
    start: str = "0",
    end: Optional[str] = None,
    provider: str = "scaleway",
    source: str = SOURCE,
) -> ServicePrice:
    return ServicePrice.model_validate(
        {
            "provider": provider,
            "sku_key": sku,
            "service": service,
            "region": "fr-par",
            "vcpu": vcpu,
            "memory_gib": memory,
            "unit": unit,
            "unit_raw": unit,
            "price": amount,
            "currency": "EUR" if provider == "scaleway" else "USD",
            "tier_start": start,
            "tier_end": end,
            "source_url": source,
            "source_kind": "api",
        }
    )


async def catalogue(storage: Storage, provider: CloudProvider, names: List[str]) -> Dict[str, int]:
    async with storage.catalogues.writer(provider, datetime(2026, 10, 1, tzinfo=UTC), 60.0) as writer:
        for name in names:
            await writer.add(CloudProduct(name=name, description=name, url=f"https://{provider.value}.example/{name}"))
        await writer.finish()
    pages = await storage.catalogues.live_pages(provider)
    return {name: product for product, (name, _) in pages.items()}


async def crawl(storage: Storage, run: str, provider: str, prices: List[ServicePrice]) -> None:
    await storage.prices.stage(run, prices)
    await storage.prices.merge(run, provider, [SOURCE])


async def test_the_history_of_a_product_follows_its_changed_prices(storage: Storage) -> None:
    products = await catalogue(storage, CloudProvider.SCALEWAY, ["Instances"])
    await crawl(storage, "run-1", "scaleway", [price("dev1-s/1", "0.010"), price("dev1-m/1", "0.020")])
    await crawl(storage, "run-2", "scaleway", [price("dev1-s/1", "0.012"), price("dev1-m/1", "0.020")])
    await storage.price_links.add("scaleway", [("Compute", SOURCE, "", products["Instances"])])

    series = await PriceHistory(storage).product_series(products["Instances"])

    by_key = {one.sku_key: [point.price for point in one.points] for one in series}
    assert by_key == {"dev1-s/1": [Decimal("0.010"), Decimal("0.012")], "dev1-m/1": [Decimal("0.020")]}
    assert series[0].sku_key == "dev1-s/1", "the most recently changed first"


async def test_the_unit_prices_of_a_concept_are_compared(storage: Storage) -> None:
    products = await catalogue(storage, CloudProvider.SCALEWAY, ["Instances", "Elastic Metal"])
    await crawl(
        storage,
        "run-1",
        "scaleway",
        [
            price("a/1", "0.01"),
            price("b/1", "0.03"),
            price("c/1", "0.05"),
            price("m/1", "0.40", service="Metal"),
        ],
    )
    await storage.price_links.add(
        "scaleway",
        [("Compute", SOURCE, "", products["Instances"]), ("Metal", SOURCE, "", products["Elastic Metal"])],
    )
    concept = await storage.correspondences.create("Virtual machines", None, list(products.values()))

    compared = await UnitPriceComparer(storage).compare(concept, currency="EUR")

    assert [(one.product, one.cheapest, one.median, one.prices) for one in compared] == [
        ("Instances", Decimal("0.01"), Decimal("0.03"), 3),
        ("Elastic Metal", Decimal("0.40"), Decimal("0.40"), 1),
    ]


async def test_the_atlas_gathers_free_tiers_free_prices_and_statements(storage: Storage) -> None:
    products = await catalogue(storage, CloudProvider.SCALEWAY, ["Object Storage", "Scaleway CLI"])
    statement = "https://scaleway.example/cli#price-coverage"
    await crawl(
        storage,
        "run-1",
        "scaleway",
        [
            price("s3/0", "0", service="Object Storage", unit="gib-month", end="75"),
            price("s3/75", "0.0000163", service="Object Storage", unit="gib-month", start="75"),
            price("curated/Scaleway CLI", "0", service="Scaleway CLI", unit="other", source=statement),
        ],
    )
    await storage.price_links.add(
        "scaleway",
        [
            ("Object Storage", SOURCE, "", products["Object Storage"]),
            ("Scaleway CLI", statement, "", products["Scaleway CLI"]),
        ],
    )
    tier = FreeTier.model_validate(
        {
            "provider": "scaleway",
            "free_key": "object-storage",
            "service": "Scaleway Object Storage (S3)",
            "kind": "always-free",
            "quantity": "75",
            "unit": "gib-month",
            "source_url": SOURCE,
            "source_kind": "page",
        }
    )
    await storage.free_tiers.stage("run-3", [tier])
    await storage.free_tiers.merge("run-3", "scaleway", [SOURCE])

    offers = await FreeTierAtlas(storage).atlas(list(products.values()))

    assert sorted((offer.origin, offer.service, offer.quantity) for offer in offers) == [
        (FreeOfferOrigin.FREE_TIER, "Scaleway Object Storage (S3)", Decimal(75)),
        (FreeOfferOrigin.STATEMENT, "Scaleway CLI", None),
        (FreeOfferOrigin.ZERO_PRICE, "Object Storage", Decimal(75)),
    ]


async def test_a_workload_is_costed_by_minimums_and_cached(storage: Storage) -> None:
    await crawl(
        storage,
        "run-1",
        "amazon-web-services",
        [
            price("small.a.1", "0.02", vcpu=1, memory=2, provider="amazon-web-services"),
            price("large.a.1", "0.08", vcpu=2, memory=8, provider="amazon-web-services"),
            price("huge.a.1", "0.30", vcpu=8, memory=32, provider="amazon-web-services"),
            price("gone.a.1", "0.01", vcpu=8, memory=32, provider="amazon-web-services").model_copy(
                update={"attributes": {"status": "end_of_sale"}}
            ),
            price("large.r.1", "0.05", vcpu=2, memory=8, provider="amazon-web-services").model_copy(
                update={"model": PriceModel.RESERVED, "term": PriceTerm.ONE_YEAR}
            ),
        ],
    )
    profile = UsageProfile.model_validate(
        {
            "name": "Fleet",
            "items": [{"label": "VMs", "unit": "hour", "quantity": "730", "minimums": {"vcpu": 2, "memory_gib": 4}}],
        }
    )
    await storage.usage_profiles.create(profile)
    coster = WorkloadCoster(storage)

    [quote] = await coster.quotes(profile, [CloudProvider.AWS])
    [cached] = await coster.quotes(profile, [CloudProvider.AWS])

    assert quote.monthly_total == Decimal("58.40")
    assert quote.breakdown[0]["sku_key"] == "large.a.1"
    assert cached.computed_at is not None
    assert (await coster.quote(profile, CloudProvider.SCALEWAY)).monthly_total is None
    committed = await coster.quote(profile, CloudProvider.AWS, commitment=PriceTerm.ONE_YEAR)
    assert (committed.monthly_total, committed.options) == (Decimal("36.50"), "free-tiers-usd-1y")


async def test_the_default_profiles_are_written_once(storage: Storage, tmp_path: Path) -> None:
    path = tmp_path / "profiles.yaml"
    path.write_text(
        "profiles:\n  - {name: Web, items: [{label: VM, unit: hour, quantity: 730}]}\n  - {name: Bad, items: x}\n",
        encoding="utf-8",
    )
    seeder = UsageProfileSeeder(storage, path)

    assert await seeder.seed() == 1
    assert await seeder.seed() == 0
    assert [profile.name for profile in await storage.usage_profiles.list()] == ["Web"]
    shipped = yaml.safe_load(PRICE_PROFILES_PATH.read_text(encoding="utf-8"))[UsageProfileSeeder.PROFILES]
    assert len(UsageProfileSeeder(storage).defaults()) == len(shipped), "every shipped profile is valid"


async def test_a_concept_item_takes_the_prices_of_an_equivalent_unit(storage: Storage) -> None:
    products = await catalogue(storage, CloudProvider.SCALEWAY, ["Object Storage"])
    await crawl(storage, "run-1", "scaleway", [price("s3/hour", "0.00002", service="Object Storage", unit="gib-hour")])
    await storage.price_links.add("scaleway", [("Object Storage", SOURCE, "", products["Object Storage"])])
    await storage.correspondences.create("Object storage", None, list(products.values()))
    profile = UsageProfile.model_validate(
        {
            "name": "Archive",
            "items": [{"label": "Bucket", "concept": "Object storage", "unit": "gib-month", "quantity": "100"}],
        }
    )

    quote = await WorkloadCoster(storage).quote(profile, CloudProvider.SCALEWAY, currency="EUR")

    assert quote.monthly_total == Decimal("1.46"), "100 GiB for 730 hours at 0.00002 EUR a GiB-hour"
    assert quote.breakdown[0]["price_unit"] == "gib-hour"
    assert Decimal(str(quote.breakdown[0]["unit_price"])) == Decimal("0.0146"), "per GiB-month"
