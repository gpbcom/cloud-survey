from __future__ import annotations

import pytest

from analytics.pricing.finops.lever_pricer import LeverPricer
from conftest import lever_item, lever_offer, lever_settings
from models.cloud.enums import StorageAccess
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.query import CompareQuery
from models.pricing.enums import FinOpsLever

ALL = [lever.value for lever in FinOpsLever]


class TestLeverPricer:
    def test_spot_opens_to_an_interruptible_item_only(self) -> None:
        pricer = LeverPricer(AssumptionSet())
        query = CompareQuery(levers=ALL)
        batch = lever_item("Batch", UsageAssumptions(interruptible=True))

        assert pricer.scope(batch, UsageAssumptions(interruptible=True), query, False).spot
        assert not pricer.scope(batch, UsageAssumptions(), query, False).spot
        assert not pricer.scope(batch, UsageAssumptions(interruptible=True), CompareQuery(), False).spot

    def test_own_licences_tiering_and_commitments_follow_their_flags(self) -> None:
        pricer = LeverPricer(AssumptionSet())
        query = CompareQuery(levers=ALL)
        logs = lever_item("Logs", UsageAssumptions(), concept="Object storage", unit="gib-month", access="archive")

        assert pricer.scope(logs, UsageAssumptions(), query, False).access == StorageAccess.ARCHIVE
        assert pricer.scope(logs, UsageAssumptions(), CompareQuery(), False).access == StorageAccess.FREQUENT
        assert pricer.scope(logs, UsageAssumptions(own_licences=True), query, False).byol
        assert pricer.scope(logs, UsageAssumptions(), query, True).commitments
        assert not pricer.scope(logs, UsageAssumptions(), query, False).commitments

    def test_office_hours_shorten_a_scheduled_item_only(self) -> None:
        pricer = LeverPricer(AssumptionSet())
        query = CompareQuery(levers=["schedule"])
        dev = lever_item("Dev", UsageAssumptions(scheduled=True))

        assert pricer.hours(dev, UsageAssumptions(scheduled=True), query) == (pytest.approx(217.0), True)
        assert pricer.hours(dev, UsageAssumptions(), query) == (pytest.approx(730.0), False)
        assert pricer.hours(dev, UsageAssumptions(scheduled=True), CompareQuery())[1] is False

    def test_the_sustained_use_and_negotiated_discounts_multiply_the_price(self) -> None:
        pricer = LeverPricer(lever_settings())
        query = CompareQuery(levers=["sustained-use", "negotiated"])
        n1 = lever_offer("Servers", 1.0, "google-cloud-platform", offer="N1 Predefined Instance Core")
        e2 = lever_offer("Servers", 1.0, "google-cloud-platform", offer="E2 Instance Core")

        assert pricer.discounted(n1, 730, query).usd == pytest.approx(0.7)
        assert pricer.discounted(n1, 365, query).usd == pytest.approx(0.9)
        assert pricer.discounted(e2, 730, query).usd == 1.0
        assert pricer.discounted(lever_offer("Servers", 1.0), 730, query).usd == pytest.approx(0.9)
        assert pricer.discounted(n1, 730, CompareQuery()).usd == 1.0

    def test_the_levers_of_an_offer_are_named(self) -> None:
        pricer = LeverPricer(lever_settings())
        query = CompareQuery(levers=ALL)
        spot = lever_offer("Batch", 0.03, model="spot", arm=True)

        assert pricer.levers(spot, 730, query, True) == [
            FinOpsLever.SPOT,
            FinOpsLever.ARM,
            FinOpsLever.SCHEDULE,
            FinOpsLever.NEGOTIATED,
        ]
