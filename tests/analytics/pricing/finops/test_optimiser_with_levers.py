from __future__ import annotations

from typing import Dict, List
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.evolution.unit_converter import UnitConverter
from analytics.pricing.file_loader import PricingFileLoader
from analytics.pricing.location.region_locator import RegionLocator
from analytics.pricing.optimise.candidate_finder import CandidateFinder
from analytics.pricing.optimise.workload_optimiser import WorkloadOptimiser
from conf import PRICE_REGIONS_PATH
from conftest import lever_item, lever_offer, lever_settings
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.field_check import RawValue
from models.pricing.compare.query import CompareQuery
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import FinOpsLever, LeverStatus, OptimisationMethod
from models.pricing.finops.offer_scope import OfferScope
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.optimise.offer_candidate import OfferCandidate


def scope_allows(scope: OfferScope, candidate: OfferCandidate) -> bool:
    allowed = {
        FinOpsLever.SPOT: scope.spot,
        FinOpsLever.COMMITMENTS: scope.commitments,
        FinOpsLever.ARM: scope.arm,
        FinOpsLever.BYOL: scope.byol,
        FinOpsLever.TIERING: candidate.storage.value in scope.storage_classes(),
    }
    return all(allowed.get(lever, True) for lever in candidate.levers())


class TestOptimiserWithLevers:
    @pytest.fixture
    def optimiser(self) -> WorkloadOptimiser:
        durations = PricingConfigLoader().load().evolution.durations
        calculator = WorkloadCalculator(lever_settings(), UsageQuantifier(durations))
        locator = RegionLocator(PricingFileLoader().load(RegionCatalog, PRICE_REGIONS_PATH))
        return WorkloadOptimiser(calculator, locator, CandidateFinder(MagicMock(), UnitConverter(durations)))

    def profile(self) -> UsageProfile:
        return UsageProfile(
            name="Startup",
            items=[
                lever_item("Batch", UsageAssumptions(interruptible=True)),
                lever_item("Dev", UsageAssumptions(scheduled=True)),
                lever_item("Archive", UsageAssumptions(), concept="Object storage", unit="gib-month", access="archive"),
            ],
        )

    def stub(self, optimiser: WorkloadOptimiser, offers: Dict[str, List[OfferCandidate]]) -> List[OfferScope]:
        scopes: List[OfferScope] = []

        async def find(found: UsageItem, *_: RawValue, **__: RawValue) -> List[OfferCandidate]:
            scope = _[3] if len(_) > 3 and isinstance(_[3], OfferScope) else OfferScope()
            scopes.append(scope)
            return [
                candidate
                for candidate in offers[found.label]
                if not candidate.levers() or scope_allows(scope, candidate)
            ]

        optimiser.finder.find = AsyncMock(side_effect=find)  # type: ignore[method-assign]
        return scopes

    async def test_each_lever_lowers_its_item_and_is_credited(self, optimiser: WorkloadOptimiser) -> None:
        self.stub(
            optimiser,
            {
                "Batch": [lever_offer("Batch", 0.10), lever_offer("Batch", 0.03, model="spot")],
                "Dev": [lever_offer("Dev", 0.10)],
                "Archive": [
                    lever_offer("Archive", 0.023, offer="S3 Standard"),
                    lever_offer("Archive", 0.002, offer="Glacier Deep Archive", storage="archive"),
                ],
            },
        )
        query = CompareQuery(
            method=OptimisationMethod.SEPARABLE, alternatives=0, levers=["spot", "schedule", "tiering"]
        )
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"])

        configurations, _, coverage = await optimiser.run(query, self.profile(), [choice])

        best = configurations[0]
        by_label = {entry.label: entry for entry in best.items}
        assert by_label["Batch"].levers == [FinOpsLever.SPOT]
        assert by_label["Dev"].cost_usd == pytest.approx(217.0 * 0.10)
        assert by_label["Dev"].levers == [FinOpsLever.SCHEDULE]
        assert by_label["Archive"].levers == [FinOpsLever.TIERING]
        assert best.baseline() == pytest.approx(730 * 0.10 * 2 + 730 * 0.023)
        assert best.savings()[FinOpsLever.SPOT] == pytest.approx(730 * 0.07)
        statuses = {entry.lever: entry.status for entry in coverage}
        assert statuses[FinOpsLever.SPOT] == LeverStatus.USED
        assert statuses[FinOpsLever.ARM] == LeverStatus.OFF

    async def test_without_lever_the_cost_is_the_baseline(self, optimiser: WorkloadOptimiser) -> None:
        self.stub(
            optimiser,
            {
                "Batch": [lever_offer("Batch", 0.10), lever_offer("Batch", 0.03, model="spot")],
                "Dev": [lever_offer("Dev", 0.10)],
                "Archive": [lever_offer("Archive", 0.023), lever_offer("Archive", 0.002, storage="archive")],
            },
        )
        query = CompareQuery(method=OptimisationMethod.SEPARABLE, alternatives=0)
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"])

        configurations, _, _ = await optimiser.run(query, self.profile(), [choice])

        assert configurations[0].total_usd == pytest.approx(configurations[0].baseline())
        assert configurations[0].savings() == {}
