from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Callable, ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import QObject, pyqtSignal

# First Party Imports.
from analytics.prices.costing.usage_profile_seeder import UsageProfileSeeder
from conf import PRICE_PROFILES_PATH
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.enums import CompanySegment, PriceOrigin
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.exception import StorageError
from storage.storage import Storage


class ProfileCatalog(QObject):
    """The stored usage profiles, read on the storage thread and shared by the widgets which offer or change them.

    Attributes:
        SEGMENTS (ClassVar[Dict[CompanySegment, str]]): The title of each segment, in the order they are offered.
        OTHER (ClassVar[str]): The title of the profiles of no segment.
        changed (pyqtSignal): Emitted once the profiles were read again (at start-up, after every change).
        written (pyqtSignal): Emitted with what was written, once a change is saved (for a status line).
        failed (pyqtSignal): Emitted with why the profiles cannot be read or written.
        loop (StorageLoop): The storage thread of the GUI.
        path (Path): The file of the shipped profiles and of the choices of the profile form.
        profiles (List[UsageProfile]): The profiles listed, by name.
        concepts (List[str]): The service concept names an item may price.
        operating_systems (List[str]): The operating systems and engines an item may require.
        families (List[str]): The price families an item may name.
        loaded (bool): Whether the profiles were read once.
        logger (Logger): The catalog logger.

    Notes:
        - At start-up the main window calls `seed`: the shipped profiles of `conf/prices/usage-profiles.yaml` are
          written or updated (`UsageProfileSeeder`), then every profile is read.
        - A widget offering the profiles connects `changed` and reads `profiles` in its slot, e.g.
          `window.profile_catalog.changed.connect(self.refresh_profiles)`. A widget changing a profile through
          another path calls `reload` afterwards, so that every other widget follows.
    """

    SEGMENTS: ClassVar[Dict[CompanySegment, str]] = {
        CompanySegment.STARTUP: "Startups",
        CompanySegment.SCALE_UP: "Scale-ups",
        CompanySegment.SME: "Small and medium businesses",
        CompanySegment.MID_MARKET: "Mid-market companies",
        CompanySegment.LARGE_ENTERPRISE: "Large enterprises",
        CompanySegment.PUBLIC_SECTOR: "Public sector",
    }
    OTHER: ClassVar[str] = "Other"

    changed = pyqtSignal()
    written = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, loop: StorageLoop, path: Path = PRICE_PROFILES_PATH, logger: Optional[Logger] = None) -> None:
        """Build the catalog, empty until `seed` or `reload`.

        Args:
            loop (StorageLoop): The storage thread of the GUI.
            path (Path): The file of the shipped profiles and of the choices of the profile form.
            logger (Optional[Logger]): The catalog logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.loop = loop
        self.path = path
        self.profiles: List[UsageProfile] = []
        self.concepts: List[str] = []
        seeder = UsageProfileSeeder(loop.storage, path, self.logger)
        self.operating_systems: List[str] = seeder.operating_systems()
        self.families: List[str] = seeder.families()
        self.loaded = False
        self.logger.debug("Usage profile catalog ready on %s.", path)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _load_job(self, storage: Storage, seeding: bool) -> Tuple[List[UsageProfile], List[str]]:
        """Write the shipped profiles when asked, then read the profiles and the concept names (storage thread).

        Args:
            storage (Storage): The open storage.
            seeding (bool): Whether the shipped profiles are written first.

        Returns:
            Tuple[List[UsageProfile], List[str]]: The profiles and the concept names.

        Raises:
            StorageError: If they cannot be read or written.
        """
        if seeding:
            seeded = await UsageProfileSeeder(storage, self.path, self.logger).seed()
            self.logger.info("%d shipped usage profiles written at start-up.", seeded)
        return await storage.usage_profiles.list(), await storage.usage_profiles.concept_names()

    def _on_loaded(self, loaded: Tuple[List[UsageProfile], List[str]]) -> None:
        """Keep the profiles read and tell the widgets (GUI thread).

        Args:
            loaded (Tuple[List[UsageProfile], List[str]]): The profiles and the concept names.
        """
        self.profiles, self.concepts = loaded
        self.loaded = True
        self.logger.debug("%d usage profiles and %d concepts read.", len(self.profiles), len(self.concepts))
        self.changed.emit()

    def _on_error(self, error: StorageError) -> None:
        """Report a read or a write which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        self.logger.warning("The usage profiles cannot be read or written: %s", error)
        self.failed.emit(f"Usage profiles unavailable: {error}")

    async def _save_job(self, storage: Storage, profile: UsageProfile, former: Optional[str]) -> str:
        """Write a profile typed in the form: created, changed, or renamed (storage thread).

        Args:
            storage (Storage): The open storage.
            profile (UsageProfile): The profile.
            former (Optional[str]): The name of the profile changed, `None` for a new one.

        Returns:
            str: What was written, for a status line.

        Raises:
            StorageError: If it cannot be written (a new name already taken).
        """
        if former == profile.name and await storage.usage_profiles.update(profile):
            return f"Usage profile changed: {profile.name}."
        await storage.usage_profiles.create(profile)
        if former is None or former == profile.name:
            return f"Usage profile created: {profile.name}."
        self.logger.info("The usage profile %r is renamed %r.", former, profile.name)
        await storage.usage_profiles.delete(former)
        return f"Usage profile {former} renamed {profile.name}."

    async def _remove_job(self, storage: Storage, name: str) -> str:
        """Delete a profile (storage thread).

        Args:
            storage (Storage): The open storage.
            name (str): Its name.

        Returns:
            str: What was done, for a status line.

        Raises:
            StorageError: If it cannot be deleted.
        """
        if await storage.usage_profiles.delete(name):
            return f"Usage profile deleted: {name}."
        self.logger.warning("The usage profile %s was already gone.", name)
        return f"Usage profile already gone: {name}."

    async def _restore_job(self, storage: Storage) -> str:
        """Bring the shipped profiles back as the file writes them (storage thread).

        Args:
            storage (Storage): The open storage.

        Returns:
            str: What was done, for a status line.

        Raises:
            StorageError: If they cannot be written.
        """
        restored = await storage.usage_profiles.restore_defaults()
        written = await UsageProfileSeeder(storage, self.path, self.logger).seed()
        self.logger.info("%d shipped usage profiles restored, %d written from the file.", restored, written)
        return f"Default usage profiles restored ({restored} brought back or reset, {written} written)."

    def _read(self, seeding: bool) -> None:
        """Read the profiles on the storage thread, the shipped ones written first when asked.

        Args:
            seeding (bool): Whether the shipped profiles are written first.
        """
        self.loop.submit(lambda storage: self._load_job(storage, seeding), self._on_loaded, self._on_error)

    def _on_written(self, message: str) -> None:
        """Report a change, then read the profiles again (GUI thread).

        Args:
            message (str): What was written.
        """
        self.logger.info("%s", message)
        self.written.emit(message)
        self._read(False)

    def _on_saved(self, message: str, on_done: Callable[[str], None]) -> None:
        """Report a profile saved from the form, then hand the outcome to the form (GUI thread).

        Args:
            message (str): What was written.
            on_done (Callable[[str], None]): The callback of the form.
        """
        self._on_written(message)
        on_done(message)

    ############################
    # Publicly Exposed Methods #
    ############################

    def seed(self) -> None:
        """Write the shipped profiles missing or outdated, then read every profile (at start-up)."""
        self.logger.debug("Writing the shipped usage profiles, then reading every profile.")
        self._read(True)

    def reload(self) -> None:
        """Read the profiles again (after a change made elsewhere)."""
        self.logger.debug("Reading the usage profiles again.")
        self._read(False)

    def find(self, name: str) -> Optional[UsageProfile]:
        """Get a profile read.

        Args:
            name (str): Its name.

        Returns:
            Optional[UsageProfile]: The profile, `None` when none has that name.
        """
        return next((profile for profile in self.profiles if profile.name == name), None)

    def by_segment(self) -> List[Tuple[str, List[UsageProfile]]]:
        """Group the profiles by segment, in the order of `SEGMENTS`, those of no segment last.

        Returns:
            List[Tuple[str, List[UsageProfile]]]: The title of each segment holding profiles, and its profiles.
        """
        groups = [
            (title, [profile for profile in self.profiles if profile.segment is segment])
            for segment, title in self.SEGMENTS.items()
        ]
        groups.append((self.OTHER, [profile for profile in self.profiles if profile.segment is None]))
        return [(title, profiles) for title, profiles in groups if profiles]

    def is_shipped(self, profile: UsageProfile) -> bool:
        """Tell whether a profile is one of `conf/prices/usage-profiles.yaml` (deleted, it can be restored).

        Args:
            profile (UsageProfile): The profile.

        Returns:
            bool: Whether its origin is `crawler`.
        """
        return profile.origin is PriceOrigin.CRAWLER

    def save(
        self,
        profile: UsageProfile,
        former: Optional[str],
        on_done: Callable[[str], None],
        on_error: Callable[[StorageError], None],
    ) -> None:
        """Write a profile typed in the form, then read the profiles again.

        Args:
            profile (UsageProfile): The profile.
            former (Optional[str]): The name of the profile changed, `None` for a new one (a new name renames it).
            on_done (Callable[[str], None]): Called with what was written, in the GUI thread.
            on_error (Callable[[StorageError], None]): Called with why it was not, in the GUI thread.
        """
        self.logger.debug("Saving the usage profile %s (formerly %s).", profile.name, former)
        self.loop.submit(
            lambda storage: self._save_job(storage, profile, former),
            lambda message: self._on_saved(message, on_done),
            on_error,
        )

    def remove(self, name: str) -> None:
        """Delete a profile, then read the profiles again.

        Args:
            name (str): Its name.
        """
        self.logger.debug("Deleting the usage profile %s.", name)
        self.loop.submit(lambda storage: self._remove_job(storage, name), self._on_written, self._on_error)

    def restore(self) -> None:
        """Bring the shipped profiles back (deleted or changed), then read the profiles again."""
        self.logger.debug("Restoring the shipped usage profiles.")
        self.loop.submit(self._restore_job, self._on_written, self._on_error)
