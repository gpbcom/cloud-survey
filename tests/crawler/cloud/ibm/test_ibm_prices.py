from __future__ import annotations

from decimal import Decimal
from typing import Callable, Dict, List, Union

import pytest
from pydantic import JsonValue
from scrapling.spiders import Request, Response

from crawler.cloud.base import PriceItem
from crawler.cloud.ibm.crawler import IBMCloudCrawler
from models.cloud.enums import (
    CloudProvider,
    PriceComponent,
    PriceModel,
    PriceSourceStatus,
    PriceTerm,
    PriceUnit,
)
from models.cloud.prices.facts.service_price import ServicePrice

PricePage = Callable[[str, str, Dict[str, JsonValue]], Response]
PLAN: Dict[str, JsonValue] = {
    IBMCloudCrawler.PRICE_STAGE: "pricing",
    IBMCloudCrawler.SERVICE_META: "Virtual Server for VPC",
    IBMCloudCrawler.SERVICE_NAME_META: "is.instance",
    IBMCloudCrawler.PLAN_META: "plan-bx3d",
    IBMCloudCrawler.PLAN_NAME_META: "bx3d-128x640",
}
INSTANCE_PLAN: Dict[str, JsonValue] = {
    **PLAN,
    IBMCloudCrawler.PLAN_META: "63914630-34db-4ca1-97da-996834114f6d",
    IBMCloudCrawler.PLAN_NAME_META: "bxf-4x16",
}
RESERVATION_PLAN: Dict[str, JsonValue] = {
    **PLAN,
    IBMCloudCrawler.SERVICE_META: "IBM Cloud Reservations for VPC",
    IBMCloudCrawler.SERVICE_NAME_META: "is.reservation",
    IBMCloudCrawler.PLAN_META: "0229d6f4-aa2e-414d-bfa7-07ff100191c7",
    IBMCloudCrawler.PLAN_NAME_META: "0229d6f4-aa2e-414d-bfa7-07ff100191c7",
}


async def read(crawler: IBMCloudCrawler, response: Response) -> List[Union[PriceItem, Request]]:
    return [result async for result in crawler._parse_prices(response)]


def prices(results: List[Union[PriceItem, Request]]) -> Dict[str, ServicePrice]:
    return {
        item["model"].sku_key: item["model"]
        for item in results
        if isinstance(item, dict) and isinstance(item["model"], ServicePrice)
    }


def missing(url: str, meta: Dict[str, JsonValue]) -> Response:
    return Response(
        url=url, content=b"{}", status=404, reason="Not Found", cookies={}, headers={}, request_headers={}, meta=meta
    )


@pytest.fixture
def crawler() -> IBMCloudCrawler:
    crawler = IBMCloudCrawler()
    crawler.use_prices(CloudProvider.IBM, {}, 2.0)
    crawler.price_pending = 1
    return crawler


async def test_the_services_page_requests_the_next_page_and_the_active_services_plans(
    crawler: IBMCloudCrawler, price_page: PricePage
) -> None:
    meta: Dict[str, JsonValue] = {crawler.PRICE_STAGE: "services", crawler.OFFSET_META: 0}
    results = await read(crawler, price_page(crawler.SERVICES_URL.format(offset=0), "ibm-services.json", meta))

    urls = [result.url for result in results if isinstance(result, Request)]
    assert urls == [
        crawler.SERVICES_URL.format(offset=3),
        crawler.PLANS_URL.format(id="databases-for-elasticsearch", offset=0),
        crawler.PLANS_URL.format(id="20aaec51-7943-4509-a180-5360036fd649", offset=0),
    ]
    assert crawler.price_pending == 3


async def test_a_lite_plan_is_free_and_the_others_have_their_pricing_requested(
    crawler: IBMCloudCrawler, price_page: PricePage
) -> None:
    meta: Dict[str, JsonValue] = {crawler.PRICE_STAGE: "plans", crawler.SERVICE_META: "Object Storage"}
    results = await read(crawler, price_page("https://plans", "ibm-plans.json", meta))

    requests = [result for result in results if isinstance(result, Request)]
    assert [request.meta[crawler.PLAN_NAME_META] for request in requests] == ["cos-one-rate-plan", "standard"]
    lite = next(iter(prices(results).values()))
    assert (lite.model, lite.price, lite.service, lite.unit) == (
        PriceModel.FREE,
        Decimal(0),
        "Object Storage",
        PriceUnit.OTHER,
    )


