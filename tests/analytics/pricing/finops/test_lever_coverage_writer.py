from __future__ import annotations

from analytics.pricing.finops.lever_coverage_writer import LeverCoverageWriter
from conftest import lever_offer
from models.cloud.enums import CloudProvider
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.query import CompareQuery
from models.pricing.enums import FinOpsLever, LeverStatus
from models.pricing.finops.offer_scope import OfferScope


class TestLeverCoverageWriter:
    def test_each_lever_says_what_it_did(self) -> None:
        writer = LeverCoverageWriter(AssumptionSet())
        query = CompareQuery(levers=["spot", "arm", "tiering", "schedule", "sustained-use"])
        scopes = {"Batch": OfferScope(spot=True, arm=True), "Web": OfferScope(arm=True)}
        offers = [
            lever_offer("Batch", 0.1, vcpu=2),
            lever_offer("Batch", 0.08, arm=True, vcpu=2),
            lever_offer("Web", 0.1, vcpu=2),
        ]

        coverage = {entry.lever: entry for entry in writer.write(CloudProvider.AWS, query, scopes, [], offers, None)}

        assert coverage[FinOpsLever.SPOT].status == LeverStatus.MISSING
        assert "No spot price stored for Batch" in coverage[FinOpsLever.SPOT].detail
        assert coverage[FinOpsLever.ARM].status == LeverStatus.AVAILABLE
        assert coverage[FinOpsLever.TIERING].status == LeverStatus.NOT_APPLICABLE
        assert coverage[FinOpsLever.SCHEDULE].status == LeverStatus.NOT_APPLICABLE
        assert coverage[FinOpsLever.SUSTAINED_USE].status == LeverStatus.NOT_APPLICABLE
        assert coverage[FinOpsLever.COMMITMENTS].status == LeverStatus.OFF
        assert len(coverage) == len(FinOpsLever)
