from __future__ import annotations

from decimal import Decimal
from typing import Dict

from pydantic import JsonValue

from models.cloud.enums import CloudProvider, PriceSourceKind, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice
from storage.repositories.prices.price_records import PriceRecords


def price(attributes: Dict[str, JsonValue], amount: str = "0.10", unit_raw: str = "Hrs") -> ServicePrice:
    return ServicePrice(
        provider=CloudProvider.TENCENT,
        sku_key="ap-shanghai-8/MA9m.MEDIUM16/POSTPAID_BY_HOUR/0",
        service="CVM",
        region="ap-shanghai",
        attributes=attributes,
        unit=PriceUnit.HOUR,
        unit_raw=unit_raw,
        price=Decimal(amount),
        currency="CNY",
        source_url="https://example.com/prices",
        source_kind=PriceSourceKind.CALCULATOR,
    )


def test_a_volatile_attribute_leaves_the_fingerprint_as_it_is() -> None:
    records = PriceRecords()
    selling = price({"Zone": "ap-shanghai-8", "Status": "SELL", "context": "Prices of 2025"})
    sold_out = price({"Zone": "ap-shanghai-8", "Status": "SOLD_OUT", "context": "Prices of 2026"})

    assert records.price_fingerprint(selling) == records.price_fingerprint(sold_out)
    assert records.price_record(selling)[-1] == records.price_record(sold_out)[-1]


def test_a_stable_attribute_or_the_price_changes_the_fingerprint() -> None:
    records = PriceRecords()
    base = price({"Zone": "ap-shanghai-8"})

    assert records.price_fingerprint(base) != records.price_fingerprint(price({"Zone": "ap-shanghai-9"}))
    assert records.price_fingerprint(base) != records.price_fingerprint(price({"Zone": "ap-shanghai-8"}, "0.11"))


def test_the_volatile_attributes_are_still_stored() -> None:
    record = PriceRecords().price_record(price({"Zone": "ap-shanghai-8", "Status": "SOLD_OUT"}))

    assert '"Status":"SOLD_OUT"' in str(record[PriceRecords.PRICE_COLUMNS.index("attributes")])
