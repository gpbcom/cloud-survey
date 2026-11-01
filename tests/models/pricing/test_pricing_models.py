from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.pricing_report import PricingReport
from models.pricing.results.dynamics.index_point import IndexPoint
from models.pricing.results.indicators.provider_prices import ProviderPrices


def test_an_egress_rule_listed_twice_is_rejected() -> None:
    rule = {"provider": "amazon-web-services", "services": ["AWS Data Transfer"]}

    with pytest.raises(ValidationError, match="listed twice"):
        PricingConfig.model_validate({"compute": {"systems": ["linux"]}, "egress": [rule, rule]})


def test_an_operating_system_must_be_lower_case() -> None:
    with pytest.raises(ValidationError, match="lower-case name"):
        PricingConfig.model_validate({"compute": {"systems": ["Linux"]}})


def test_an_event_key_is_a_slug() -> None:
    with pytest.raises(ValidationError):
        PricingConfig.model_validate(
            {"compute": {"systems": ["linux"]}, "events": [{"key": "Data Act", "day": "2024-01-11", "title": "x y z"}]}
        )


def test_the_report_finds_a_provider_and_its_series() -> None:
    aws = CloudProvider.AWS
    report = PricingReport(
        providers=[ProviderPrices(provider=aws, products=10, priced=0.5)],
        index=[
            IndexPoint(provider=aws, month=date(2020, 2, 29), value=90, price=0.09, machines=3),
            IndexPoint(provider=aws, month=date(2020, 1, 31), value=100, price=0.1, machines=3),
        ],
    )

    found = report.of(aws)
    assert found is not None
    assert found.priced == 0.5
    assert report.of(CloudProvider.AZURE) is None
    assert [point.value for point in report.series(aws)] == [100, 90]
