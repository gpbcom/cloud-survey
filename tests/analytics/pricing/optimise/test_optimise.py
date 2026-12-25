from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Optional, Sequence
from unittest.mock import AsyncMock, MagicMock

import pytest

from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from analytics.pricing.evolution.unit_converter import UnitConverter
from analytics.pricing.file_loader import PricingFileLoader
from analytics.pricing.location.region_locator import RegionLocator
from analytics.pricing.optimise.candidate_finder import CandidateFinder
from analytics.pricing.optimise.dominance_filter import DominanceFilter
from analytics.pricing.optimise.milp_optimiser import MilpOptimiser
from analytics.pricing.optimise.ranked_enumerator import RankedEnumerator
from analytics.pricing.optimise.workload_optimiser import WorkloadOptimiser
from conf import PRICE_REGIONS_PATH
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.field_check import RawValue
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.query import CompareQuery
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.enums import ConfigurationKind, OptimisationMethod
from models.pricing.finops.offer_scope import OfferScope
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.optimise.item_demand import ItemDemand
from models.pricing.optimise.offer_candidate import OfferCandidate


def offer(
    usd: float,
    name: str = "m",
    vcpu: Optional[float] = None,
    memory: Optional[float] = None,
    region: str = "eu-west-3",
    model: str = "on-demand",
    label: str = "Servers",
) -> OfferCandidate:
    return OfferCandidate(
        label=label,
        provider=CloudProvider.AWS,
        region=region,
        sku_key=f"{name}-{region}-{model}-{usd}",
        service="Amazon EC2",
        offer=name,
        vcpu=vcpu,
        memory_gib=memory,
        model=model,
        term="3y" if model != "on-demand" else "none",
        usd=usd,
    )


class TestDominanceFilter:
    def test_a_dearer_and_smaller_offer_is_left_out(self) -> None:
        cheap_large = offer(0.1, "large", 4, 16)
        dear_small = offer(0.2, "small", 2, 8)
        dear_larger = offer(0.3, "xlarge", 8, 32)

        kept = DominanceFilter().prune([dear_small, cheap_large, dear_larger])

        assert [found.offer for found in kept] == ["large", "xlarge"]

    def test_the_same_machine_under_two_keys_is_kept_once(self) -> None:
        twin = offer(0.1, "twin", 2, 4).model_copy(update={"sku_key": "other"})

        assert len(DominanceFilter().prune([offer(0.1, "twin", 2, 4), twin])) == 1

    def test_offers_of_another_region_or_model_are_not_compared(self) -> None:
        offers = [
            offer(0.1, "a", 4, 16),
            offer(0.2, "b", 2, 8, region="us-east-1"),
            offer(0.2, "c", 2, 8, model="reserved"),
        ]

        assert len(DominanceFilter().prune(offers)) == 3

    def test_an_offer_without_size_is_not_dominated_by_a_sized_one(self) -> None:
        assert len(DominanceFilter().prune([offer(0.1, "sized", 2, 4), offer(0.2, "unsized")])) == 2


class TestRankedEnumerator:
    def test_the_k_cheapest_configurations_are_ranked_exactly(self) -> None:
        costs = [[1.0, 2.0, 10.0], [5.0, 5.5]]

        ranked = RankedEnumerator().best(costs, 4)

        assert [total for total, _ in ranked] == [6.0, 6.5, 7.0, 7.5]
        assert ranked[0][1] == (0, 0)
        assert {ranked[1][1], ranked[2][1]} == {(0, 1), (1, 0)}

    def test_fewer_configurations_than_asked_are_all_ranked(self) -> None:
        assert len(RankedEnumerator().best([[1.0], [2.0]], 5)) == 1

    def test_an_item_without_offer_ranks_nothing(self) -> None:
        assert RankedEnumerator().best([[1.0], []], 3) == []

    def test_the_spread_picks_the_median_p90_and_dearest_offers(self) -> None:
        costs = [[float(value) for value in range(1, 12)]]

        spread = RankedEnumerator().spread(costs)

        assert spread[ConfigurationKind.MEDIAN] == (6.0, (5,))
        assert spread[ConfigurationKind.P90] == (10.0, (9,))
        assert spread[ConfigurationKind.DEAREST] == (11.0, (10,))


