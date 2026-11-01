from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from analytics.prices.costing.price_converter import PriceConverter
from analytics.prices.costing.tier_calculator import TierCalculator
from models.cloud.prices.stored.stored_price import StoredPrice
from models.markets.values.fx_rate import FxRate


def tier(sku: str, price: str, start: str = "0", end: Optional[str] = None, factor: str = "1") -> StoredPrice:
    return StoredPrice.model_validate(
        {
            "provider": "amazon-web-services",
            "sku_key": sku,
            "service": "Amazon S3",
            "region": "us-east-1",
            "unit": "gib-month",
            "unit_raw": "GB-Mo",
            "unit_factor": factor,
            "price": price,
            "currency": "USD",
            "tier_start": start,
            "tier_end": end,
            "source_url": "https://pricing.us-east-1.amazonaws.com/x.csv",
            "source_kind": "api",
            "fingerprint": "0" * 16,
        }
    )


def test_the_tier_group_is_the_key_without_its_last_segment() -> None:
    calculator = TierCalculator()

    assert calculator.group("ABC.JRTCKXETXF.6YS6EN2CT7") == "ABC.JRTCKXETXF"
    assert calculator.group("cloud/addons/bandwidth/0/1025") == "cloud/addons/bandwidth/0"


def test_a_quantity_is_spread_over_the_tiers_in_order() -> None:
    tiers = [tier("s.t.2", "0.022", "51200", "512000"), tier("s.t.1", "0.023", "0", "51200")]

    assert TierCalculator().cost(tiers, Decimal(61200)) == Decimal("51200") * Decimal("0.023") + Decimal(
        "10000"
    ) * Decimal("0.022")


def test_a_free_tier_is_free_unless_the_free_tiers_are_off() -> None:
    tiers = [tier("t/0", "0", "0", "100"), tier("t/100", "0.09", "100")]

    assert TierCalculator().cost(tiers, Decimal(150)) == Decimal(50) * Decimal("0.09")
    assert TierCalculator().cost(tiers, Decimal(150), free_tiers=False) == Decimal(150) * Decimal("0.09")


def test_a_price_per_million_is_divided_by_its_factor_and_a_tier_without_price_is_none() -> None:
    assert TierCalculator().cost([tier("r.1", "0.40", factor="1000000")], Decimal(2_000_000)) == Decimal("0.80")
    assert TierCalculator().cost([], Decimal(1)) is None


def test_two_tiers_starting_alike_count_once() -> None:
    assert TierCalculator().cost([tier("a.1", "1", "0"), tier("a.2", "2", "0")], Decimal(3)) == Decimal(3)


def test_a_price_is_converted_at_the_latest_common_rate() -> None:
    rates = [
        FxRate(currency="EUR", day=date(2026, 10, 15), usd_per_unit=1.10),
        FxRate(currency="EUR", day=date(2026, 10, 16), usd_per_unit=1.20),
        FxRate(currency="RUB", day=date(2026, 10, 16), usd_per_unit=0.0125),
    ]
    converter = PriceConverter(rates)

    assert converter.convert(Decimal(10), "EUR", "USD") == Decimal("12.0000000000")
    assert converter.convert(Decimal(80), "RUB", "EUR") == Decimal("0.8333333333")
    assert converter.convert(Decimal(5), None, "USD") == Decimal(5)
    assert converter.convert(Decimal(5), "CNY", "USD") is None
