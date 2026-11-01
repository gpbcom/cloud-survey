from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import JsonValue, ValidationError

from analytics.pricing.comparison.comparison_loader import ComparisonLoader
from analytics.pricing.exception import PricingFileError
from models.cloud.enums import CloudProvider
from models.pricing.comparison.comparison_catalog import ComparisonCatalog
from models.pricing.comparison.comparison_rules import ComparisonRules
from models.pricing.enums import ComparisonNameMode, ComparisonQualifier
from models.pricing.exception import InvalidPricingValueError


def write(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "comparison.yaml"
    path.write_text(content, encoding="utf-8")
    return path


def test_the_shipped_rules_load() -> None:
    catalog = ComparisonLoader().load()

    assert catalog.defaults.name_mode is ComparisonNameMode.TOKEN
    assert catalog.defaults.base_systems == ["linux"]
    assert ComparisonQualifier.SYSTEM in catalog.defaults.qualifiers
    assert catalog.providers[CloudProvider.ORACLE].name_mode is ComparisonNameMode.LABEL
    assert catalog.providers[CloudProvider.CIVO].label_with_table
    assert catalog.page_regions[CloudProvider.AZURE] == "eastus"
    assert catalog.unkeyed_apis == [CloudProvider.AWS]


def test_an_empty_file_gives_the_defaults(tmp_path: Path) -> None:
    catalog = ComparisonLoader().load(write(tmp_path, ""))

    assert catalog == ComparisonCatalog()


@pytest.mark.parametrize(
    "content",
    [
        "defaults:\n  name_patterns: ['([a-z']\n",
        "defaults:\n  qualifiers:\n    system:\n      Windows: ['windows']\n",
        "defaults:\n  qualifiers:\n    system:\n      windows: ['(win']\n",
        "page_regions:\n  microsoft-azure: ''\n",
        "providers:\n  nowhere-cloud: {}\n",
        "defaults:\n  unknown: 1\n",
    ],
    ids=[
        "invalid-regex",
        "upper-case-qualifier",
        "invalid-qualifier-regex",
        "empty-region",
        "unknown-provider",
        "extra",
    ],
)
def test_invalid_rules_raise_a_file_error(tmp_path: Path, content: str) -> None:
    path = write(tmp_path, content)

    with pytest.raises(PricingFileError) as caught:
        ComparisonLoader().load(path)

    assert str(path) in str(caught.value)


def test_a_missing_or_malformed_file_raises_a_file_error(tmp_path: Path) -> None:
    with pytest.raises(PricingFileError):
        ComparisonLoader().load(tmp_path / "missing.yaml")
    with pytest.raises(PricingFileError):
        ComparisonLoader().load(write(tmp_path, "defaults: [unclosed\n"))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name_patterns", ["([a-z"]),
        ("strip", "^standard_"),
        ("reject", ["(?P<"]),
        ("qualifiers", {"system": {"Windows": ["windows"]}}),
        ("qualifiers", {"system": {"-windows": ["windows"]}}),
        ("qualifiers", {"system": {"windows": ["(win"]}}),
        ("qualifiers", {"system": ["windows"]}),
        ("qualifiers", ["system"]),
    ],
)
def test_the_rules_validate_their_patterns_and_qualifiers(field: str, value: JsonValue) -> None:
    with pytest.raises(ValidationError) as caught:
        ComparisonRules.model_validate({field: value})

    assert isinstance(caught.value.errors()[0]["ctx"]["error"], InvalidPricingValueError)


def test_the_rules_accept_lower_case_qualifiers() -> None:
    rules = ComparisonRules.model_validate({"qualifiers": {"term": {"1y": ["1 year"]}}, "strip": ["^standard_"]})

    assert rules.qualifiers[ComparisonQualifier.TERM] == {"1y": ["1 year"]}
    assert rules.strip == ["^standard_"]


@pytest.mark.parametrize("regions", [{"microsoft-azure": ""}, {"microsoft-azure": "x" * 81}, ["eastus"]])
def test_the_catalog_validates_its_page_regions(regions: JsonValue) -> None:
    with pytest.raises(ValidationError) as caught:
        ComparisonCatalog.model_validate({"page_regions": regions})

    assert isinstance(caught.value.errors()[0]["ctx"]["error"], InvalidPricingValueError)


def test_the_catalog_refuses_an_unknown_field_or_provider() -> None:
    with pytest.raises(ValidationError):
        ComparisonCatalog.model_validate({"unknown": 1})
    with pytest.raises(ValidationError):
        ComparisonCatalog.model_validate({"unkeyed_apis": ["nowhere-cloud"]})
