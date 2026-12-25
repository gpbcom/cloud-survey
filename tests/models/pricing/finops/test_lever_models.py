from __future__ import annotations

from typing import Dict

import pytest
from pydantic import ValidationError

from conftest import errors_of
from models.cloud.enums import CloudProvider, StorageAccess
from models.markets.field_check import RawValue
from models.pricing.enums import FinOpsLever, PaymentOption
from models.pricing.exception import (
    InvalidLeverCoverageError,
    InvalidOfferCandidateError,
    InvalidOfferScopeError,
)
from models.pricing.finops.lever_coverage import LeverCoverage
from models.pricing.finops.offer_scope import OfferScope
from models.pricing.optimise.configuration import Configuration
from models.pricing.optimise.configuration_item import ConfigurationItem
from models.pricing.optimise.offer_candidate import OfferCandidate


def offer(**fields: RawValue) -> OfferCandidate:
    values: Dict[str, RawValue] = {
        "label": "Servers",
        "provider": "amazon-web-services",
        "region": "eu-west-3",
        "sku_key": "k",
    }
    values["service"], values["usd"] = "EC2", 0.1
    return OfferCandidate.model_validate({**values, **fields})


class TestLeverModels:
    def test_a_coverage_rejects_an_unknown_status(self) -> None:
        with pytest.raises(ValidationError) as caught:
            LeverCoverage.model_validate({"provider": "amazon-web-services", "lever": "spot", "status": "maybe"})

        assert errors_of(caught.value) == [InvalidLeverCoverageError.__name__]

    def test_a_scope_opens_the_colder_classes_as_far_as_its_access(self) -> None:
        assert OfferScope().storage_classes() == ["frequent"]
        assert OfferScope(access=StorageAccess.INFREQUENT).storage_classes() == ["frequent", "infrequent"]
        assert OfferScope(access=StorageAccess.ARCHIVE).storage_classes() == ["frequent", "infrequent", "archive"]

    def test_a_scope_rejects_a_bad_flag(self) -> None:
        with pytest.raises(ValidationError) as caught:
            OfferScope.model_validate({"spot": "sometimes"})

        assert errors_of(caught.value) == [InvalidOfferScopeError.__name__]

    def test_an_offer_names_the_levers_it_stands_for(self) -> None:
        assert offer().levers() == []
        assert offer(model="spot").levers() == [FinOpsLever.SPOT]
        assert offer(model="reserved", term="1y", payment="Partial Upfront", arm=True).levers() == [
            FinOpsLever.COMMITMENTS,
            FinOpsLever.ARM,
        ]
        assert offer(byol=True, storage="archive").levers() == [FinOpsLever.BYOL, FinOpsLever.TIERING]

    def test_an_offer_rejects_an_unknown_payment(self) -> None:
        with pytest.raises(ValidationError) as caught:
            offer(payment="Pay Later")

        assert errors_of(caught.value) == [InvalidOfferCandidateError.__name__]
        assert offer(payment=None).payment == PaymentOption.NONE

    def test_a_configuration_shares_each_item_saving_between_its_levers(self) -> None:
        items = [
            ConfigurationItem(
                label="Servers",
                offer="m7g.large",
                quantity=1,
                unit_usd=40,
                cost_usd=40,
                levers=["commitments", "arm"],
                baseline_usd=100,
            ),
            ConfigurationItem(label="Disk", offer="gp3", quantity=1, unit_usd=10, cost_usd=10, baseline_usd=10),
        ]
        configuration = Configuration(provider=CloudProvider.AWS, kind="best", total_usd=50, items=items)

        assert configuration.baseline() == 110
        assert configuration.savings() == {FinOpsLever.COMMITMENTS: 30.0, FinOpsLever.ARM: 30.0}

    def test_a_configuration_without_every_baseline_has_none(self) -> None:
        items = [ConfigurationItem(label="Disk", offer="gp3", quantity=1, unit_usd=10, cost_usd=10)]

        assert Configuration(provider=CloudProvider.AWS, kind="best", total_usd=10, items=items).baseline() is None
