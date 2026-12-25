from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Optional, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.azure.crawler import AzureCrawler
from crawler.cloud.base import PriceItem
from models.cloud.enums import CloudProvider, PriceComponent, PriceModel, PriceSourceStatus, PriceTerm, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]
NEXT = "https://prices.azure.com:443/api/retail/prices?api-version=2023-01-01-preview&$skip=1000"
VM = "DZH318Z0D1L7/00WP/003dea30-2b48-58f3-9adf-f7cbb5159f08/Consumption//0.0"
SOURCE = AzureCrawler.PRICES_URL + "&%24filter=serviceFamily+eq+%27Compute%27+and+priceType+eq+%27Consumption%27"
META: Dict[str, JsonValue] = {AzureCrawler.PRICE_SOURCE: SOURCE}


async def read(crawler: AzureCrawler, response: Response) -> List[Union[PriceItem, Request]]:
    return [result async for result in crawler._parse_prices(response)]


def prices(results: List[Union[PriceItem, Request]]) -> Dict[str, ServicePrice]:
    return {
        item["model"].sku_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], ServicePrice)
    }


@pytest.fixture
def crawler() -> AzureCrawler:
    crawler = AzureCrawler()
    crawler.use_prices(CloudProvider.AZURE, {}, 2.0)
    crawler.price_rows = {}
    return crawler


@pytest.fixture
async def pages(crawler: AzureCrawler, price_page: PricePage) -> List[Union[PriceItem, Request]]:
    first = await read(crawler, price_page(SOURCE, "azure-prices-page-1.json", META))
    return first + await read(crawler, price_page(NEXT, "azure-prices-page-2.json", META))


async def test_the_pages_are_followed_and_the_api_recorded_after_the_last(
    crawler: AzureCrawler, price_page: PricePage
) -> None:
    first = await read(crawler, price_page(SOURCE, "azure-prices-page-1.json", META))

    requests = [request for request in first if isinstance(request, Request)]
    assert [(request.url, request.meta[crawler.PRICE_SOURCE]) for request in requests] == [(NEXT, SOURCE)]
    assert SOURCE not in crawler.price_reads
    found = prices(first + await read(crawler, price_page(NEXT, "azure-prices-page-2.json", META)))
    source = crawler.price_reads[SOURCE]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, 14)
    assert {price.source_url for price in found.values()} == {SOURCE}


async def test_the_api_is_read_as_listings_of_fewer_than_a_million_items(crawler: AzureCrawler) -> None:
    requests = [request async for request in crawler._price_requests() if crawler.PRICE_SOURCE in request.meta]

    assert requests[0].url == SOURCE
    assert [request.meta[crawler.PRICE_SOURCE] for request in requests] == [request.url for request in requests]
    assert len(requests) == 3


async def test_a_virtual_machine_has_its_savings_plans(pages: List[Union[PriceItem, Request]]) -> None:
    found = prices(pages)
    machine = found[VM]

    assert (machine.service, machine.family, machine.region, machine.os) == (
        "Virtual Machines",
        "Compute",
        "westeurope",
        "linux",
    )
    assert (machine.price, machine.unit, machine.model, machine.currency) == (
        Decimal("2.432"),
        PriceUnit.HOUR,
        PriceModel.ON_DEMAND,
        "USD",
    )
    assert machine.instance_type == "Standard_E32_v4"
    plans = {price.term: price.model for key, price in found.items() if key.startswith(f"{VM}/savings-plan/")}
    assert plans == {PriceTerm.ONE_YEAR: PriceModel.SAVINGS_PLAN, PriceTerm.THREE_YEARS: PriceModel.SAVINGS_PLAN}


async def test_a_reservation_is_priced_per_year_of_its_term(pages: List[Union[PriceItem, Request]]) -> None:
    found = prices(pages)
    three = found["DZH318Z0D1L7/01RJ/003dea30-2b48-58f3-9adf-f7cbb5159f08/Reservation/3 Years/0.0"]

    assert (three.model, three.term, three.unit, three.unit_factor, three.price) == (
        PriceModel.RESERVED,
        PriceTerm.THREE_YEARS,
        PriceUnit.YEAR,
        Decimal(3),
        Decimal(24287),
    )
    assert three.unit_raw == "3 Years"


async def test_a_windows_machine_has_its_os(pages: List[Union[PriceItem, Request]]) -> None:
    assert {price.os for price in prices(pages).values() if price.service == "Virtual Machines"} == {
        "linux",
        "windows",
    }


