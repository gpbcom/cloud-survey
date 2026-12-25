from __future__ import annotations

from datetime import date
from typing import ClassVar, List

import pytest

from analytics.pricing.finops.commitment_ladder import CommitmentLadder
from models.cloud.enums import CloudProvider
from models.pricing.optimise.configuration import Configuration
from models.pricing.optimise.configuration_item import ConfigurationItem


class TestCommitmentLadder:
    MONTHS: ClassVar[List[date]] = [date(2026, month, 28) for month in range(1, 7)]

    def test_a_flat_workload_commits_its_whole_share_from_the_start(self) -> None:
        monthly = [(end, 100.0) for end in self.MONTHS]

        laddered, saved = CommitmentLadder().ladder(monthly, 0.6, 0.5, 3)

        assert [cost for _, cost in laddered] == pytest.approx([70.0] * 6)
        assert saved == pytest.approx(180.0)

    def test_a_peak_stays_on_demand(self) -> None:
        monthly = list(zip(self.MONTHS, [100.0, 100.0, 300.0, 100.0, 100.0, 100.0], strict=True))

        laddered, _ = CommitmentLadder().ladder(monthly, 1.0, 0.5, 2)

        assert laddered[2][1] == pytest.approx(300.0 - 100.0 * 0.5)
        assert laddered[3][1] == pytest.approx(50.0)

    def test_a_growth_is_committed_as_it_settles_and_never_wasted(self) -> None:
        monthly = list(zip(self.MONTHS, [100.0, 200.0, 300.0, 400.0, 500.0, 600.0], strict=True))

        laddered, saved = CommitmentLadder().ladder(monthly, 1.0, 0.6, 12)

        assert [cost for _, cost in laddered] == pytest.approx([60.0, 120.0, 180.0, 240.0, 300.0, 360.0])
        assert saved == pytest.approx(0.4 * 2100.0)

    def test_the_terms_come_from_the_committed_items_of_the_best_configuration(self) -> None:
        items = [
            ConfigurationItem(
                label="Servers",
                offer="m7g.large",
                model="reserved 3y Partial Upfront",
                quantity=2,
                unit_usd=30,
                cost_usd=60,
                levers=["commitments"],
                baseline_usd=100,
            ),
            ConfigurationItem(label="Disk", offer="gp3", quantity=1, unit_usd=25, cost_usd=25, baseline_usd=25),
        ]
        best = Configuration(provider=CloudProvider.AWS, kind="best", total_usd=85, items=items)

        assert CommitmentLadder().terms(best) == (pytest.approx(0.8), pytest.approx(0.6), 36)
        plain = Configuration(provider=CloudProvider.AWS, kind="best", total_usd=25, items=items[1:])
        assert CommitmentLadder().terms(plain) is None
