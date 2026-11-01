from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Dict, List, Optional

import pytest
from sqlalchemy import text

from models.cloud.enums import CloudProvider, PriceSourceKind
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.products.product import CloudProduct
from models.correspondence.enums import MemberRole
from models.markets.values.fx_rate import FxRate
from storage.repositories.pricing.internals.evolution.item_price_parameters import ItemPriceParameters
from storage.repositories.pricing.price_evolution_queries import PriceEvolutionQueries
from storage.storage import Storage

pytestmark = pytest.mark.db

SOURCE = "https://prices.example/list"
KINDS = [PriceSourceKind.LIST_VERSION.value, PriceSourceKind.WAYBACK.value, PriceSourceKind.DATASET.value]
SINCE = date(2019, 1, 1)


def price(
    provider: CloudProvider,
    sku: str,
    amount: str,
    region: str,
    service: str,
    currency: str = "USD",
    kind: PriceSourceKind = PriceSourceKind.API,
    model: str = "on-demand",
) -> ServicePrice:
    return ServicePrice.model_validate(
        {
            "provider": provider.value,
            "sku_key": sku,
            "service": service,
            "region": region,
            "unit": "hour",
            "unit_raw": "Hrs",
            "price": amount,
            "currency": currency,
            "model": model,
            "source_url": SOURCE,
            "source_kind": kind.value,
        }
    )


async def catalogue(storage: Storage, provider: CloudProvider, names: Dict[str, List[str]]) -> Dict[str, int]:
    async with storage.catalogues.writer(provider, datetime(2026, 10, 1, tzinfo=UTC), 60.0) as writer:
        for name, categories in names.items():
            await writer.add(
                CloudProduct(
                    name=name,
                    description=name,
                    url=f"https://{provider.value}.example/{name}",
                    service_categories=categories,
                )
            )
        await writer.finish()
    pages = await storage.catalogues.live_pages(provider)
    products = {name: product for product, (name, _) in pages.items()}
    async with storage.database.connect() as connection, connection.begin():
        for name, categories in names.items():
            await connection.execute(
                text("UPDATE products SET service_categories = CAST(:categories AS text[]) WHERE id = :id"),
                {"categories": categories, "id": products[name]},
            )
    return products


async def snapshot(storage: Storage, run: str, year: int, prices: List[ServicePrice], live: datetime) -> None:
    await storage.prices.stage(run, prices)
    await storage.prices.backfill(run, CloudProvider.AWS.value, datetime(year, 1, 1, tzinfo=UTC), KINDS, live)


@pytest.fixture
async def seeded(storage: Storage) -> Dict[str, int]:
    aws = await catalogue(storage, CloudProvider.AWS, {"EC2": ["virtual-machines"], "Spot": ["virtual-machines"]})
    azure = await catalogue(storage, CloudProvider.AZURE, {"Virtual Machines": ["virtual-machines"]})
    gcp = await catalogue(storage, CloudProvider.GCP, {"Cloud Storage": ["object-storage"]})
    await storage.prices.stage(
        "aws-live",
        [
            price(CloudProvider.AWS, "a/1", "0.08", "us-east-1", "EC2"),
            price(CloudProvider.AWS, "b/1", "0.20", "eu-west-1", "EC2"),
            price(CloudProvider.AWS, "r/1", "0.05", "us-east-1", "EC2", model="reserved"),
            price(CloudProvider.AWS, "s/1", "0.03", "us-east-1", "Spot"),
        ],
    )
    await storage.prices.merge("aws-live", CloudProvider.AWS.value, [SOURCE])
    live = await storage.prices.live_start(CloudProvider.AWS.value, KINDS)
    assert live is not None
    archived = PriceSourceKind.LIST_VERSION
    await snapshot(
        storage,
        "s2020",
        2020,
        [
            price(CloudProvider.AWS, "a/1", "0.10", "us-east-1", "EC2", kind=archived),
            price(CloudProvider.AWS, "b/1", "0.20", "eu-west-1", "EC2", kind=archived),
        ],
        live,
    )
    await snapshot(
        storage,
        "s2021",
        2021,
        [
            price(CloudProvider.AWS, "a/1", "0.08", "us-east-1", "EC2", kind=archived),
            price(CloudProvider.AWS, "b/1", "0.20", "eu-west-1", "EC2", kind=archived),
        ],
        live,
    )
    await storage.prices.stage(
        "azure-live", [price(CloudProvider.AZURE, "c/1", "1.00", "westeurope", "VMs", currency="EUR")]
    )
    await storage.prices.merge("azure-live", CloudProvider.AZURE.value, [SOURCE])
    await storage.fx.upsert([FxRate(currency="EUR", day=date(2019, 1, 1), usd_per_unit=1.1)])
    await storage.price_links.add(
        "amazon-web-services", [("EC2", SOURCE, "", aws["EC2"]), ("Spot", SOURCE, "", aws["Spot"])]
    )
    await storage.price_links.add("microsoft-azure", [("VMs", SOURCE, "", azure["Virtual Machines"])])
    concept = await storage.correspondences.create("Virtual machines", None, [aws["EC2"], azure["Virtual Machines"]])
    await storage.correspondences.link(concept, aws["Spot"], MemberRole.PARTIAL)
    return {"ec2": aws["EC2"], "spot": aws["Spot"], "vm": azure["Virtual Machines"], "gcs": gcp["Cloud Storage"]}


