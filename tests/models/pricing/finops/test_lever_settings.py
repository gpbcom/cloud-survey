from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from conf import USAGE_ASSUMPTIONS_PATH
from conftest import errors_of
from models.cloud.enums import CloudProvider
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.query import CompareQuery
from models.pricing.enums import FinOpsLever, LeverStatus
from models.pricing.exception import (
    InvalidAssumptionSetError,
    InvalidCompareQueryError,
)


class TestLeverSettings:
    def test_the_shipped_set_holds_google_sustained_use_and_no_discount(self) -> None:
        with open(USAGE_ASSUMPTIONS_PATH, encoding="utf-8") as file:
            shipped = AssumptionSet.model_validate(yaml.safe_load(file))

        n1 = shipped.sustained(CloudProvider.GCP, "N1 Predefined Instance Core running in Paris")
        n2 = shipped.sustained(CloudProvider.GCP, "N2 Instance Core running in Paris")
        assert n1 is not None
        assert n1.factor(1.0) == pytest.approx(0.7)
        assert n2 is not None
        assert n2.factor(1.0) == pytest.approx(0.80, abs=0.001)
        assert shipped.sustained(CloudProvider.GCP, "E2 Instance Core running in Paris") is None
        assert shipped.discounts == []

    def test_a_provider_negotiates_one_discount_at_most(self) -> None:
        twice = [{"provider": "amazon-web-services", "percent": 5}, {"provider": "amazon-web-services", "percent": 9}]
        with pytest.raises(ValidationError) as caught:
            AssumptionSet.model_validate({"discounts": twice})

        assert errors_of(caught.value) == [InvalidAssumptionSetError.__name__]

    def test_the_query_keeps_each_lever_once_in_order(self) -> None:
        query = CompareQuery(levers=["tiering", "spot", "spot"])

        assert query.levers == [FinOpsLever.SPOT, FinOpsLever.TIERING]
        assert query.pulls(FinOpsLever.SPOT)
        assert not query.pulls(FinOpsLever.ARM)

    def test_the_query_rejects_an_unknown_lever(self) -> None:
        with pytest.raises(ValidationError) as caught:
            CompareQuery(levers=["magic"])

        assert errors_of(caught.value) == [InvalidCompareQueryError.__name__]
        assert LeverStatus.MISSING.value == "missing"