async def test_a_plan_pricing_has_one_price_per_metric_and_tier(
    crawler: IBMCloudCrawler, price_page: PricePage
) -> None:
    found = prices(await read(crawler, price_page("https://pricing", "ibm-plan-pricing.json", PLAN)))

    first, second, last = (found[f"plan-bx3d@global/part-is.redhatOS/{index}"] for index in range(3))
    assert (first.tier_start, first.tier_end, first.price) == (Decimal(0), Decimal(8), Decimal("0.01717"))
    assert (second.tier_start, second.tier_end) == (Decimal(8), Decimal(127))
    assert (last.tier_start, last.tier_end, last.price) == (Decimal(127), None, Decimal("0.00909"))
    assert (first.unit, first.currency, first.region) == (PriceUnit.VCPU_HOUR, "USD", "global")
    assert (first.instance_type, first.vcpu, first.memory_gib) == ("bx3d-128x640", Decimal(128), Decimal(640))
    assert str(first.effective_from) == "2026-10-01"
    windows = found["plan-bx3d@global/part-is.windowsOS/0"]
    assert (windows.tier_start, windows.tier_end, windows.price) == (Decimal(0), None, Decimal("0.05151"))
    assert found["plan-bx3d@global/part-is.windowsOS-BYOL/0"].model is PriceModel.FREE


async def test_a_plan_priced_by_region_is_read_from_its_deployments(
    crawler: IBMCloudCrawler, price_page: PricePage
) -> None:
    fallback = await read(crawler, missing("https://pricing/plan", PLAN))

    assert [request.url for request in fallback if isinstance(request, Request)] == [
        crawler.DEPLOYMENTS_URL.format(id="plan-bx3d")
    ]
    meta: Dict[str, JsonValue] = {**PLAN, crawler.PRICE_STAGE: "deployments"}
    listing = await read(crawler, price_page("https://deployments", "ibm-deployments.json", meta))
    assert [request.meta[crawler.DEPLOYMENT_META] for request in listing if isinstance(request, Request)] == [
        "databases-for-postgresql-standard:au-syd",
        "databases-for-postgresql-standard:br-sao",
    ]
    regional = prices(await read(crawler, price_page("https://pricing/au-syd", "ibm-deployment-pricing.json", PLAN)))
    assert {price.region for price in regional.values()} == {"au-syd"}
    assert all(key.startswith("plan-bx3d@au-syd/") for key in regional)


async def test_a_region_without_pricing_is_not_public(crawler: IBMCloudCrawler) -> None:
    meta: Dict[str, JsonValue] = {**PLAN, crawler.DEPLOYMENT_META: "plan-bx3d:eu-de"}
    found = prices(await read(crawler, missing("https://pricing/eu-de", meta)))

    assert [(price.sku_key, price.model, price.region) for price in found.values()] == [
        ("plan-bx3d@eu-de/plan", PriceModel.NOT_PUBLIC, "eu-de")
    ]
    assert crawler.price_failures == set()


async def test_a_pricing_without_metric_is_not_public(crawler: IBMCloudCrawler, price_page: PricePage) -> None:
    response = Response(
        url="https://pricing",
        content=b'{"deployment_location": "global", "metrics": null}',
        status=200,
        reason="OK",
        cookies={},
        headers={},
        request_headers={},
        meta=PLAN,
    )

    found = prices(await read(crawler, response))
    assert [(price.model, price.reason) for price in found.values()] == [
        (PriceModel.NOT_PUBLIC, IBMCloudCrawler.NO_PRICING_REASON)
    ]


async def test_the_catalog_is_recorded_once_nothing_is_pending(crawler: IBMCloudCrawler, price_page: PricePage) -> None:
    await read(crawler, price_page("https://pricing", "ibm-plan-pricing.json", PLAN))

    source = crawler.price_reads[crawler.GLOBAL_CATALOG_URL]
    assert (source.status, source.rows) == (PriceSourceStatus.FETCHED, crawler.price_rows)
    assert crawler.price_rows > 0