async def test_the_pickers_list_the_priced_services_and_categories(storage: Storage, seeded: Dict[str, int]) -> None:
    queries = PriceEvolutionQueries(storage.database)

    categories = await queries.categories([])
    products = await queries.products(["amazon-web-services", "microsoft-azure"], "virtual-machines", 10)

    assert [(slug, count) for slug, _, count in categories] == [("virtual-machines", 3)], "Cloud Storage is unpriced"
    assert [name for _, _, name in products] == ["EC2", "Spot", "Virtual Machines"]
    assert [name for _, _, name in await queries.products([], "virtual-machines", 1)] == ["EC2", "Virtual Machines"]
    assert [name for _, _, name in await queries.named([seeded["vm"], seeded["ec2"]])] == ["Virtual Machines", "EC2"]


async def test_the_equivalents_follow_the_correspondences(storage: Storage, seeded: Dict[str, int]) -> None:
    queries = PriceEvolutionQueries(storage.database)

    equivalent = await queries.equivalents([seeded["ec2"]], [], False)
    with_partial = await queries.equivalents([seeded["ec2"]], [], True)

    assert [(row[2], row[3], row[4], row[6]) for row in equivalent] == [
        ("Virtual Machines", "Virtual machines", "equivalent", seeded["ec2"])
    ]
    assert sorted(row[2] for row in with_partial) == ["Spot", "Virtual Machines"]
    assert await queries.equivalents([seeded["ec2"]], ["google-cloud-platform"], True) == []


async def test_the_units_and_regions_of_a_service_are_sampled(storage: Storage, seeded: Dict[str, int]) -> None:
    queries = PriceEvolutionQueries(storage.database)

    assert await queries.units([seeded["ec2"]], True, 300) == [("hour", 2)]
    assert await queries.units([seeded["ec2"]], False, 300) == [("hour", 3)], "the reserved price counts too"
    assert await queries.regions([seeded["ec2"]], True, 300) == [("eu-west-1", 1), ("us-east-1", 1)]


def item_parameters(
    groups: List[str],
    providers: List[str],
    sku_keys: List[str],
    compare_keys: Optional[List[str]] = None,
    units: Optional[Dict[str, Decimal]] = None,
    regions: Optional[List[str]] = None,
    shown: Optional[Dict[str, str]] = None,
) -> ItemPriceParameters:
    conversions = units or {"hour": Decimal(1)}
    pages = shown or {}
    return ItemPriceParameters(
        groups=groups,
        providers=providers,
        sku_keys=sku_keys,
        compare_keys=compare_keys or [""] * len(groups),
        units=list(conversions),
        factors=list(conversions.values()),
        page_providers=list(pages),
        page_regions=list(pages.values()),
        regions=regions or [],
        on_demand=True,
        since=SINCE,
    )


async def test_the_sample_reads_the_current_prices_with_their_texts(storage: Storage, seeded: Dict[str, int]) -> None:
    queries = PriceEvolutionQueries(storage.database)

    sampled = await queries.sample([seeded["ec2"]], ["hour"], [], True, 300)
    regional = await queries.sample([seeded["ec2"]], ["hour"], ["eu-west-1"], True, 300)

    assert sorted((price[0], price[1], price[2], price[3], price[4], price[5]) for price in sampled) == [
        (seeded["ec2"], "amazon-web-services", "a/1", "hour", "api", "on-demand"),
        (seeded["ec2"], "amazon-web-services", "b/1", "hour", "api", "on-demand"),
    ], "the reserved price is not on demand"
    assert [(price[2], price[10], price[11]) for price in regional] == [("b/1", None, "eu-west-1")]
    assert await queries.sample([seeded["ec2"]], ["month"], [], True, 300) == []
    assert len(await queries.sample([seeded["ec2"]], ["hour"], [], False, 300)) == 3


