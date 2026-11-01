from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Dict

import pytest
from pydantic import BaseModel, JsonValue, ValidationError

from models.cloud.enums import CloudProvider, FreeOfferOrigin, PriceUnit
from models.cloud.prices import exception as errors
from models.cloud.prices.analysis.free_offer import FreeOffer
from models.cloud.prices.analysis.price_point import PricePoint
from models.cloud.prices.analysis.price_series import PriceSeries
from models.cloud.prices.analysis.unit_price import UnitPrice

POINT: Dict[str, JsonValue] = {"valid_from": "2026-10-30T10:00:00+00:00", "price": "0.096"}
SERIES: Dict[str, JsonValue] = {
    "sku_key": "ABC.JRTCKXETXF.6YS6EN2CT7",
    "label": "m7i.large Linux us-east-1",
    "unit": "hour",
    "currency": "usd",
    "points": [POINT],
}
UNIT_PRICE: Dict[str, JsonValue] = {
    "provider": "amazon-web-services",
    "product": "Amazon EC2",
    "product_id": 12,
    "unit": "vcpu-hour",
    "cheapest": "0.02",
    "median": "0.05",
    "currency": "USD",
    "prices": 40,
    "region": "us-east-1",
}
OFFER: Dict[str, JsonValue] = {
    "provider": "google-cloud-platform",
    "service": "Cloud Run",
    "kind": "always-free",
    "quantity": "2000000",
    "unit": "request",
    "period": "month",
    "source_url": "https://cloud.google.com/free/docs/free-cloud-features",
    "origin": "free-tier",
}


def error_of(model: type[BaseModel], data: Dict[str, JsonValue]) -> type[Exception]:
    with pytest.raises(ValidationError) as caught:
        model.model_validate(data)
    error = caught.value.errors()[0].get("ctx", {}).get("error")
    assert isinstance(error, errors.PriceModelError), caught.value
    return type(error)


class TestPriceSeries:
    def test_a_series_is_read_with_its_points(self) -> None:
        series = PriceSeries.model_validate(SERIES)

        assert (series.unit, series.currency) == (PriceUnit.HOUR, "USD")
        assert series.points == [PricePoint(valid_from=datetime(2026, 10, 30, 10, tzinfo=UTC), price=Decimal("0.096"))]

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("sku_key", "", errors.InvalidSkuKeyError),
            ("label", "", errors.InvalidLabelError),
            ("unit", "parsec", errors.InvalidUnitError),
            ("currency", "euro", errors.InvalidCurrencyError),
            ("points", "none", errors.InvalidPointsError),
        ],
    )
    def test_each_field_raises_its_own_error(self, field: str, value: JsonValue, error: type[Exception]) -> None:
        assert error_of(PriceSeries, {**SERIES, field: value}) is error

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [("valid_from", "yesterday", errors.InvalidValidFromError), ("price", "cheap", errors.InvalidPriceError)],
    )
    def test_each_point_field_raises_its_own_error(self, field: str, value: JsonValue, error: type[Exception]) -> None:
        assert error_of(PricePoint, {**POINT, field: value}) is error


class TestUnitPrice:
    def test_a_unit_price_is_read(self) -> None:
        price = UnitPrice.model_validate(UNIT_PRICE)

        assert (price.provider, price.unit, price.cheapest) == (
            CloudProvider.AWS,
            PriceUnit.VCPU_HOUR,
            Decimal("0.02"),
        )

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("provider", "aws", errors.InvalidProviderError),
            ("product", "", errors.InvalidProductError),
            ("product_id", 0, errors.InvalidProductIdError),
            ("unit", "parsec", errors.InvalidUnitError),
            ("cheapest", "cheap", errors.InvalidCheapestError),
            ("median", "mid", errors.InvalidMedianError),
            ("currency", None, errors.InvalidCurrencyError),
            ("prices", 0, errors.InvalidPricesError),
            ("region", "", errors.InvalidRegionError),
        ],
    )
    def test_each_field_raises_its_own_error(self, field: str, value: JsonValue, error: type[Exception]) -> None:
        assert error_of(UnitPrice, {**UNIT_PRICE, field: value}) is error


class TestFreeOffer:
    def test_a_free_offer_is_read(self) -> None:
        offer = FreeOffer.model_validate(OFFER)

        assert (offer.origin, offer.unit, offer.quantity) == (
            FreeOfferOrigin.FREE_TIER,
            PriceUnit.REQUEST,
            Decimal(2_000_000),
        )
        assert FreeOffer.model_validate({**OFFER, "quantity": None, "unit": None}).unit is None

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("provider", "gcp", errors.InvalidProviderError),
            ("service", "", errors.InvalidServiceError),
            ("kind", "", errors.InvalidKindError),
            ("quantity", "lots", errors.InvalidQuantityError),
            ("unit", "parsec", errors.InvalidUnitError),
            ("period", "x" * 81, errors.InvalidPeriodError),
            ("conditions", "x" * 2001, errors.InvalidConditionsError),
            ("source_url", "nowhere", errors.InvalidSourceUrlError),
            ("origin", "rumour", errors.InvalidOriginError),
        ],
    )
    def test_each_field_raises_its_own_error(self, field: str, value: JsonValue, error: type[Exception]) -> None:
        assert error_of(FreeOffer, {**OFFER, field: value}) is error
