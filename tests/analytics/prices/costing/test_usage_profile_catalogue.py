from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Dict, List, Set

import pytest
import yaml
from pydantic import JsonValue

from analytics.prices.costing.usage_profile_seeder import UsageProfileSeeder
from conf import PRICE_PROFILES_PATH
from models.cloud.enums import CompanySegment, PriceOrigin, PriceUnit
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.configuration.storage.storage_settings import StorageSettings
from storage.storage import Storage

# The names of the service concepts of the Correspondences tab, recorded from the dev database: the concepts are
# matched by the language model, no file of the repository curates them.
CONCEPTS_FIXTURE = Path(__file__).parents[3] / "fixtures" / "prices" / "service-concepts.txt"
# The unit each concept is consumed in by the shipped profiles: machines and managed services by the hour, storage
# by the GiB-month, delivery by the GiB, DNS by the query.
STORAGE = {
    "Object storage",
    "Archive object storage",
    "Persistent block volumes",
    "Cloud backup service",
    "Managed NFS file storage",
}
UNITS: Dict[str, PriceUnit] = {
    **{concept: PriceUnit.GIB_MONTH for concept in STORAGE},
    "Content delivery network": PriceUnit.GIB,
    "Authoritative DNS hosting": PriceUnit.REQUEST,
}
HOURS_A_MONTH = 730


@pytest.fixture(scope="module")
def raw_profiles() -> List[Dict[str, JsonValue]]:
    raw = yaml.safe_load(PRICE_PROFILES_PATH.read_text(encoding="utf-8"))
    return [entry for entry in raw["profiles"] if isinstance(entry, dict)]


@pytest.fixture(scope="module")
def seeder() -> UsageProfileSeeder:
    return UsageProfileSeeder(Storage(StorageSettings()))


@pytest.fixture(scope="module")
def shipped(seeder: UsageProfileSeeder) -> List[UsageProfile]:
    return seeder.defaults()


@pytest.fixture(scope="module")
def concepts() -> Set[str]:
    return set(CONCEPTS_FIXTURE.read_text(encoding="utf-8").splitlines())


def test_every_shipped_profile_is_valid(raw_profiles: List[Dict[str, JsonValue]], shipped: List[UsageProfile]) -> None:
    assert len(shipped) == len(raw_profiles) >= 25
    assert all(profile.origin is PriceOrigin.CRAWLER and not profile.edited for profile in shipped)


def test_the_names_are_unique(shipped: List[UsageProfile]) -> None:
    assert [name for name, count in Counter(profile.name for profile in shipped).items() if count > 1] == []


def test_every_segment_has_profiles_and_every_profile_a_segment(shipped: List[UsageProfile]) -> None:
    counts = Counter(profile.segment for profile in shipped)

    assert None not in counts
    assert {segment: counts[segment] >= 2 for segment in CompanySegment} == {
        segment: True for segment in CompanySegment
    }


def test_every_profile_is_described_in_plain_english(shipped: List[UsageProfile]) -> None:
    assert [profile.name for profile in shipped if not profile.description or ";" in profile.description] == []
    assert [profile.name for profile in shipped if not profile.employees] == []
    assert [profile.name for profile in shipped if not profile.items] == []


def test_every_concept_is_a_stored_concept(shipped: List[UsageProfile], concepts: Set[str]) -> None:
    named = {item.concept for profile in shipped for item in profile.items}

    assert None not in named, "every shipped item names a concept"
    assert sorted(str(concept) for concept in named if concept not in concepts) == []


def test_every_unit_fits_its_concept(shipped: List[UsageProfile]) -> None:
    misfits = [
        f"{profile.name} / {item.label}: {item.unit.value}"
        for profile in shipped
        for item in profile.items
        if item.unit is not UNITS.get(str(item.concept), PriceUnit.HOUR)
    ]

    assert misfits == []


def test_the_hours_of_the_machines_running_all_month_are_whole_machines(shipped: List[UsageProfile]) -> None:
    partial = [
        f"{profile.name} / {item.label}: {item.quantity}"
        for profile in shipped
        for item in profile.items
        if item.unit is PriceUnit.HOUR and item.quantity % HOURS_A_MONTH and "burst" not in profile.name.casefold()
    ]

    assert partial == []


def test_the_choices_of_the_form_are_read(seeder: UsageProfileSeeder, shipped: List[UsageProfile]) -> None:
    systems = seeder.operating_systems()

    assert {"Linux", "Windows"} <= set(systems)
    assert "Compute Instance" in seeder.families()
    assert {item.os for profile in shipped for item in profile.items if item.os} <= set(systems)


def test_a_broken_file_gives_no_profile(tmp_path: Path) -> None:
    broken = tmp_path / "profiles.yaml"
    broken.write_text("profiles: [", encoding="utf-8")
    reader = UsageProfileSeeder(Storage(StorageSettings()), broken)

    assert reader.defaults() == []
    assert reader.operating_systems() == []
    assert UsageProfileSeeder(Storage(StorageSettings()), tmp_path / "missing.yaml").families() == []


def test_an_invalid_profile_is_left_out(tmp_path: Path) -> None:
    path = tmp_path / "profiles.yaml"
    path.write_text(
        "profiles:\n  - {name: Good, segment: sme}\n  - {name: Bad, segment: huge}\n  - just a text\n", encoding="utf-8"
    )

    assert [profile.name for profile in UsageProfileSeeder(Storage(StorageSettings()), path).defaults()] == ["Good"]
