from __future__ import annotations

from datetime import date

import pytest

from analytics.pricing.credibility.reference_importer import ReferenceImporter
from models.cloud.enums import CloudProvider
from models.pricing.credibility.cost_reference import CostReference
from models.pricing.credibility.reference_item import ReferenceItem
from models.pricing.enums import Comparability, ReferenceMethod
from storage.storage import Storage

pytestmark = pytest.mark.db


def reference(key: str, profile: str = "Small web application", usd: float = 76.62) -> CostReference:
    return CostReference(
        reference_key=key,
        profile=profile,
        provider=CloudProvider.AWS,
        region="eu-west-3",
        monthly_usd=usd,
        method=ReferenceMethod.RECOMPUTED,
        items=[
            ReferenceItem(
                label="Web servers", sku="t4g.medium", unit_price=0.0376, unit="hour", quantity=1460, subtotal_usd=54.9
            )
        ],
        source_urls=["https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/eu-west-3/index.csv"],
        retrieved=date(2026, 11, 27),
        comparability=Comparability.EXACT,
    )


class TestCostReferenceRepository:
    async def test_a_reference_round_trips_and_is_listed_by_use_case(self, storage: Storage) -> None:
        await storage.cost_references.create(reference("a"))
        await storage.cost_references.create(reference("b", "Data archive"))

        assert await storage.cost_references.read("a") == reference("a")
        assert [ref.reference_key for ref in await storage.cost_references.list(["Data archive"])] == ["b"]
        assert len(await storage.cost_references.list()) == 2

    async def test_a_reference_is_updated_then_deleted(self, storage: Storage) -> None:
        await storage.cost_references.create(reference("a"))

        assert await storage.cost_references.update(reference("a", usd=80.0))
        read = await storage.cost_references.read("a")
        assert read is not None
        assert read.monthly_usd == 80.0
        assert await storage.cost_references.delete("a")
        assert not await storage.cost_references.delete("a")
        assert not await storage.cost_references.update(reference("a"))

    async def test_importing_twice_updates_instead_of_adding(self, storage: Storage) -> None:
        importer = ReferenceImporter()

        assert await importer.write(storage, [reference("a")]) == (1, 0)
        assert await importer.write(storage, [reference("a", usd=90.0)]) == (0, 1)
        assert len(await storage.cost_references.list()) == 1
