from __future__ import annotations

from datetime import date
from typing import Dict, List

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.enums import GrowthGap, Redundancy
from models.pricing.exception import (
    InvalidGrowthCatalogError,
    InvalidGrowthLineError,
    InvalidGrowthScenarioError,
    InvalidGrowthStageError,
)
from models.pricing.growth.growth_catalog import GrowthCatalog
from models.pricing.growth.growth_line import GrowthLine
from models.pricing.growth.growth_scenario import GrowthScenario
from models.pricing.growth.growth_stage import GrowthStage

START: Dict[str, RawValue] = {"profile": "Startup MVP SaaS", "label": "Start-up"}
SCALE: Dict[str, RawValue] = {"profile": "Scale-up SaaS on Kubernetes", "label": "Scale-up", "start_month": 18}


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


class TestGrowthStage:
    def test_a_stage_starts_at_the_founding_by_default(self) -> None:
        assert GrowthStage.model_validate(START).start_month == 0

    @pytest.mark.parametrize(("field", "value"), [("profile", ""), ("start_month", -1), ("ramp_months", 1.5)])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            GrowthStage.model_validate({**START, field: value})

        assert errors_of(caught.value) == [InvalidGrowthStageError.__name__]


class TestGrowthScenario:
    def test_a_scenario_keeps_its_stages_in_order(self) -> None:
        scenario = GrowthScenario.model_validate({"key": "saas", "title": "SaaS", "stages": [START, SCALE]})

        assert [stage.label for stage in scenario.stages] == ["Start-up", "Scale-up"]

    @pytest.mark.parametrize("stages", [[], [SCALE], [START, {**SCALE, "start_month": 0}]])
    def test_stages_not_from_month_0_or_out_of_order_are_rejected(self, stages: List[Dict[str, RawValue]]) -> None:
        with pytest.raises(ValidationError) as caught:
            GrowthScenario.model_validate({"key": "saas", "title": "SaaS", "stages": stages})

        assert errors_of(caught.value) == [InvalidGrowthScenarioError.__name__]

    def test_a_horizon_under_a_year_is_rejected(self) -> None:
        with pytest.raises(ValidationError) as caught:
            GrowthScenario.model_validate({"key": "saas", "title": "SaaS", "stages": [START], "horizon_months": 6})

        assert errors_of(caught.value) == [InvalidGrowthScenarioError.__name__]


class TestGrowthCatalog:
    def test_the_factors_and_currencies_are_read(self) -> None:
        catalog = GrowthCatalog.model_validate(
            {
                "scenarios": [{"key": "saas", "title": "SaaS", "stages": [START]}],
                "redundancy": {"multi-zone": 2.1},
                "currencies": {"eur": 1.08},
            }
        )

        assert catalog.factor(Redundancy.MULTI_ZONE) == 2.1
        assert catalog.factor(Redundancy.SINGLE_ZONE) == 1.0
        assert catalog.currencies == {"EUR": 1.08}
        assert catalog.scenario("saas") is catalog.scenarios[0]
        assert catalog.scenario("other") is None

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("redundancy", {"multi-zone": 0.5}),
            ("redundancy", {"everywhere": 2}),
            ("currencies", {"EURO": 1}),
            ("currencies", {"EUR": 0}),
            ("credit_days", 0),
        ],
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            GrowthCatalog.model_validate({field: value})

        assert errors_of(caught.value) == [InvalidGrowthCatalogError.__name__]


class TestGrowthLine:
    def test_the_gaps_keep_their_reason(self) -> None:
        line = GrowthLine.model_validate({"provider": "scaleway", "gaps": [[date(2016, 1, 31), "not-launched"]]})

        assert line.provider is CloudProvider.SCALEWAY
        assert line.gaps == [(date(2016, 1, 31), GrowthGap.NOT_LAUNCHED)]

    @pytest.mark.parametrize(
        ("field", "value"), [("gaps", [[date(2016, 1, 31), "why"]]), ("free_saved", -1), ("monthly", [[1, 2, 3]])]
    )
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            GrowthLine.model_validate({"provider": "scaleway", field: value})

        assert errors_of(caught.value) == [InvalidGrowthLineError.__name__]
