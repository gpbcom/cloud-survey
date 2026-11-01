from __future__ import annotations

from pathlib import Path

import pytest

from analytics.prices.costing.usage_profile_seeder import UsageProfileSeeder
from models.cloud.enums import CloudProvider, CompanySegment, PriceOrigin
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.storage import Storage

pytestmark = pytest.mark.db

PROFILES = """
profiles:
  - name: Web app
    segment: sme
    employees: 10-50
    description: {description}
    items:
      - {{label: Web servers, concept: Virtual machines, unit: hour, quantity: 1460, minimums: {{vcpu: 2}}, os: Linux}}
  - name: Archive
    segment: public-sector
    description: Records kept for decades.
    items:
      - {{label: Archive, concept: Archive object storage, unit: gib-month, quantity: 1024}}
"""


@pytest.fixture
def path(tmp_path: Path) -> Path:
    file = tmp_path / "usage-profiles.yaml"
    file.write_text(PROFILES.format(description="Two web servers."), encoding="utf-8")
    return file


def seeder(storage: Storage, path: Path) -> UsageProfileSeeder:
    return UsageProfileSeeder(storage, path)


def change_the_file(path: Path) -> None:
    path.write_text(PROFILES.format(description="Three web servers."), encoding="utf-8")


async def description(storage: Storage, name: str) -> str:
    read = await storage.usage_profiles.read(name)
    assert read is not None
    return read.description


class TestUsageProfileSeeder:
    async def test_the_missing_profiles_are_written_once(self, storage: Storage, path: Path) -> None:
        assert await seeder(storage, path).seed() == 2

        listed = await storage.usage_profiles.list()
        assert [profile.name for profile in listed] == ["Archive", "Web app"]
        assert all(profile.origin is PriceOrigin.CRAWLER and not profile.edited for profile in listed)
        assert listed[1].segment is CompanySegment.SME
        assert listed[1].employees == "10-50"
        assert await seeder(storage, path).seed() == 0

    async def test_a_shipped_profile_nobody_changed_follows_the_file(self, storage: Storage, path: Path) -> None:
        await seeder(storage, path).seed()
        await storage.price_quotes.create(
            PriceQuote(profile="Web app", provider=CloudProvider.AWS, region="us-east-1", currency="USD")
        )
        change_the_file(path)

        assert await seeder(storage, path).seed() == 1

        assert await description(storage, "Web app") == "Three web servers."
        assert await storage.price_quotes.list() == [], "the costs of the former profile are cleared"

    async def test_a_shipped_profile_a_person_changed_is_kept(self, storage: Storage, path: Path) -> None:
        await seeder(storage, path).seed()
        stored = await storage.usage_profiles.read("Web app")
        assert stored is not None
        await storage.usage_profiles.update(stored.model_copy(update={"description": "Mine.", "edited": True}))
        change_the_file(path)

        assert await seeder(storage, path).seed() == 0

        assert await description(storage, "Web app") == "Mine."

    async def test_a_profile_of_a_person_of_the_same_name_is_kept(self, storage: Storage, path: Path) -> None:
        await storage.usage_profiles.create(UsageProfile(name="Web app", description="Mine."))

        assert await seeder(storage, path).seed() == 1

        assert await description(storage, "Web app") == "Mine."

    async def test_a_shipped_profile_a_person_deleted_stays_deleted_until_restored(
        self, storage: Storage, path: Path
    ) -> None:
        await seeder(storage, path).seed()
        await storage.usage_profiles.delete("Web app")
        change_the_file(path)

        assert await seeder(storage, path).seed() == 0
        assert await storage.usage_profiles.read("Web app") is None

        assert await storage.usage_profiles.restore_defaults() == 1
        assert await seeder(storage, path).seed() == 1
        assert await description(storage, "Web app") == "Three web servers."

    async def test_a_restore_undoes_the_changes(self, storage: Storage, path: Path) -> None:
        await seeder(storage, path).seed()
        stored = await storage.usage_profiles.read("Archive")
        assert stored is not None
        await storage.usage_profiles.update(stored.model_copy(update={"description": "Mine.", "edited": True}))

        await storage.usage_profiles.restore_defaults()
        assert await seeder(storage, path).seed() == 1

        assert await description(storage, "Archive") == "Records kept for decades."

    async def test_the_shipped_file_is_written_whole(self, storage: Storage) -> None:
        written = await UsageProfileSeeder(storage).seed()

        assert written == len(UsageProfileSeeder(storage).defaults()) >= 25
        assert len(await storage.usage_profiles.list()) == written