async def test_the_monthly_items_follow_their_archived_history(storage: Storage, seeded: Dict[str, int]) -> None:
    queries = PriceEvolutionQueries(storage.database)
    ec2 = str(seeded["ec2"])

    rows = await queries.items(item_parameters([ec2, ec2], ["amazon-web-services"] * 2, ["a/1", "b/1"]))
    regional = await queries.items(
        item_parameters([ec2, ec2], ["amazon-web-services"] * 2, ["a/1", "b/1"], regions=["eu-west-1"])
    )

    by_month = {row[1]: row[2:] for row in rows}
    assert min(by_month) == date(2020, 1, 31)
    assert by_month[date(2020, 1, 31)] == (Decimal("0.15"), 2, None, 0, True)
    assert by_month[date(2020, 2, 29)] == (Decimal("0.15"), 2, Decimal(1), 2, True)
    assert by_month[date(2021, 1, 31)] == (Decimal("0.14"), 2, Decimal("0.9"), 2, True), "a/1 fell 20%, b/1 held"
    assert {row[2] for row in regional} == {Decimal("0.2")}
    assert await queries.items(item_parameters([], [], [])) == []


async def test_the_dimensions_with_the_longest_history_come_first(storage: Storage, seeded: Dict[str, int]) -> None:
    queries = PriceEvolutionQueries(storage.database)

    dimensions = await queries.dimensions([seeded["ec2"]], ["hour"], True, 300, 5)

    assert [(key, rows) for _, key, _, _, _, rows in dimensions] == [("a/1", 3), ("b/1", 2)]
    assert dimensions[0][2] == "EC2 us-east-1"


KEY = "d2s-v3||||||hour"


async def insert(
    storage: Storage,
    sku: str,
    price: str,
    since: datetime,
    until: Optional[datetime] = None,
    kind: str = "api",
    region: str = "eastus",
    unit: str = "hour",
    model: str = "on-demand",
    compare_key: Optional[str] = None,
    product: Optional[int] = None,
    provider: str = "microsoft-azure",
    currency: str = "USD",
) -> None:
    async with storage.database.connect() as connection, connection.begin():
        await connection.execute(
            text(
                "INSERT INTO service_prices (product_id, provider, sku_key, service, region, attributes, unit, "
                "unit_raw, unit_factor, price, currency, model, term, tier_start, source_url, source_kind, "
                "fingerprint, valid_from, valid_to, compare_key) VALUES (:product, :provider, :sku, 'VMs', :region, "
                "CAST('{}' AS jsonb), :unit, :unit, 1, :price, :currency, :model, 'none', 0, :source, :kind, :sku, "
                ":since, :until, :compare_key)"
            ),
            {
                "product": product,
                "provider": provider,
                "sku": sku,
                "region": region,
                "unit": unit,
                "price": Decimal(price),
                "model": model,
                "source": SOURCE,
                "kind": kind,
                "since": since,
                "until": until,
                "compare_key": compare_key,
                "currency": currency,
            },
        )


def day(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=UTC)


@pytest.fixture
async def machines(storage: Storage) -> int:
    products = await catalogue(storage, CloudProvider.AZURE, {"Virtual Machines": ["virtual-machines"]})
    vm = products["Virtual Machines"]
    await insert(storage, "az/d2s", "0.10", day(2026, 3), compare_key=KEY, product=vm)
    await insert(storage, "az/d2s-we", "0.11", day(2026, 3), region="westeurope", compare_key=KEY, product=vm)
    await insert(storage, "az/d4s", "0.20", day(2026, 3), compare_key="d4s-v3||||||hour", product=vm)
    await insert(storage, "az/plain", "0.30", day(2026, 3), product=vm)
    await insert(
        storage, "wb/d2s", "0.12", day(2025, 1), day(2025, 3), kind="wayback", region="global", compare_key=KEY
    )
    await insert(storage, "wb/other", "9.99", day(2025, 1), day(2025, 3), kind="wayback", compare_key="a0||||||hour")
    await insert(storage, "az/m", "73", day(2026, 3), unit="month", product=vm)
    await insert(storage, "az/m", "0", day(2025, 5), day(2025, 6), unit="month")
    await insert(storage, "az/m", "36.5", day(2025, 6), day(2025, 7), unit="month", model="free")
    return vm


