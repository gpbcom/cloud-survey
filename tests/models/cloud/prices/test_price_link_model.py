from __future__ import annotations

from typing import Dict

import pytest
from pydantic import JsonValue, ValidationError

from models.cloud.enums import CloudProvider
from models.cloud.prices import exception as errors
from models.cloud.prices.stored.price_link import PriceLink

LINK: Dict[str, JsonValue] = {
    "provider": "amazon-web-services",
    "service": "Amazon Elastic Compute Cloud",
    "source_url": "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/us-east-1/index.csv",
    "detail": "",
    "product_id": 12,
}


def error_of(data: Dict[str, JsonValue]) -> type[Exception]:
    with pytest.raises(ValidationError) as caught:
        PriceLink.model_validate(data)
    error = caught.value.errors()[0].get("ctx", {}).get("error")
    assert isinstance(error, errors.PriceModelError), caught.value
    return type(error)


class TestPriceLink:
    def test_a_link_is_read(self) -> None:
        link = PriceLink.model_validate(LINK)

        assert (link.provider, link.id, link.detail, link.product_id) == (CloudProvider.AWS, None, "", 12)

    def test_the_service_source_and_detail_are_kept_as_the_prices_hold_them(self) -> None:
        link = PriceLink.model_validate({**LINK, "service": "Amazon  EC2 ", "detail": " Linux  Large "})

        assert (link.service, link.detail) == ("Amazon  EC2 ", " Linux  Large ")

    @pytest.mark.parametrize(
        ("field", "value", "error"),
        [
            ("id", 0, errors.InvalidIdError),
            ("provider", "nimbus", errors.InvalidProviderError),
            ("service", "", errors.InvalidServiceError),
            ("service", "x" * 301, errors.InvalidServiceError),
            ("source_url", "ftp://prices.example/list", errors.InvalidSourceUrlError),
            ("detail", 5, errors.InvalidDetailError),
            ("detail", "x" * 1001, errors.InvalidDetailError),
            ("product_id", None, errors.InvalidProductIdError),
            ("product_id", -3, errors.InvalidProductIdError),
        ],
    )
    def test_each_field_raises_its_own_error(self, field: str, value: JsonValue, error: type[Exception]) -> None:
        assert error_of({**LINK, field: value}) is error