async def test_a_failure_keeps_the_catalog_unrecorded(crawler: IBMCloudCrawler) -> None:
    crawler.price_pending = 2
    blocked = Response(
        url="https://plans",
        content=b"",
        status=500,
        reason="Error",
        cookies={},
        headers={},
        request_headers={},
        meta={},
    )

    await read(crawler, blocked)
    assert crawler.price_failures == {"https://plans"}
    assert crawler.GLOBAL_CATALOG_URL not in crawler.price_reads


@pytest.mark.parametrize(
    ("charge", "unit"),
    [
        ({"charge_unit": "Gigabyte-Month", "charge_unit_name": "GIGABYTE_MONTHS"}, PriceUnit.GIB_MONTH),
        ({"charge_unit": "Instance-Hour", "charge_unit_name": "INSTANCE_HOURS"}, PriceUnit.HOUR),
        ({"charge_unit": "API Call", "charge_unit_name": "API_CALLS", "charge_unit_quantity": 1000}, PriceUnit.REQUEST),
        ({"charge_unit": "Fortnight", "charge_unit_name": "FORTNIGHTS"}, PriceUnit.OTHER),
    ],
)
def test_the_charge_units(crawler: IBMCloudCrawler, charge: Dict[str, JsonValue], unit: PriceUnit) -> None:
    assert crawler._charge_unit(charge)[0] is unit


@pytest.mark.parametrize(
    ("charge", "unit", "factor"),
    [
        ({"charge_unit": "Terabyte-Hour", "charge_unit_name": "BLOCK_TERABYTE_HOURS"}, PriceUnit.GIB_HOUR, 1024),
        (
            {
                "charge_unit": "10 Terabyte-Hours",
                "charge_unit_name": "BLOCK_TEN_TERABYTE_HOURS",
                "charge_unit_quantity": 10,
            },
            PriceUnit.GIB_HOUR,
            10240,
        ),
        ({"charge_unit": "Terabyte-Hour", "charge_unit_name": "POWER_IAAS_VTL_CORE_HOUR"}, PriceUnit.GIB_HOUR, 1024),
        ({"charge_unit": "TERABYTE_MONTHS", "charge_unit_name": "TERABYTE_MONTHS"}, PriceUnit.GIB_MONTH, 1024),
        (
            {
                "charge_unit": "Terabyte-transmitted",
                "charge_unit_name": "TERABYTE_TRANSMITTED_AWS_INTERNET_DATA_TRANSFER",
            },
            PriceUnit.GIB,
            1024,
        ),
        (
            {
                "charge_unit": "Capacity Unit-Hour",
                "charge_unit_name": "CAPACITY_UNIT_HOURS",
                "charge_unit_quantity": 50,
            },
            PriceUnit.UNIT_HOUR,
            50,
        ),
        (
            {"charge_unit": "Thousand Capacity Unit Hours", "charge_unit_name": "THOUSAND_CAPACITY_UNIT_HOURS"},
            PriceUnit.UNIT_HOUR,
            1000,
        ),
        (
            {"charge_unit": "API Call", "charge_unit_name": "API_CALL_HOURS", "charge_unit_quantity": 1000},
            PriceUnit.REQUEST,
            1000,
        ),
        (
            {"charge_unit": "Hundred Thousand API Calls", "charge_unit_name": "HUNDRED_THOUSAND_API_CALLS"},
            PriceUnit.REQUEST,
            100_000,
        ),
        ({"charge_unit": "Million Request Event", "charge_unit_name": "MILLION_EVENTS"}, PriceUnit.REQUEST, 1_000_000),
        (
            {"charge_unit": "Instance-Hour", "charge_unit_name": "HOST_FORTYEIGHT_ONEHUNDREDNINETYTWO_FLEX"},
            PriceUnit.HOUR,
            1,
        ),
    ],
)
def test_the_charge_units_and_their_scale(
    crawler: IBMCloudCrawler, charge: Dict[str, JsonValue], unit: PriceUnit, factor: int
) -> None:
    assert crawler._charge_unit(charge) == (unit, Decimal(factor))


