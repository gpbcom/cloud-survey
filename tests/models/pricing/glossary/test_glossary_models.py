from __future__ import annotations

from typing import Dict, List, Optional

import pytest
from pydantic import ValidationError

from models.markets.field_check import RawValue
from models.pricing.enums import IndicatorTone
from models.pricing.exception import InvalidFormulaTermError, InvalidIndicatorDefinitionError, InvalidScaleBandError
from models.pricing.glossary.formula_term import FormulaTerm
from models.pricing.glossary.indicator_definition import IndicatorDefinition
from models.pricing.glossary.scale_band import ScaleBand

RATIO: Dict[str, RawValue] = {
    "key": "ratio",
    "title": "Ratio",
    "formula": "R = E_drift / E_naive",
    "terms": [{"symbol": "E_drift", "meaning": "the drift error"}, {"symbol": "E_naive", "meaning": "the naive"}],
    "meaning": "How the drift forecast does against the naive one.",
    "reading": "Below 1 the drift beats the benchmark.",
    "scale": [
        {"upto": 0.95, "tone": "good", "label": "Beats the benchmark"},
        {"upto": 1.05, "tone": "neutral", "label": "On par"},
        {"tone": "bad", "label": "Worse"},
    ],
}


def errors_of(error: ValidationError) -> List[str]:
    return [type(item["ctx"]["error"]).__name__ for item in error.errors() if "ctx" in item]


class TestIndicatorDefinition:
    @pytest.mark.parametrize(
        ("value", "tone"), [(0.5, IndicatorTone.GOOD), (1.0, IndicatorTone.NEUTRAL), (3.0, IndicatorTone.BAD)]
    )
    def test_a_value_takes_the_tone_of_its_band(self, value: float, tone: IndicatorTone) -> None:
        assert IndicatorDefinition.model_validate(RATIO).tone(value) is tone

    def test_no_value_and_no_scale_read_neutral(self) -> None:
        definition = IndicatorDefinition.model_validate({**RATIO, "scale": []})

        assert definition.tone(1.0) is IndicatorTone.NEUTRAL
        assert IndicatorDefinition.model_validate(RATIO).band(None) is None

    def test_the_terms_keep_their_order(self) -> None:
        definition = IndicatorDefinition.model_validate(RATIO)

        assert [term.symbol for term in definition.terms] == ["E_drift", "E_naive"]

    @pytest.mark.parametrize(
        "scale",
        [
            [{"upto": 2, "tone": "good", "label": "a"}, {"upto": 1, "tone": "bad", "label": "b"}],
            [{"tone": "good", "label": "a"}, {"tone": "bad", "label": "b"}],
        ],
    )
    def test_bounds_must_increase_and_only_the_last_is_open(self, scale: List[Dict[str, RawValue]]) -> None:
        with pytest.raises(ValidationError) as caught:
            IndicatorDefinition.model_validate({**RATIO, "scale": scale})

        assert errors_of(caught.value) == [InvalidIndicatorDefinitionError.__name__]

    @pytest.mark.parametrize(("field", "value"), [("key", ""), ("reading", "x" * 801), ("terms", "E")])
    def test_a_bad_field_raises_its_error(self, field: str, value: RawValue) -> None:
        with pytest.raises(ValidationError) as caught:
            IndicatorDefinition.model_validate({**RATIO, field: value})

        assert errors_of(caught.value) == [InvalidIndicatorDefinitionError.__name__]


class TestScaleBandAndTerm:
    @pytest.mark.parametrize("upto", [None, -1.5, 0])
    def test_a_band_takes_any_bound(self, upto: Optional[float]) -> None:
        assert ScaleBand(upto=upto, tone=IndicatorTone.GOOD, label="a").upto == upto

    def test_a_band_needs_a_known_tone(self) -> None:
        with pytest.raises(ValidationError) as caught:
            ScaleBand.model_validate({"tone": "great", "label": "a"})

        assert errors_of(caught.value) == [InvalidScaleBandError.__name__]

    def test_a_term_needs_a_symbol(self) -> None:
        with pytest.raises(ValidationError) as caught:
            FormulaTerm.model_validate({"symbol": "", "meaning": "a"})

        assert errors_of(caught.value) == [InvalidFormulaTermError.__name__]
