from __future__ import annotations

from decimal import Decimal
from typing import Dict

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.evolution.unit_converter import UnitConverter


@pytest.fixture(scope="module")
def converter() -> UnitConverter:
    return UnitConverter(PricingConfigLoader().load().evolution.durations)


def factors(converter: UnitConverter, unit: str) -> Dict[str, Decimal]:
    return dict(converter.conversions(unit))


def test_a_monthly_price_is_read_hourly_over_730_hours(converter: UnitConverter) -> None:
    hourly = factors(converter, "hour")

    assert converter.conversions("hour")[0] == ("hour", Decimal(1)), "the unit compared comes first"
    assert hourly["month"] == Decimal(1) / Decimal(730)
    assert float(hourly["minute"]) == pytest.approx(60.0)
    assert float(hourly["second"]) == pytest.approx(3600.0)
    assert float(hourly["year"]) == pytest.approx(1 / 8760)


def test_the_units_of_a_family_convert_into_each_other(converter: UnitConverter) -> None:
    gib_hour = factors(converter, "gib-hour")
    gib_month = factors(converter, "gib-month")

    assert gib_hour["gib-month"] == Decimal(1) / Decimal(730)
    assert gib_month["gib-hour"] == Decimal(730)
    assert "hour" not in gib_hour, "a plain time unit is another family"
    assert set(factors(converter, "vcpu-hour")) == {"vcpu-hour", "vcpu-second"}


def test_a_unit_without_duration_converts_to_nothing(converter: UnitConverter) -> None:
    assert converter.conversions("request") == [("request", Decimal(1))]
    assert converter.conversions("furlong") == [("furlong", Decimal(1))], "an unknown unit is read as it is"


def test_the_family_of_a_unit(converter: UnitConverter) -> None:
    assert (converter.family("gib-month"), converter.family("month")) == ("gib", "")
    assert converter.family("request") is None
    assert converter.family("furlong") is None