async def test_an_item_follows_its_comparison_key_to_the_archived_pages(storage: Storage, machines: int) -> None:
    queries = PriceEvolutionQueries(storage.database)
    shown = {"microsoft-azure": "eastus"}

    keyed = await queries.items(item_parameters(["g"], ["microsoft-azure"], ["az/d2s"], [KEY], shown=shown))
    unkeyed = await queries.items(item_parameters(["g"], ["microsoft-azure"], ["az/d2s"], shown=shown))

    months = {row[1]: row for row in keyed}
    assert min(months) == date(2025, 1, 31), "the closed wayback row of the same item opens the line"
    assert (months[date(2025, 1, 31)][2], months[date(2025, 1, 31)][6]) == (Decimal("0.12"), True)
    assert date(2025, 3, 31) not in months, "the archive ends before the live prices start"
    assert months[date(2026, 3, 31)][2:] == (Decimal("0.1"), 1, None, 0, False), "a gap breaks the chain"
    assert months[date(2026, 4, 30)][4:6] == (Decimal(1), 1)
    assert min(row[1] for row in unkeyed) == date(2026, 3, 31), "without key, only its own history"


async def test_a_price_in_another_currency_is_converted_at_the_months_rate(storage: Storage, machines: int) -> None:
    await insert(storage, "az/eur", "1.00", day(2026, 3), currency="EUR", product=machines)
    await insert(storage, "az/sek", "1.00", day(2026, 3), currency="SEK", product=machines)
    await storage.fx.upsert([FxRate(currency="EUR", day=date(2019, 1, 1), usd_per_unit=1.1)])
    queries = PriceEvolutionQueries(storage.database)

    rows = await queries.items(item_parameters(["g", "g"], ["microsoft-azure"] * 2, ["az/eur", "az/sek"]))

    assert {row[2] for row in rows} == {Decimal("1.1")}, "a currency without rate is left out"
    assert {row[3] for row in rows} == {1}


async def test_a_monthly_price_is_read_in_the_unit_compared(storage: Storage, machines: int) -> None:
    queries = PriceEvolutionQueries(storage.database)
    units = {"hour": Decimal(1), "month": Decimal(1) / Decimal(730)}

    rows = await queries.items(item_parameters(["g"], ["microsoft-azure"], ["az/m"], units=units))
    unconverted = await queries.items(item_parameters(["g"], ["microsoft-azure"], ["az/m"]))

    assert {row[2] for row in rows} == {Decimal("0.1")}, "73 a month is 0.1 an hour"
    assert min(row[1] for row in rows) == date(2026, 3, 31), "the zero and free prices of 2025 are not read"
    assert unconverted == [], "a unit not read is not converted"


async def test_the_bridges_are_the_current_prices_of_archived_items_in_the_page_region(
    storage: Storage, machines: int
) -> None:
    queries = PriceEvolutionQueries(storage.database)
    shown = {"microsoft-azure": "eastus"}

    bridged = await queries.bridges([machines], ["microsoft-azure"], ["hour"], [], True, 10, shown)
    anywhere = await queries.bridges([machines], ["microsoft-azure"], ["hour"], [], True, 10, {})

    assert [(price[2], price[10], price[11]) for price in bridged] == [("az/d2s", KEY, "eastus")]
    assert sorted(price[2] for price in anywhere) == ["az/d2s", "az/d2s-we"], "a provider pricing the same everywhere"
    assert await queries.bridges([machines], ["scaleway"], ["hour"], [], True, 10, shown) == []
    assert await queries.bridges([], ["microsoft-azure"], ["hour"], [], True, 10, shown) == []


async def test_the_units_offered_leave_out_those_compared_to_nothing(storage: Storage, machines: int) -> None:
    await insert(storage, "az/fee", "5", day(2026, 3), unit="one-time", product=machines)
    await insert(storage, "az/odd", "5", day(2026, 3), unit="other", product=machines)
    queries = PriceEvolutionQueries(storage.database)

    units = dict(await queries.units([machines], True, 300))

    assert units == {"hour": 4, "month": 1}
