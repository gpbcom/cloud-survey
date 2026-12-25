from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Callable, Dict, List, Optional, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.cloudru.crawler import CloudRuCrawler
from models.cloud.enums import CloudProvider, PriceModel, PriceSourceStatus, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]
COMPUTE = "/tariffs/evolution/evolution-compute"
DRAAS = "/tariffs/vmware/services/draas-v"


async def read(crawler: CloudRuCrawler, response: Response) -> List[Union[PriceItem, Request]]:
    return [result async for result in crawler._parse_prices(response)]


def prices(results: List[Union[PriceItem, Request]]) -> Dict[str, ServicePrice]:
    return {
        item["model"].sku_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], ServicePrice)
    }


@pytest.fixture
def crawler() -> CloudRuCrawler:
    crawler = CloudRuCrawler()
    crawler.use_prices(CloudProvider.CLOUD_RU, {}, 2.0)
    return crawler


@pytest.fixture
async def documents(crawler: CloudRuCrawler, price_page: PricePage) -> List[Request]:
    [request, _] = [request async for request in crawler._price_requests()]
    results = await read(crawler, price_page(request.url, "cloudru-tariffs-index.html", {}))
    return [result for result in results if isinstance(result, Request)]


async def document(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage, path: str, fixture: str
) -> Dict[str, ServicePrice]:
    request = next(request for request in documents if request.url.endswith(path))
    return prices(await read(crawler, price_page(request.url, fixture, request.meta)))


def test_the_navigation_lists_the_tariff_documents_with_their_service(
    crawler: CloudRuCrawler, documents: List[Request]
) -> None:
    compute = next(request for request in documents if request.url.endswith(COMPUTE))

    assert len(documents) == 109
    assert not any(request.url.endswith("/index") or "/archive" in request.url for request in documents)
    assert compute.meta[crawler.SERVICE_META] == "Evolution Compute"


async def test_an_instance_is_priced_by_the_hour_without_vat(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage
) -> None:
    found = await document(crawler, documents, price_page, COMPUTE, "cloudru-tariffs-evolution-compute.html")
    instance = found[f"{COMPUTE}/Виртуальная машина 12vCPU/24GB RAM/шт./час"]

    assert (instance.price, instance.unit, instance.vcpu, instance.memory_gib) == (
        Decimal("19.47"),
        PriceUnit.HOUR,
        12,
        Decimal(24),
    )
    assert (instance.attributes["vat"], instance.attributes["price_with_vat"]) == ("excluded", "23.7534")
    assert (instance.currency, instance.family, instance.effective_from) == ("RUB", "evolution", date(2026, 10, 14))


async def test_a_resource_is_priced_per_unit_and_period(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage
) -> None:
    found = await document(crawler, documents, price_page, DRAAS, "cloudru-tariffs-draas-v.html")
    memory = found[f"{DRAAS}/Виртуальная память, резерв ресурсов/ГБ/месяц"]

    assert (memory.price, memory.unit, memory.service) == (Decimal(93), PriceUnit.GIB_MONTH, "Резервный ЦОД (DRAAS) V")
    assert len(found) == 6


async def test_each_document_is_a_source(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage
) -> None:
    found = await document(crawler, documents, price_page, DRAAS, "cloudru-tariffs-draas-v.html")
    source = crawler.price_reads[f"https://cloud.ru/documents{DRAAS}"]

    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, len(found))


CONNECTIONS = "/tariffs/vmware/services/service-connections"
MBPS = "Мбит/с"  # noqa: RUF001
STORAGE = "/tariffs/advanced/services/object-storage"


async def test_a_grid_document_is_read_by_its_column_headers(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage
) -> None:
    found = await document(crawler, documents, price_page, COMPUTE, "cloudru-tariffs-evolution-compute-grid.html")
    instance = found[f"{COMPUTE}/Виртуальная машина 12vCPU/24GB RAM/шт./час"]

    assert len(found) == 5
    assert (instance.price, instance.unit, instance.vcpu, instance.memory_gib) == (
        Decimal("19.47"),
        PriceUnit.HOUR,
        12,
        Decimal(24),
    )
    assert (instance.attributes["vat"], instance.attributes["price_with_vat"]) == ("excluded", "23.7534")
    assert (instance.unit_raw, instance.effective_from) == ("шт./час", date(2026, 12, 7))


async def test_each_grid_of_a_document_is_read_under_its_own_headers(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage
) -> None:
    found = await document(crawler, documents, price_page, CONNECTIONS, "cloudru-tariffs-service-connections-grid.html")
    internet = found[
        f"{CONNECTIONS}/Предоставление безлимитного доступа в Интернет на гарантированной скорости 10 {MBPS}"
        f"/{MBPS}/месяц"
    ]

    assert len(found) == 8
    assert (internet.price, internet.unit_raw) == (Decimal(350), f"{MBPS}/месяц")