async def test_an_instance_plan_states_its_spot_burstable_and_licence_parts(
    crawler: IBMCloudCrawler, price_page: PricePage
) -> None:
    found = prices(await read(crawler, price_page("https://pricing", "ibm-instance-pricing.json", INSTANCE_PLAN)))

    plan = "63914630-34db-4ca1-97da-996834114f6d@us-east"
    instance = found[f"{plan}/part-is.instance-hours-bxf-4x16/0"]
    assert (instance.model, instance.price, instance.vcpu, instance.memory_gib) == (
        PriceModel.ON_DEMAND,
        Decimal("0.193"),
        Decimal(4),
        Decimal(16),
    )
    assert ServicePrice.COMPONENT_KEY not in instance.attributes
    spot = found[f"{plan}/part-is.spot-bxf-4x16/0"]
    assert (spot.model, spot.price, spot.instance_type) == (PriceModel.SPOT, Decimal("0.048167"), "bxf-4x16")
    burstable = found[f"{plan}/part-is.burstable50-bxf-4x16/0"]
    assert (burstable.model, burstable.instance_type, burstable.vcpu, burstable.memory_gib) == (
        PriceModel.ON_DEMAND,
        "bxf-4x16 (50% vCPU)",
        Decimal(2),
        Decimal(16),
    )
    assert (burstable.attributes["vcpu_percentage"], burstable.attributes["burst_vcpu"]) == (50, 4)
    for licence in ("part-is.redhatOS/0", "part-is.suseOS/2", "part-is.windowsOS-BYOL/0"):
        assert found[f"{plan}/{licence}"].attributes[ServicePrice.COMPONENT_KEY] == PriceComponent.LICENCE
    on_demand = [
        price
        for price in found.values()
        if price.model is PriceModel.ON_DEMAND
        and price.unit is PriceUnit.HOUR
        and ServicePrice.COMPONENT_KEY not in price.attributes
        and (price.vcpu or 0) >= 4
        and (price.memory_gib or 0) >= 16
    ]
    assert min(on_demand, key=lambda price: price.price or 0) is instance


async def test_a_reservation_plan_states_its_commitment_terms(crawler: IBMCloudCrawler, price_page: PricePage) -> None:
    found = prices(await read(crawler, price_page("https://pricing", "ibm-reservation-pricing.json", RESERVATION_PLAN)))

    plan = "0229d6f4-aa2e-414d-bfa7-07ff100191c7@us-east/part-is.reservation-hours-bx3d-4x20"
    hourly, one_year, three_years = (found[f"{plan}-{term}/0"] for term in ("hourly", "one-year", "three-year"))
    assert (hourly.model, hourly.term) == (PriceModel.ON_DEMAND, PriceTerm.NONE)
    assert (one_year.model, one_year.term) == (PriceModel.RESERVED, PriceTerm.ONE_YEAR)
    assert (three_years.model, three_years.term) == (PriceModel.RESERVED, PriceTerm.THREE_YEARS)


@pytest.mark.parametrize(
    ("name", "licence"),
    [
        ("REDHAT_VCPU_HOURS", True),
        ("SUSESAP_INSTANCE_HOURS", True),
        ("MSSQL_CORE_HOURS", True),
        ("WINDWS_VCPU_HOURS_BYOL", True),
        ("POWER_IAAS_RHEL_SAP_CORE_HOUR", True),
        ("PPCAAS_IBMI_TIER_OS_P10_CORE_HOUR", True),
        ("ESXIOS", True),
        ("VEEAM_LICENSES", True),
        ("INSTANCE_HOURS_MULTI_TENANT", False),
        ("HOST_VCPU_HOURS", False),
        ("HIGHEND_PROCESSOR_ANYOS_CORE_HOUR", False),
        ("INSTANCE_MULTI_TENANT_SPOT", False),
    ],
)
def test_the_licence_parts_are_told_by_their_charge_name(crawler: IBMCloudCrawler, name: str, licence: bool) -> None:
    assert crawler._is_licence(name) is licence
