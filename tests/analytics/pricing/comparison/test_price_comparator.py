from __future__ import annotations

from typing import Dict, Optional

import pytest
from pydantic import JsonValue

from analytics.pricing.comparison.comparison_loader import ComparisonLoader
from analytics.pricing.comparison.price_comparator import PriceComparator
from models.cloud.enums import CloudProvider
from models.pricing.comparison.comparison_catalog import ComparisonCatalog
from models.pricing.enums import ComparisonQualifier

AZURE, ORACLE, CIVO = CloudProvider.AZURE, CloudProvider.ORACLE, CloudProvider.CIVO


@pytest.fixture(scope="module")
def comparator() -> PriceComparator:
    return PriceComparator(ComparisonLoader().load())


def api(
    comparator: PriceComparator,
    instance_type: Optional[str],
    os: Optional[str] = "linux",
    model: str = "on-demand",
    term: str = "none",
    attributes: Optional[Dict[str, JsonValue]] = None,
    provider: CloudProvider = AZURE,
) -> Optional[str]:
    return comparator.key(provider, "api", "hour", model, term, instance_type, os, attributes or {})


def page(
    comparator: PriceComparator,
    attributes: Dict[str, JsonValue],
    provider: CloudProvider = AZURE,
    kind: str = "wayback",
    unit: str = "hour",
) -> Optional[str]:
    return comparator.key(provider, kind, unit, "on-demand", "none", None, None, attributes)


def test_an_api_price_and_its_archived_page_row_share_a_key(comparator: PriceComparator) -> None:
    live = api(comparator, "Standard_D2s_v3")
    archived = page(comparator, {"row": "D2s v3", "column": "Price per hour", "table": "Dv3-series"})

    assert live == "d2s-v3||||||hour"
    assert archived == live


@pytest.mark.parametrize("kind", ["page", "wayback", "commoncrawl", "docs", "document"])
def test_every_page_kind_is_named_by_its_row(comparator: PriceComparator, kind: str) -> None:
    assert page(comparator, {"row": "D2s v3"}, kind=kind) == "d2s-v3||||||hour"


def test_a_row_label_names_its_machine_in_brackets(comparator: PriceComparator) -> None:
    assert page(comparator, {"row": "Extra Small (A0)"}) == "a0||||||hour"


def test_a_page_column_qualifies_the_system(comparator: PriceComparator) -> None:
    assert page(comparator, {"row": "D2s v3", "column": "SQL Standard"}) == "d2s-v3||sql-standard||||hour"


def test_the_base_system_is_written_empty(comparator: PriceComparator) -> None:
    assert page(comparator, {"row": "D2s v3", "column": "Linux"}) == "d2s-v3||||||hour"
    assert api(comparator, "Standard_D2s_v3", os="Linux") == "d2s-v3||||||hour"
    assert api(comparator, "Standard_D2s_v3", os="Windows") == "d2s-v3||windows||||hour"


def test_the_first_qualifier_value_listed_wins(comparator: PriceComparator) -> None:
    key = page(comparator, {"row": "D2s v3", "table": "Windows", "column": "SQL Server Enterprise"})

    assert key == "d2s-v3||sql-enterprise||||hour", "SQL Server Enterprise is listed before Windows"


def test_a_live_commitment_comes_from_the_pricing_model_and_term(comparator: PriceComparator) -> None:
    assert api(comparator, "Standard_D2s_v3", model="reserved", term="1y") == "d2s-v3||||committed|1y|hour"
    assert api(comparator, "Standard_D2s_v3", model="savings-plan", term="3y") == "d2s-v3||||committed|3y|hour"
    assert api(comparator, "Standard_D2s_v3", term="1y") == "d2s-v3||||||hour", "a term needs a commitment"


def test_a_page_commitment_and_its_term_come_from_the_texts(comparator: PriceComparator) -> None:
    assert page(comparator, {"row": "D2s v3", "column": "1 year reserved"}) == "d2s-v3||||committed|1y|hour"
    assert page(comparator, {"row": "D2s v3", "column": "1 year"}) == "d2s-v3||||||hour", "no commitment, no term"


