from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from analytics.pricing.config_loader import PricingConfigLoader
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.enums import LeftOutReason, PriceLineMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.evolution.results.left_out_service import LeftOutService
from models.pricing.evolution.results.price_evolution_line import PriceEvolutionLine
from models.pricing.evolution.results.price_evolution_result import PriceEvolutionResult
from models.pricing.evolution.results.priced_product import PricedProduct
from models.pricing.evolution.unit_duration import UnitDuration
from models.pricing.exception import DuplicatePricingEntryError


def test_a_query_defaults_to_the_like_for_like_change_of_the_on_demand_prices() -> None:
    query = PriceEvolutionQuery()

    assert (query.mode, query.on_demand, query.equivalents, query.partial) == (
        PriceLineMode.LIKE_FOR_LIKE,
        True,
        False,
        False,
    )
    assert (query.providers, query.product_ids, query.regions, query.unit, query.since) == ([], [], [], None, None)
    assert query.profile is None


def test_a_query_names_its_profile_within_bounds() -> None:
    assert PriceEvolutionQuery(profile="Web shop").profile == "Web shop"
    with pytest.raises(ValidationError):
        PriceEvolutionQuery(profile="")
    with pytest.raises(ValidationError):
        PriceEvolutionQuery(profile="x" * 121)


@pytest.mark.parametrize("field", ["providers", "product_ids", "regions"])
def test_a_query_lists_each_entry_once(field: str) -> None:
    values = {"providers": ["scaleway", "scaleway"], "product_ids": [1, 1], "regions": ["fr-par", "fr-par"]}

    with pytest.raises(ValidationError) as caught:
        PriceEvolutionQuery.model_validate({field: values[field]})

    assert isinstance(caught.value.errors()[0]["ctx"]["error"], DuplicatePricingEntryError)


def test_a_query_refuses_an_unknown_provider_or_unit() -> None:
    with pytest.raises(ValidationError):
        PriceEvolutionQuery.model_validate({"providers": ["nowhere"]})
    with pytest.raises(ValidationError):
        PriceEvolutionQuery.model_validate({"unit": "furlong"})


def test_the_config_has_bounded_defaults() -> None:
    config = EvolutionConfig()

    assert (config.default_category, config.max_lines, config.sample_per_link) == ("virtual-machines", 12, 300)
    assert (config.max_items, config.items_per_link, config.durations) == (300, 20, {})
    with pytest.raises(ValidationError):
        EvolutionConfig(max_lines=0)
    with pytest.raises(ValidationError):
        EvolutionConfig(max_items=9)
    with pytest.raises(ValidationError):
        EvolutionConfig(items_per_link=0)
    with pytest.raises(ValidationError):
        EvolutionConfig(unknown=1)  # type: ignore[call-arg]


def test_the_results_validate_their_fields() -> None:
    product = PricedProduct(id=1, provider=CloudProvider.AWS, name="EC2", confidence=95)
    line = PriceEvolutionLine(
        key="product:1", label="EC2", provider=CloudProvider.AWS, points=[(date(2026, 1, 31), 0.1)]
    )
    result = PriceEvolutionResult(mode=PriceLineMode.MEDIAN, unit="USD per hour", lines=[line])

    assert (product.concept, product.of, result.left_out) == (None, None, [])
    with pytest.raises(ValidationError):
        PricedProduct(id=1, provider=CloudProvider.AWS, name="EC2", confidence=101)
    with pytest.raises(ValidationError):
        PriceEvolutionLine(key="", label="EC2", provider=CloudProvider.AWS)
    assert (line.note, line.archived_until, result.sources) == ("", None, [])
    with pytest.raises(ValidationError):
        PriceEvolutionLine(key="k", label="EC2", provider=CloudProvider.AWS, note="x" * 401)


def test_a_left_out_service_names_its_reason() -> None:
    left = LeftOutService(provider=CloudProvider.AWS, name="EC2", reason=LeftOutReason.OTHER_UNIT, detail="month")

    assert (left.reason, left.detail) == (LeftOutReason.OTHER_UNIT, "month")
    assert LeftOutService(provider=CloudProvider.AWS, name="EC2", reason=LeftOutReason.NO_HISTORY).detail == ""
    with pytest.raises(ValidationError):
        LeftOutService(provider=CloudProvider.AWS, name="", reason=LeftOutReason.OTHER_UNIT)
    with pytest.raises(ValidationError):
        LeftOutService.model_validate({"provider": "amazon-web-services", "name": "EC2", "reason": "lost"})
    with pytest.raises(ValidationError):
        LeftOutService(provider=CloudProvider.AWS, name="EC2", reason=LeftOutReason.OTHER_UNIT, detail="x" * 201)


def test_a_unit_duration_is_positive() -> None:
    assert UnitDuration(hours=730) == UnitDuration(family="", hours=730.0)
    with pytest.raises(ValidationError):
        UnitDuration(hours=0)
    with pytest.raises(ValidationError):
        UnitDuration(family="x" * 21, hours=1)
    with pytest.raises(ValidationError):
        UnitDuration(hours=1, unknown=1)  # type: ignore[call-arg]


def test_the_shipped_config_converts_the_units_over_time() -> None:
    config = PricingConfigLoader().load().evolution

    assert config.durations[PriceUnit.MONTH].hours == 730
    assert config.durations[PriceUnit.GIB_MONTH].family == "gib"
    assert PriceUnit.REQUEST not in config.durations
