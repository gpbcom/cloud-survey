from __future__ import annotations

import pytest

from analytics.pricing.costing.assumptions_store import AssumptionsStore
from models.cloud.enums import CloudProvider, CompanySegment, PriceOrigin
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.assumptions.billing_rule import BillingRule
from models.pricing.assumptions.stored_assumption_set import StoredAssumptionSet
from storage.exception import StorageWriteError
from storage.storage import Storage

pytestmark = pytest.mark.db

EDITED = AssumptionSet(
    defaults=UsageAssumptions(hours_per_day=10, uptime=0.5),
    stages={CompanySegment.STARTUP: UsageAssumptions(users=42)},
    billing=[BillingRule(provider=CloudProvider.AWS, increment_s=1, minimum_s=60, note="per second")],
)


class TestUsageAssumptionsRepository:
    async def test_a_set_round_trips_through_the_database(self, storage: Storage) -> None:
        stored = StoredAssumptionSet(
            name="current", defaults=EDITED.defaults, stages=EDITED.stages, billing=EDITED.billing
        )

        await storage.usage_assumptions.create(stored)

        assert await storage.usage_assumptions.read("current") == stored
        assert await storage.usage_assumptions.list() == [stored]

    async def test_a_set_is_updated_then_deleted(self, storage: Storage) -> None:
        stored = StoredAssumptionSet(name="current")
        await storage.usage_assumptions.create(stored)

        assert await storage.usage_assumptions.update(stored.model_copy(update={"edited": True}))
        read = await storage.usage_assumptions.read("current")
        assert read is not None
        assert read.edited
        assert await storage.usage_assumptions.delete("current")
        assert await storage.usage_assumptions.read("current") is None
        assert not await storage.usage_assumptions.delete("current")
        assert not await storage.usage_assumptions.update(stored)

    async def test_a_key_is_stored_once(self, storage: Storage) -> None:
        await storage.usage_assumptions.create(StoredAssumptionSet(name="current"))

        with pytest.raises(StorageWriteError):
            await storage.usage_assumptions.create(StoredAssumptionSet(name="current"))


class TestAssumptionsStore:
    async def test_the_shipped_set_seeds_the_database(self, storage: Storage) -> None:
        store = AssumptionsStore(storage)

        loaded = await store.load()

        stored = await storage.usage_assumptions.read("current")
        assert stored is not None
        assert stored.origin is PriceOrigin.CRAWLER
        assert not stored.edited
        assert stored.assumptions() == loaded == store.defaults()

    async def test_a_person_s_set_stays_until_restored(self, storage: Storage) -> None:
        store = AssumptionsStore(storage)
        await store.load()

        await store.save(EDITED)

        assert await store.is_edited()
        assert await store.load() == EDITED
        assert await store.restore()
        assert not await store.restore()
        assert await store.load() == store.defaults()

    async def test_a_shipped_set_nobody_edited_follows_the_file(self, storage: Storage) -> None:
        await storage.usage_assumptions.create(StoredAssumptionSet(name="current", defaults=UsageAssumptions(users=1)))
        store = AssumptionsStore(storage)

        assert await store.load() == store.defaults()
        stored = await storage.usage_assumptions.read("current")
        assert stored is not None
        assert stored.assumptions() == store.defaults()
