from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Dict, List

import pytest

from analytics.pricing.credibility.credibility_doc import CredibilityDoc
from analytics.pricing.credibility.reference_importer import ReferenceImporter
from analytics.pricing.credibility.simulator_credibility import SimulatorCredibility
from analytics.pricing.exception import PricingFileError
from models.cloud.enums import CloudProvider
from models.markets.field_check import RawValue
from models.pricing.compare.compare_line import CompareLine
from models.pricing.compare.compare_result import CompareResult
from models.pricing.credibility.cost_reference import CostReference
from models.pricing.enums import Comparability, CredibilityVerdict, ReferenceMethod, RegionAggregate

RAW: Dict[str, RawValue] = {
    "profile": "Small web application",
    "provider": "amazon-web-services",
    "region": "eu-west-3",
    "monthly_usd": 100.0,
    "currency_original": "USD",
    "method": "recomputed-official-prices",
    "items": [
        {
            "label": "Web servers",
            "sku": "t4g.medium",
            "unit_price": 0.0376,
            "unit": "hour",
            "quantity": 1460,
            "subtotal_usd": 54.9,
        }
    ],
    "source_urls": ["https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/eu-west-3/index.csv"],
    "retrieved": "2026-11-27",
    "comparability": "exact",
    "notes": "List prices.",
}


def reference(
    provider: CloudProvider, region: str, usd: float, method: ReferenceMethod = ReferenceMethod.RECOMPUTED
) -> CostReference:
    return CostReference(
        reference_key=f"{provider.value}-{region}-{method.value}",
        profile="Small web application",
        provider=provider,
        region=region,
        monthly_usd=usd,
        method=method,
        retrieved=date(2026, 11, 27),
        comparability=Comparability.EXACT,
    )


def line(provider: CloudProvider, region: str, usd: float) -> CompareLine:
    return CompareLine(
        key=f"{provider.value}|{region}",
        label=provider.value,
        provider=provider,
        region=region,
        points=[(date(2026, 11, 30), usd)],
    )


class TestReferenceImporter:
    def test_a_file_is_read_and_a_foreign_provider_skipped(self, tmp_path: Path) -> None:
        path = tmp_path / "references.json"
        path.write_text(json.dumps([RAW, {**RAW, "provider": "redcentric"}]), encoding="utf-8")

        references, skipped = ReferenceImporter().read(path)

        assert [ref.provider for ref in references] == [CloudProvider.AWS]
        assert references[0].items[0].sku == "t4g.medium"
        assert len(skipped) == 1
        assert "redcentric" in skipped[0]

    def test_the_same_reference_keeps_its_key(self, tmp_path: Path) -> None:
        path = tmp_path / "references.json"
        path.write_text(json.dumps([RAW]), encoding="utf-8")

        first, _ = ReferenceImporter().read(path)
        second, _ = ReferenceImporter().read(path)

        assert first[0].reference_key == second[0].reference_key

    @pytest.mark.parametrize(("content", "said"), [("{", "not valid JSON"), ('{"a": 1}', "not a list")])
    def test_a_bad_file_is_refused(self, tmp_path: Path, content: str, said: str) -> None:
        path = tmp_path / "references.json"
        path.write_text(content, encoding="utf-8")

        with pytest.raises(PricingFileError, match=said):
            ReferenceImporter().read(path)

    def test_a_missing_file_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(PricingFileError, match="cannot be read"):
            ReferenceImporter().read(tmp_path / "none.json")


class TestSimulatorCredibility:
    @pytest.mark.parametrize(
        ("simulated", "verdict"),
        [
            (105.0, CredibilityVerdict.AGREES),
            (90.0, CredibilityVerdict.AGREES),
            (120.0, CredibilityVerdict.NEAR),
            (50.0, CredibilityVerdict.DIVERGES),
            (None, CredibilityVerdict.NOT_SIMULATED),
        ],
    )
    def test_a_simulated_cost_is_graded_by_its_deviation(self, simulated: float, verdict: CredibilityVerdict) -> None:
        deviation, graded = SimulatorCredibility().verdict(100.0, simulated)

        assert graded is verdict
        assert deviation == (None if simulated is None else pytest.approx(simulated / 100 - 1))

    def test_a_reference_matches_its_region_else_the_global_prices(self) -> None:
        references: List[CostReference] = [
            reference(CloudProvider.AWS, "eu-west-3", 100.0),
            reference(CloudProvider.OVH, "gra", 80.0),
            reference(CloudProvider.SCALEWAY, "fr-par", 70.0),
            reference(CloudProvider.AWS, "eu-west-3", 90.0, ReferenceMethod.PUBLISHED),
        ]
        result = CompareResult(
            lines=[line(CloudProvider.AWS, "eu-west-3", 104.0), line(CloudProvider.OVH, "global", 100.0)],
            notes=["scaleway: no price for Database in any region chosen."],
        )

        checks = SimulatorCredibility().match(references, result)

        assert [(check.provider, check.verdict) for check in checks] == [
            (CloudProvider.AWS, CredibilityVerdict.AGREES),
            (CloudProvider.OVH, CredibilityVerdict.NEAR),
            (CloudProvider.SCALEWAY, CredibilityVerdict.NOT_SIMULATED),
        ], "a published estimate is not checked"
        assert checks[1].note == "the provider's global prices"
        assert "Database" in checks[2].note

    def test_a_use_case_is_simulated_at_the_regions_of_its_references(self) -> None:
        query = SimulatorCredibility()._query(
            [reference(CloudProvider.AWS, "eu-west-3", 1.0), reference(CloudProvider.AWS, "us-east-1", 1.0)]
        )

        assert query.overrides == {CloudProvider.AWS: ["eu-west-3", "us-east-1"]}
        assert query.aggregate is RegionAggregate.BY_REGION
        assert query.profile == "Small web application"

    def test_the_summary_counts_the_shares_of_the_checks_simulated(self) -> None:
        checker = SimulatorCredibility()
        result = CompareResult(
            lines=[line(CloudProvider.AWS, "eu-west-3", 105.0), line(CloudProvider.OVH, "gra", 200.0)]
        )
        checks = checker.match(
            [
                reference(CloudProvider.AWS, "eu-west-3", 100.0),
                reference(CloudProvider.OVH, "gra", 100.0),
                reference(CloudProvider.SCALEWAY, "fr-par", 100.0),
            ],
            result,
        )

        summary = checker.summary(checks)

        assert summary["checks"] == 3
        assert summary["simulated"] == 2
        assert summary["agrees"] == pytest.approx(0.5)
        assert summary["median_abs_deviation"] == pytest.approx(0.525)


class TestCredibilityDoc:
    def test_the_blocks_print_the_summary_the_providers_and_every_check(self) -> None:
        checker = SimulatorCredibility()
        checks = checker.match(
            [reference(CloudProvider.AWS, "eu-west-3", 100.0), reference(CloudProvider.SCALEWAY, "fr-par", 100.0)],
            CompareResult(lines=[line(CloudProvider.AWS, "eu-west-3", 112.0)]),
        )
        doc = CredibilityDoc()

        summary = doc.summary(checker.summary(checks), date(2026, 11, 27))
        providers = doc.providers(checks)
        table = doc.checks(checks)

        assert "| Reference costs checked (use case × provider × region) | 2 |" in summary
        assert "| amazon-web-services | eu-west-3 | 1 | 1 | 0 | 1 | 0 | +12.0 % |" in providers
        assert "🟡 near" in table
        assert "⬜ not simulated" in table