async def test_a_grid_traffic_row_is_priced_per_gib_sent_in_its_tier(
    crawler: CloudRuCrawler, documents: List[Request], price_page: PricePage
) -> None:
    found = await document(crawler, documents, price_page, STORAGE, "cloudru-tariffs-object-storage-grid.html")
    [download] = [
        price
        for price in found.values()
        if "(download.external) от 10240 до 51200 ГБ" in price.sku_key and price.unit == PriceUnit.GIB
    ]

    assert len(found) == 3
    assert (download.price, download.tier_start, download.tier_end) == (
        Decimal("0.05"),
        Decimal(10240),
        Decimal(51200),
    )


@pytest.mark.parametrize(
    ("name", "unit", "price", "expected"),
    [
        ("Виртуальная память, резерв ресурсов", "Гб", "93,00", PriceUnit.GIB_MONTH),
        (
            "БЯМ (партнерская модель) OpenAI: Whisper-1, транскрибация аудио (1 минута)",
            "шт",
            "0,84",
            PriceUnit.UNIT_MONTH,
        ),
        (
            "Сервис API Gateway (APIGW) Исходящий трафик API в публичные сети количество трафика (apig)",
            "ГБ.",
            "3,49",
            PriceUnit.GIB,
        ),
    ],
)
def test_a_unit_is_known_whatever_its_case_or_final_dot(
    crawler: CloudRuCrawler, name: str, unit: str, price: str, expected: PriceUnit
) -> None:
    row = {"Наименование": name, "Единица тарификации": unit, "Период тарификации": "месяц", "Цена, без НДС": price}

    found = crawler._row_price(row, "Service", f"https://cloud.ru/documents{CONNECTIONS}", None)

    assert found is not None
    assert (found.unit, found.unit_raw) == (expected, f"{unit}/месяц")


def test_a_long_instance_name_gives_way_to_its_flavor_code(crawler: CloudRuCrawler) -> None:
    name = (
        "Виртуальная машина (ECS) Linux тип GPU Computing-accelerated (P2s) NVIDIA V100 32 vCPU 256ГБ RAM "
        "(p2s.8xlarge.8.linux)"
    )
    row = {"Наименование": name, "Единица тарификации": "шт.", "Период тарификации": "час", "Цена, без НДС": "10"}

    price = crawler._row_price(row, "GPU", f"https://cloud.ru/documents{COMPUTE}", None)

    assert price is not None
    assert (price.instance_type, price.vcpu, price.memory_gib) == ("p2s.8xlarge.8.linux", 32, Decimal(256))


OBS = "https://cloud.ru/documents/tariffs/advanced/services/object-storage"
CDN = "https://cloud.ru/documents/tariffs/crs/cdn"


def tariff_row(name: str, price: str, period: str = "месяц") -> Dict[str, str]:
    return {"Наименование": name, "Единица тарификации": "ГБ", "Период тарификации": period, "Цена, без НДС": price}


@pytest.mark.parametrize(
    ("name", "start", "end"),
    [
        (
            "Сервис хранения (OBS) Standard storage выгрузка из хранилища внешняя (download.external) до 10240 ГБ",
            0,
            10240,
        ),
        (
            "Сервис хранения (OBS) Standard storage выгрузка из хранилища внешняя (download.external) от 51200 до "
            "153600 ГБ",
            51200,
            153600,
        ),
        (
            "Сервис хранения (OBS) Standard storage выгрузка из хранилища внешняя (download.external) от 153600 ГБ",
            153600,
            None,
        ),
    ],
)
def test_a_traffic_volume_is_priced_per_gib_sent_in_its_tier(
    crawler: CloudRuCrawler, name: str, start: int, end: Optional[int]
) -> None:
    price = crawler._row_price(tariff_row(name, "0,03"), "Object Storage Service", OBS, None)

    assert price is not None
    assert (price.unit, price.tier_start, price.tier_end) == (
        PriceUnit.GIB,
        Decimal(start),
        Decimal(end) if end is not None else None,
    )


def test_a_stored_volume_stays_per_gib_month(crawler: CloudRuCrawler) -> None:
    row = tariff_row("Сервис хранения (OBS) Standard storage хранение данных", "1,5")

    price = crawler._row_price(row, "Object Storage Service", OBS, None)

    assert price is not None
    assert (price.unit, price.tier_start) == (PriceUnit.GIB_MONTH, Decimal(0))


def test_a_traffic_package_is_a_prepaid_volume(crawler: CloudRuCrawler) -> None:
    row = tariff_row("Размещение информации в сети CDN Покупка пакета исходящего трафика 100 ТБ", "49500")

    price = crawler._row_price(row, "Сеть доставки контента (CDN-Видео)", CDN, None)

    assert price is not None
    assert (price.unit, price.unit_factor, price.price, price.model) == (
        PriceUnit.GIB,
        Decimal(102400),
        Decimal(49500),
        PriceModel.COMMITMENT,
    )
