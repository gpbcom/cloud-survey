from __future__ import annotations

from typing import List

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.enums import ConfigurationKind, OptimisationMethod
from models.pricing.exception import (
    InvalidCompareQueryError,
    InvalidConfigurationError,
    InvalidItemDemandError,
    InvalidOfferCandidateError,
)
from models.pricing.optimise.configuration import Configuration
from models.pricing.optimise.item_demand import ItemDemand
from models.pricing.optimise.offer_candidate import OfferCandidate


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


def offer(usd: float, model: str = "on-demand") -> OfferCandidate:
    return OfferCandidate(
        label="Servers",
        provider=CloudProvider.AWS,
        region="eu-west-3",
        sku_key="k",
        service="EC2",
        model=model,
        usd=usd,
    )


class TestOfferCandidate:
    @pytest.mark.parametrize(
        ("model", "committed"), [("on-demand", False), ("spot", False), ("reserved", True), ("savings-plan", True)]
    )
    def test_a_commitment_bills_every_hour(self, model: str, committed: bool) -> None:
        assert offer(0.1, model).committed() is committed

    def test_a_cheaper_and_larger_offer_dominates(self) -> None:
        small = offer(0.2).model_copy(update={"vcpu": 2.0, "memory_gib": 4.0})
        large = offer(0.1).model_copy(update={"vcpu": 4.0, "memory_gib": 8.0})

        assert large.dominates(small)
        assert not small.dominates(large)
        assert not large.dominates(large), "an offer never dominates its twin"

    @pytest.mark.parametrize(("field", "value"), [("usd", -1), ("provider", "nowhere"), ("vcpu", -2), ("label", "")])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            OfferCandidate.model_validate({**offer(0.1).model_dump(), field: value})

        assert errors_of(caught.value) == [InvalidOfferCandidateError.__name__]


class TestDemandAndConfiguration:
    def test_a_demand_keeps_its_offers(self) -> None:
        demand = ItemDemand(
            label="Servers", unit="hour", quantity=730, packed=True, instances=1, vcpu=2, candidates=[offer(0.1)]
        )

        assert demand.candidates[0].usd == 0.1
        assert demand.hours_each == 730.0

    def test_a_negative_quantity_is_refused(self) -> None:
        with pytest.raises(ValidationError) as caught:
            ItemDemand.model_validate({"label": "Servers", "unit": "hour", "quantity": -1})

        assert errors_of(caught.value) == [InvalidItemDemandError.__name__]

    def test_a_configuration_needs_a_rank_from_1(self) -> None:
        with pytest.raises(ValidationError) as caught:
            Configuration.model_validate({"provider": "scaleway", "kind": "best", "rank": 0, "total_usd": 1})

        assert errors_of(caught.value) == [InvalidConfigurationError.__name__]
        assert (
            Configuration(provider=CloudProvider.SCALEWAY, kind=ConfigurationKind.BEST, total_usd=1).method
            is OptimisationMethod.SEPARABLE
        )


class TestCompareQueryOptimisation:
    def test_the_defaults_solve_the_programme_in_one_region(self) -> None:
        query = CompareQuery()

        assert (query.method, query.alternatives, query.commitments, query.co_locate) == (
            OptimisationMethod.MILP,
            4,
            False,
            True,
        )

    @pytest.mark.parametrize(("field", "value"), [("method", "greedy"), ("alternatives", 21), ("commitments", "maybe")])
    def test_a_bad_option_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            CompareQuery.model_validate({field: value})

        assert errors_of(caught.value) == [InvalidCompareQueryError.__name__]