async def test_the_tiers_start_at_their_minimum(pages: List[Union[PriceItem, Request]]) -> None:
    tiers = sorted(
        (price.tier_start, price.price) for price in prices(pages).values() if price.sku_key.startswith("DZH318Z0BPH7/")
    )

    assert tiers == [
        (Decimal(0), Decimal("0.045")),
        (Decimal(51200), Decimal("0.0432")),
        (Decimal(512000), Decimal("0.0414")),
    ]


@pytest.mark.parametrize(
    ("measure", "unit", "factor"),
    [
        ("10K", PriceUnit.REQUEST, Decimal(10_000)),
        ("1", PriceUnit.UNIT, Decimal(1)),
        ("1/Day", PriceUnit.UNIT_HOUR, Decimal(24)),
        ("1 GB/Month", PriceUnit.GIB_MONTH, Decimal(1)),
        ("100 Seconds", PriceUnit.SECOND, Decimal(100)),
        ("1 MB", PriceUnit.GIB, Decimal(1) / Decimal(1024)),
        ("1 Parsec", PriceUnit.OTHER, Decimal(1)),
    ],
)
def test_the_units_of_measure(crawler: AzureCrawler, measure: str, unit: PriceUnit, factor: Decimal) -> None:
    assert crawler._measure_unit(measure) == (unit, factor)


async def test_a_dev_test_price_is_kept_apart(pages: List[Union[PriceItem, Request]]) -> None:
    dev = [price for price in prices(pages).values() if "/DevTestConsumption/" in price.sku_key]

    assert [(price.attributes["type"], price.unit_factor) for price in dev] == [("DevTestConsumption", Decimal(1))]


@pytest.fixture
async def spot_page(crawler: AzureCrawler, price_page: PricePage) -> Dict[str, ServicePrice]:
    return prices(await read(crawler, price_page(SOURCE, "azure-prices-spot.json", META)))


@pytest.mark.parametrize(
    ("key", "sku_name"),
    [
        ("DZH318Z0BQ50/02P8/feb87166-5659-592a-afdc-f56e7927f3f3/Consumption//0.0", "D2s v3 Spot"),
        ("DZH318Z0BQ50/00VB/4558f69a-fd4a-4685-a142-b47d46ab9226/Consumption//0.0", "D2s v3 Low Priority"),
        ("DZH318Z0BPWB/0096/547e424c-7996-4378-b077-c192d1efcddd/Consumption//0.0", "A1 v2 Low Priority"),
    ],
)
async def test_a_spot_or_low_priority_meter_is_a_spot_price(
    spot_page: Dict[str, ServicePrice], key: str, sku_name: str
) -> None:
    price = spot_page[key]

    assert (price.model, price.term, price.unit) == (PriceModel.SPOT, PriceTerm.NONE, PriceUnit.HOUR)
    assert price.attributes["skuName"] == sku_name


async def test_a_pay_as_you_go_meter_stays_on_demand_with_its_savings_plans(
    spot_page: Dict[str, ServicePrice],
) -> None:
    key = "DZH318Z0BQ50/00V9/f052e8d7-f936-4165-af21-bf7c12c22216/Consumption//0.0"

    assert spot_page[key].model is PriceModel.ON_DEMAND
    assert {spot_page[f"{key}/savings-plan/{term}"].model for term in ("1 Year", "3 Years")} == {
        PriceModel.SAVINGS_PLAN
    }
    assert len(spot_page) == 6


@pytest.mark.parametrize(
    ("key", "component"),
    [
        ("DZH318Z0CBTJ/01CM/7667394a-a091-5af0-82d4-9d1d2717a1e8/Consumption//0.0", PriceComponent.ADD_ON),
        ("DZH318Z0BJS1/004B/ec261b3c-8b52-5789-a5fc-9adb5146eee0/Consumption//0.0", PriceComponent.LICENCE),
        ("DZH318Z0BPH7/00BJ/10e5ee74-8fd6-4972-909f-65a83f92f0ce/Consumption//0.0", None),
    ],
)
async def test_a_storage_feature_or_a_licence_is_a_part_of_an_offer(
    crawler: AzureCrawler, price_page: PricePage, key: str, component: Optional[PriceComponent]
) -> None:
    components = prices(await read(crawler, price_page(SOURCE, "azure-prices-components.json", META)))

    assert components[key].attributes.get(ServicePrice.COMPONENT_KEY) == component
