from __future__ import annotations

from decimal import Decimal

import pytest

from models.cloud.enums import CloudProvider, CompanySegment, PriceOrigin, PriceUnit
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.exception import StorageWriteError
from storage.storage import Storage

pytestmark = pytest.mark.db


def profile(name: str, origin: PriceOrigin = PriceOrigin.USER, edited: bool = False) -> UsageProfile:
    return UsageProfile(
        name=name,
        description="Two web servers.",
        segment=CompanySegment.SME,
        employees="10-50",
        items=[UsageItem(label="Web servers", concept="Virtual machines", unit=PriceUnit.HOUR, quantity=Decimal(1460))],
        origin=origin,
        edited=edited,
    )


async def quote(storage: Storage, name: str) -> None:
    await storage.price_quotes.create(
        PriceQuote(profile=name, provider=CloudProvider.AWS, region="us-east-1", currency="USD")
    )


class TestUsageProfileRepository:
    async def test_the_segment_and_the_size_are_stored(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Web app"))

        read = await storage.usage_profiles.read("Web app")

        assert read is not None
        assert read.segment is CompanySegment.SME
        assert read.employees == "10-50"
        assert read == profile("Web app")

    async def test_a_shipped_profile_deleted_is_kept_out_of_sight(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Shipped", PriceOrigin.CRAWLER))
        await quote(storage, "Shipped")

        assert await storage.usage_profiles.delete("Shipped")

        assert await storage.usage_profiles.read("Shipped") is None
        assert await storage.usage_profiles.list() == []
        assert await storage.usage_profiles.removed() == ["Shipped"]
        assert await storage.price_quotes.list(["Shipped"]) == [], "its cached costs are cleared"
        assert await storage.usage_profiles.delete("Shipped") is False, "already deleted"
        assert await storage.usage_profiles.update(profile("Shipped", PriceOrigin.CRAWLER)) is False

    async def test_a_profile_of_a_person_is_deleted_for_good(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Mine"))
        await quote(storage, "Mine")

        assert await storage.usage_profiles.delete("Mine")

        assert await storage.usage_profiles.removed() == []
        assert await storage.price_quotes.list() == []
        assert await storage.usage_profiles.delete("Mine") is False

    async def test_a_new_profile_takes_the_name_of_a_deleted_shipped_one(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Shipped", PriceOrigin.CRAWLER))
        await storage.usage_profiles.delete("Shipped")

        created = await storage.usage_profiles.create(profile("Shipped"))

        assert created.origin is PriceOrigin.USER
        assert await storage.usage_profiles.removed() == []
        assert [item.name for item in await storage.usage_profiles.list()] == ["Shipped"]

    async def test_a_listed_name_cannot_be_created_twice(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Web app"))

        with pytest.raises(StorageWriteError):
            await storage.usage_profiles.create(profile("Web app"))

    async def test_an_update_clears_the_cached_costs(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Web app"))
        await quote(storage, "Web app")

        assert await storage.usage_profiles.update(profile("Web app").model_copy(update={"employees": "50+"}))

        read = await storage.usage_profiles.read("Web app")
        assert read is not None
        assert read.employees == "50+"
        assert await storage.price_quotes.list() == []

    async def test_the_list_pages_by_name(self, storage: Storage) -> None:
        for name in ("c", "a", "b"):
            await storage.usage_profiles.create(profile(name))

        assert [item.name for item in await storage.usage_profiles.list()] == ["a", "b", "c"]
        assert [item.name for item in await storage.usage_profiles.list(offset=1, limit=1)] == ["b"]

    async def test_the_defaults_are_restored(self, storage: Storage) -> None:
        await storage.usage_profiles.create(profile("Deleted", PriceOrigin.CRAWLER))
        await storage.usage_profiles.create(profile("Changed", PriceOrigin.CRAWLER, edited=True))
        await storage.usage_profiles.create(profile("Kept", PriceOrigin.CRAWLER))
        await storage.usage_profiles.create(profile("Mine", edited=True))
        await storage.usage_profiles.delete("Deleted")
        await quote(storage, "Changed")

        assert await storage.usage_profiles.restore_defaults() == 2

        listed = {item.name: item for item in await storage.usage_profiles.list()}
        assert sorted(listed) == ["Changed", "Deleted", "Kept", "Mine"]
        assert not listed["Changed"].edited
        assert listed["Mine"].edited, "the profiles of a person are left alone"
        assert await storage.usage_profiles.removed() == []
        assert await storage.price_quotes.list() == []
        assert await storage.usage_profiles.restore_defaults() == 0

    async def test_the_concept_names_are_listed_once(self, storage: Storage) -> None:
        await storage.correspondences.create("Virtual machines", None, [])
        await storage.correspondences.create("Object storage", None, [])

        assert await storage.usage_profiles.concept_names() == ["Object storage", "Virtual machines"]
