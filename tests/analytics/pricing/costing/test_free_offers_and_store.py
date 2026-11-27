from __future__ import annotations

from pathlib import Path
from typing import Optional

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.free_offer_matcher import FreeOfferMatcher
from analytics.pricing.exception import PricingFileError
from analytics.pricing.file_loader import PricingFileLoader
from conf import USAGE_ASSUMPTIONS_PATH
from models.cloud.enums import CloudProvider, CompanySegment, FreeTierKind, PriceSourceKind, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.growth.growth_catalog import GrowthCatalog

PROFILE = UsageProfile.model_validate(
    {
        "name": "Web",
        "items": [
            {"label": "Servers", "concept": "Virtual machines", "unit": "hour", "quantity": 1460},
            {"label": "Disk", "concept": "Object storage", "unit": "gib-month", "quantity": 100},
        ],
    }
)
NAMES = {(CloudProvider.AWS, "Servers"): ["Amazon EC2"], (CloudProvider.AWS, "Disk"): ["Amazon S3"]}


def tier(
    kind: FreeTierKind,
    service: str,
    quantity: Optional[float],
    unit: Optional[PriceUnit] = None,
    currency: Optional[str] = None,
    days: Optional[int] = None,
) -> FreeTier:
    return FreeTier(
        provider=CloudProvider.AWS,
        free_key=f"{service}-{kind.value}-{unit}",
        service=service,
        kind=kind,
        quantity=quantity,
        unit=unit,
        currency=currency,
        duration_days=days,
        source_url="https://aws.amazon.com/free/",
        source_kind=next(iter(PriceSourceKind)),
    )


@pytest.fixture
def matcher() -> FreeOfferMatcher:
    catalog = GrowthCatalog(currencies={"USD": 1.0, "EUR": 1.1}, credit_days=90)
    return FreeOfferMatcher(PricingConfigLoader().load().evolution.durations, catalog)


class TestFreeOfferMatcher:
    def test_a_quota_on_a_product_of_the_concept_applies_to_its_item(self, matcher: FreeOfferMatcher) -> None:
        offers = matcher.match(
            PROFILE, [tier(FreeTierKind.TRIAL_MONTHS, "Amazon EC2", 750, PriceUnit.HOUR, days=365)], NAMES
        )

        assert [(offer.label, offer.quantity, offer.days) for offer in offers] == [("Servers", 750.0, 365)]

    def test_a_quota_is_converted_into_the_unit_of_the_item(self, matcher: FreeOfferMatcher) -> None:
        offers = matcher.match(PROFILE, [tier(FreeTierKind.ALWAYS_FREE, "Amazon EC2", 1, PriceUnit.MONTH)], NAMES)

        assert offers[0].quantity == pytest.approx(730)
        assert offers[0].days is None

    @pytest.mark.parametrize(
        "free",
        [
            tier(FreeTierKind.ALWAYS_FREE, "Amazon SNS", 1000, PriceUnit.HOUR),
            tier(FreeTierKind.ALWAYS_FREE, "Amazon EC2", 10, PriceUnit.UNIT),
            tier(FreeTierKind.ALWAYS_FREE, "Amazon EC2", 10, PriceUnit.REQUEST),
            tier(FreeTierKind.ALWAYS_FREE, "Amazon EC2", None, PriceUnit.HOUR),
        ],
    )
    def test_a_quota_on_another_service_or_unit_applies_to_nothing(
        self, matcher: FreeOfferMatcher, free: FreeTier
    ) -> None:
        assert matcher.match(PROFILE, [free], NAMES) == []

    def test_a_credit_is_converted_into_dollars_and_lasts_the_default(self, matcher: FreeOfferMatcher) -> None:
        offers = matcher.match(PROFILE, [tier(FreeTierKind.CREDIT, "AWS Activate", 100, currency="EUR")], NAMES)

        assert [(offer.label, offer.usd, offer.days) for offer in offers] == [(None, pytest.approx(110.0), 90)]

    def test_a_credit_in_an_unknown_currency_applies_to_nothing(self, matcher: FreeOfferMatcher) -> None:
        assert matcher.match(PROFILE, [tier(FreeTierKind.CREDIT, "Credit", 100, currency="XYZ")], NAMES) == []


class TestShippedAssumptions:
    def test_the_shipped_assumptions_bill_every_provider(self) -> None:
        shipped = PricingFileLoader().load(AssumptionSet, USAGE_ASSUMPTIONS_PATH)

        assert shipped.billing[-1].provider is None, "the last rule is the fallback of every other provider"
        assert set(shipped.stages) == set(CompanySegment)


class TestPricingFileLoader:
    def test_an_invalid_file_is_reported_with_its_path(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.yaml"
        path.write_text("defaults: {uptime: 3}\n", encoding="utf-8")

        with pytest.raises(PricingFileError, match=r"bad\.yaml"):
            PricingFileLoader().load(AssumptionSet, path)

    def test_a_file_that_is_not_yaml_is_reported(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.yaml"
        path.write_text("defaults: [\n", encoding="utf-8")

        with pytest.raises(PricingFileError, match="not valid YAML"):
            PricingFileLoader().load(AssumptionSet, path)

    def test_a_missing_file_is_reported(self, tmp_path: Path) -> None:
        with pytest.raises(PricingFileError, match="cannot be read"):
            PricingFileLoader().load(AssumptionSet, tmp_path / "none.yaml")

    def test_a_saved_file_reads_back_the_same(self, tmp_path: Path) -> None:
        loader = PricingFileLoader()
        shipped = loader.load(AssumptionSet, USAGE_ASSUMPTIONS_PATH)

        loader.save(shipped, tmp_path / "copy.yaml")

        assert loader.load(AssumptionSet, tmp_path / "copy.yaml") == shipped