class TestMilpOptimiser:
    def demand(self, candidates: Sequence[OfferCandidate], hours: float = 730.0, instances: float = 2.0) -> ItemDemand:
        return ItemDemand(
            label="Servers",
            unit="hour",
            quantity=instances * hours,
            packed=True,
            hours_each=hours,
            instances=instances,
            vcpu=4,
            memory_gib=16,
            candidates=list(candidates),
        )

    def test_machines_are_packed_into_the_cheapest_whole_instances(self) -> None:
        small = offer(0.10, "small", 2, 8)
        large = offer(0.15, "large", 8, 32)

        (cost, used), *_ = MilpOptimiser().solve([self.demand([small, large])], 1)

        assert used == [(0, 1, 1.0)], "one large instance holds two of the needed ones"
        assert cost == pytest.approx(0.15 * 730)

    def test_a_commitment_is_picked_only_where_the_usage_pays_for_it(self) -> None:
        on_demand = offer(0.20, "od", 4, 16)
        reserved = offer(0.12, "ri", 4, 16, model="reserved")

        (_, always_on), *_ = MilpOptimiser().solve([self.demand([on_demand, reserved])], 1)
        (_, part_time), *_ = MilpOptimiser().solve([self.demand([on_demand, reserved], hours=200)], 1)

        assert always_on == [(0, 1, 2.0)], "reserved: 730 h × 0.12 < 730 h × 0.20"
        assert part_time == [(0, 0, 2.0)], "on demand: 200 h × 0.20 < 730 h × 0.12"

    def test_every_item_sits_in_one_region(self) -> None:
        servers = self.demand(
            [offer(0.10, "a", 4, 16, region="eu-west-3"), offer(0.30, "b", 4, 16, region="us-east-1")]
        )
        disk = ItemDemand(
            label="Disk",
            unit="gib-month",
            quantity=100,
            candidates=[
                offer(0.05, "ebs", region="eu-west-3", label="Disk"),
                offer(0.01, "ebs", region="us-east-1", label="Disk"),
            ],
        )

        (cost, used), *_ = MilpOptimiser().solve([servers, disk], 1, co_locate=True)
        (apart, _), *_ = MilpOptimiser().solve([servers, disk], 1, co_locate=False)

        assert sorted(used) == [(0, 0, 2.0), (1, 0, 1.0)], "the dearer disk of the cheaper region"
        assert cost == pytest.approx(2 * 730 * 0.10 + 100 * 0.05)
        assert apart == pytest.approx(2 * 730 * 0.10 + 100 * 0.01)

    def test_the_next_configurations_use_other_offers(self) -> None:
        offers = [offer(0.10, "a", 4, 16), offer(0.11, "b", 4, 16), offer(0.12, "c", 4, 16)]

        solutions = MilpOptimiser().solve([self.demand(offers)], 3)

        assert [round(cost, 2) for cost, _ in solutions] == [146.0, 160.6, 175.2]
        assert len({tuple(used) for _, used in solutions}) == 3

    def test_tiny_instances_do_not_pack_a_machine(self) -> None:
        nano = offer(0.01, "nano", 1, 0.5)

        assert MilpOptimiser().solve([self.demand([nano])], 1) == [], "below half an instance needed"

    def test_an_item_without_offer_has_no_configuration(self) -> None:
        assert MilpOptimiser().solve([self.demand([])], 1) == []


class TestWorkloadOptimiser:
    @pytest.fixture
    def optimiser(self) -> WorkloadOptimiser:
        durations = PricingConfigLoader().load().evolution.durations
        calculator = WorkloadCalculator(AssumptionSet(), UsageQuantifier(durations))
        locator = RegionLocator(PricingFileLoader().load(RegionCatalog, PRICE_REGIONS_PATH))
        finder = CandidateFinder(MagicMock(), UnitConverter(durations))
        return WorkloadOptimiser(calculator, locator, finder)

    def profile(self) -> UsageProfile:
        return UsageProfile(
            name="Web",
            items=[
                UsageItem(
                    label="Servers",
                    concept="Virtual machines",
                    unit="hour",
                    quantity=Decimal(1460),
                    minimums={"vcpu": Decimal(4), "memory_gib": Decimal(16)},
                ),
                UsageItem(label="Disk", concept="Block storage", unit="gib-month", quantity=Decimal(100)),
            ],
        )

    def stub(self, optimiser: WorkloadOptimiser, offers: Dict[str, List[OfferCandidate]]) -> None:
        async def find(item: UsageItem, *_: RawValue, **__: RawValue) -> List[OfferCandidate]:
            return offers[item.label]

        optimiser.finder.find = AsyncMock(side_effect=find)  # type: ignore[method-assign]

    async def test_the_separable_method_ranks_and_spreads(self, optimiser: WorkloadOptimiser) -> None:
        self.stub(
            optimiser,
            {
                "Servers": [offer(0.2, "m5", 4, 16), offer(0.3, "m6", 4, 32), offer(0.4, "c6", 8, 16)],
                "Disk": [offer(0.08, "gp3", label="Disk"), offer(0.1, "gp2", label="Disk")],
            },
        )
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"])
        query = CompareQuery(method=OptimisationMethod.SEPARABLE, alternatives=1)

        configurations, notes, _ = await optimiser.run(query, self.profile(), [choice])

        kinds = [configuration.kind for configuration in configurations]
        assert kinds == [
            ConfigurationKind.BEST,
            ConfigurationKind.ALTERNATIVE,
            ConfigurationKind.MEDIAN,
            ConfigurationKind.P90,
            ConfigurationKind.DEAREST,
        ]
        assert configurations[0].total_usd == pytest.approx(1460 * 0.2 + 100 * 0.08)
        assert configurations[0].items[0].offer == "m5"
        assert configurations[1].gap > 0
        assert notes == []

    async def test_the_milp_method_packs_the_machines(self, optimiser: WorkloadOptimiser) -> None:
        self.stub(
            optimiser,
            {
                "Servers": [offer(0.2, "m5", 4, 16), offer(0.3, "m5.2x", 8, 32)],
                "Disk": [offer(0.08, "gp3", label="Disk")],
            },
        )
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"])

        configurations, _, _ = await optimiser.run(CompareQuery(alternatives=0), self.profile(), [choice])

        best = configurations[0]
        assert best.method is OptimisationMethod.MILP
        assert [(item.offer, item.quantity, item.unit) for item in best.items] == [
            ("m5.2x", 1.0, "instances"),
            ("gp3", 100.0, "gib-month"),
        ]
        assert best.total_usd == pytest.approx(730 * 0.3 + 100 * 0.08)

    async def test_a_provider_without_offer_for_an_item_is_named(self, optimiser: WorkloadOptimiser) -> None:
        self.stub(optimiser, {"Servers": [offer(0.2, "m5", 4, 16)], "Disk": []})
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"])

        configurations, notes, _ = await optimiser.run(CompareQuery(), self.profile(), [choice])

        assert configurations == []
        assert notes == ["amazon-web-services: no offer for Disk."]

    async def test_a_provider_out_of_the_residency_rule_is_named(self, optimiser: WorkloadOptimiser) -> None:
        self.stub(optimiser, {"Servers": [], "Disk": []})
        choice = RegionChoice(provider=CloudProvider.AWS, reason="No region in Switzerland.")

        _, notes, _ = await optimiser.run(CompareQuery(), self.profile(), [choice])

        assert notes == ["amazon-web-services: No region in Switzerland."]