def test_a_low_priority_sku_or_a_spot_model_is_the_spot_variant(comparator: PriceComparator) -> None:
    low = api(comparator, "Standard_D2s_v3", attributes={"skuName": "D2s v3 Low Priority"})

    assert low == "d2s-v3|||spot|||hour"
    assert api(comparator, "Standard_D2s_v3", model="spot") == "d2s-v3|||spot|||hour"


def test_an_engine_is_read_from_the_attributes(comparator: PriceComparator) -> None:
    key = api(comparator, "db.m5.large", os=None, attributes={"productName": "Azure Database for PostgreSQL"})

    assert key == "db.m5.large|postgresql|||||hour"


def test_a_region_code_names_no_item(comparator: PriceComparator) -> None:
    assert page(comparator, {"row": "europe-west1"}, provider=CloudProvider.GCP) is None
    assert api(comparator, None, os=None, attributes={"description": "us-east-1"}, provider=CloudProvider.GCP) is None
    assert page(comparator, {"row": "Price per hour"}) is None, "a text without machine name names nothing"


def test_a_label_provider_names_its_item_by_its_whole_label(comparator: PriceComparator) -> None:
    key = page(comparator, {"row": "Compute - Standard - E4 - OCPU**"}, provider=ORACLE, kind="page")

    assert key == "compute-standard-e4-ocpu||||||hour", "the footnote stars name nothing"


def test_a_label_provider_may_name_its_item_with_its_table(comparator: PriceComparator) -> None:
    with_table = page(comparator, {"row": "Small", "table": "Kubernetes Nodes"}, provider=CIVO, unit="month")

    assert with_table == "kubernetes-nodes/small||||||month"
    assert page(comparator, {"row": "Small"}, provider=CIVO, unit="month") == "small||||||month"


def test_a_provider_without_rules_of_its_own_takes_the_defaults(comparator: PriceComparator) -> None:
    exoscale = page(comparator, {"row": "Standard Medium (s2)"}, provider=CloudProvider.EXOSCALE, unit="month")

    assert exoscale == "s2||||||month"
    assert comparator.rules[CloudProvider.EXOSCALE] == comparator.catalog.defaults


def test_a_provider_block_overrides_fields_and_adds_qualifier_values() -> None:
    catalog = ComparisonCatalog.model_validate(
        {
            "defaults": {
                "page_fields": ["row"],
                "page_qualifier_fields": ["column"],
                "name_patterns": [r"([a-z]+\d+)"],
                "qualifiers": {"variant": {"spot": ["spot"]}},
            },
            "providers": {
                "scaleway": {
                    "name_patterns": [r"([a-z]+-[a-z]+)"],
                    "qualifiers": {"variant": {"burst": ["burst"]}, "engine": {"redis": ["redis"]}},
                }
            },
        }
    )
    comparator = PriceComparator(catalog)

    scaleway = comparator.key(
        CloudProvider.SCALEWAY, "page", "hour", "on-demand", "none", None, None, {"row": "dev-s", "column": "Burst"}
    )
    spot = comparator.key(
        CloudProvider.SCALEWAY, "page", "hour", "on-demand", "none", None, None, {"row": "dev-s", "column": "Spot"}
    )
    ovh = comparator.key(CloudProvider.OVH, "page", "hour", "on-demand", "none", None, None, {"row": "dev-s"})

    assert scaleway == "dev-s|||burst|||hour"
    assert spot == "dev-s|||spot|||hour", "the default values still apply"
    assert ovh is None, "the other providers keep the default name patterns"
    merged = comparator.rules[CloudProvider.SCALEWAY].qualifiers
    assert list(merged[ComparisonQualifier.VARIANT]) == ["burst", "spot"], "the provider's values come first"
    assert merged[ComparisonQualifier.ENGINE] == {"redis": ["redis"]}
    assert comparator.rules[CloudProvider.SCALEWAY].page_fields == ["row"], "the fields it does not name are kept"


def test_a_key_is_cut_to_its_longest(comparator: PriceComparator) -> None:
    key = page(comparator, {"row": "a1" + "-b2" * 200})

    assert key is not None
    assert len(key) == PriceComparator.LONGEST


def test_the_page_region_is_that_of_the_rules(comparator: PriceComparator) -> None:
    assert comparator.page_region(AZURE) == "eastus"
    assert comparator.page_region(CloudProvider.SCALEWAY) is None
    assert CloudProvider.AWS in comparator.catalog.unkeyed_apis