class TestCandidateFinder:
    def test_a_packed_item_drops_its_vcpu_and_memory_minimums(self) -> None:
        finder = CandidateFinder(MagicMock(), UnitConverter(PricingConfigLoader().load().evolution.durations))
        item = UsageItem(
            label="Servers",
            concept="Virtual machines",
            unit="hour",
            quantity=Decimal(730),
            minimums={"vcpu": Decimal(4), "memory_gib": Decimal(16), "storage_gib": Decimal(50)},
        )

        strict = finder._parameters(item, [CloudProvider.AWS], [], False, OfferScope())
        relaxed = finder._parameters(item, [CloudProvider.AWS], [], True, OfferScope(commitments=True))

        assert (strict["vcpu"], strict["memory_gib"], strict["models"]) == (Decimal(4), Decimal(16), ["on-demand"])
        assert (relaxed["vcpu"], relaxed["memory_gib"], relaxed["storage_gib"]) == (None, None, Decimal(50))
        assert {"reserved", "savings-plan", "commitment"} <= set(relaxed["models"])
        assert "3y" in relaxed["terms"]

    async def test_an_item_without_concept_nor_family_finds_nothing(self) -> None:
        finder = CandidateFinder(MagicMock(), UnitConverter(PricingConfigLoader().load().evolution.durations))
        item = UsageItem(label="Orphan", unit="hour", quantity=Decimal(1))

        assert await finder.find(item, [CloudProvider.AWS]) == []


class TestOptimiserWithExclusiveServices:
    async def test_a_provider_without_the_service_is_optimised_on_its_fallbacks(self) -> None:
        durations = PricingConfigLoader().load().evolution.durations
        optimiser = WorkloadOptimiser(
            WorkloadCalculator(AssumptionSet(), UsageQuantifier(durations)),
            RegionLocator(PricingFileLoader().load(RegionCatalog, PRICE_REGIONS_PATH)),
            CandidateFinder(MagicMock(), UnitConverter(durations)),
        )
        profile = UsageProfile.model_validate(
            {
                "name": "Vector search API",
                "items": [
                    {
                        "label": "Vectors",
                        "concept": "Vector search",
                        "unit": "hour",
                        "quantity": 730,
                        "fallbacks": [
                            {"label": "Self-managed", "concept": "Virtual machines", "unit": "hour", "quantity": 730}
                        ],
                    }
                ],
            }
        )
        offers = {"Vectors": [], "Vectors ▸ Self-managed": [offer(0.3, "m5.2xlarge", label="Vectors ▸ Self-managed")]}

        async def find(item: UsageItem, *_: RawValue, **__: RawValue) -> List[OfferCandidate]:
            return offers[item.label]

        optimiser.finder.find = AsyncMock(side_effect=find)  # type: ignore[method-assign]
        choice = RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"])

        configurations, notes, _ = await optimiser.run(
            CompareQuery(method=OptimisationMethod.SEPARABLE, alternatives=0), profile, [choice]
        )

        assert configurations[0].items[0].label == "Vectors ▸ Self-managed"
        assert configurations[0].total_usd == pytest.approx(730 * 0.3)
        assert notes == ["amazon-web-services: Vectors: no equivalent service, replaced by Self-managed."]
