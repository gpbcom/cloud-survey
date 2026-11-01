from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
import yaml
from pydantic import JsonValue, ValidationError

# First Party Imports.
from conf import PRICE_PROFILES_PATH
from models.cloud.enums import PriceOrigin
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.exception import StorageWriteError
from storage.storage import Storage


class UsageProfileSeeder:
    """Write the default usage profiles of the workload costing and read the choices of the profile form.

    Attributes:
        PROFILES (ClassVar[str]): The key of the profiles in the file.
        OPERATING_SYSTEMS (ClassVar[str]): The key of the operating systems and engines an item may require.
        FAMILIES (ClassVar[str]): The key of the price families an item may name.
        path (Path): The file of the default profiles.
        storage (Storage): The open storage.
        logger (Logger): The seeder logger.

    Notes:
        - The file is `conf/prices/usage-profiles.yaml`.
        - A default profile missing from the database is written, with the origin `crawler` (shipped).
        - A shipped profile nobody changed (not `edited`) is written again when the file changed it, its cached
          quotes cleared. A profile a person changed or wrote, or a shipped one a person deleted (until the
          defaults are restored), is never touched.
        - An invalid profile of the file is reported and left out.
    """

    PROFILES: ClassVar[str] = "profiles"
    OPERATING_SYSTEMS: ClassVar[str] = "operating_systems"
    FAMILIES: ClassVar[str] = "families"

    def __init__(self, storage: Storage, path: Path = PRICE_PROFILES_PATH, logger: Optional[Logger] = None) -> None:
        """Initialize the seeder.

        Args:
            storage (Storage): The open storage.
            path (Path): The file of the default profiles.
            logger (Optional[Logger]): The seeder logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.path = path
        self.logger.debug("Usage profile seeder of %s ready.", path)

    ############################
    # Internal Helpers Methods #
    ############################

    def _read(self) -> Dict[str, JsonValue]:
        """Read the file.

        Returns:
            Dict[str, JsonValue]: Its sections, none when it cannot be read.
        """
        try:
            with self.path.open(encoding="utf-8") as file:
                raw = yaml.safe_load(file) or {}
        except OSError as e:
            self.logger.error("The default usage profiles %s cannot be read: %s", self.path, e.strerror)
            return {}
        except yaml.YAMLError as e:
            self.logger.error("The default usage profiles %s are not valid YAML: %s", self.path, e)
            return {}
        if not isinstance(raw, dict):
            self.logger.warning("The default usage profiles %s are not a mapping: ignored.", self.path)
            return {}
        return raw

    def _names(self, key: str) -> List[str]:
        """Read a list of names of the file.

        Args:
            key (str): Its section.

        Returns:
            List[str]: The names, in the order of the file, none when the section is missing.
        """
        section = self._read().get(key)
        if not isinstance(section, list):
            self.logger.warning("The usage profiles file %s has no %s list.", self.path, key)
            return []
        names = [str(name).strip() for name in section if isinstance(name, str) and name.strip()]
        self.logger.debug("%d %s read.", len(names), key)
        return names

    ############################
    # Publicly Exposed Methods #
    ############################

    def defaults(self) -> List[UsageProfile]:
        """Read the default profiles.

        Returns:
            List[UsageProfile]: The valid profiles of the file, none when it cannot be read.
        """
        section = self._read().get(self.PROFILES)
        profiles: List[UsageProfile] = []
        for entry in section if isinstance(section, list) else []:
            if not isinstance(entry, dict):
                self.logger.warning("A default usage profile of %s is not a mapping, left out: %r", self.path, entry)
                continue
            try:
                profiles.append(UsageProfile.model_validate({**entry, "origin": PriceOrigin.CRAWLER.value}))
            except ValidationError as e:
                self.logger.warning("A default usage profile of %s is invalid, left out: %s", self.path, e)
        self.logger.info("%d default usage profiles read.", len(profiles))
        return profiles

    def operating_systems(self) -> List[str]:
        """Read the operating systems and engines an item may require (the choices of the profile form).

        Returns:
            List[str]: Their names, as the prices write them.
        """
        return self._names(self.OPERATING_SYSTEMS)

    def families(self) -> List[str]:
        """Read the price families an item may name instead of a concept (the choices of the profile form).

        Returns:
            List[str]: Their names, as the prices write them.
        """
        return self._names(self.FAMILIES)

    async def seed(self) -> int:
        """Write the default profiles missing, and those nobody changed when the file changed them.

        Returns:
            int: The profiles written.

        Raises:
            StorageError: If the profiles cannot be read or written.
        """
        removed = set(await self.storage.usage_profiles.removed())
        written = 0
        for profile in self.defaults():
            if profile.name in removed:
                self.logger.debug("The shipped usage profile %r was deleted by a person: not written.", profile.name)
                continue
            stored = await self.storage.usage_profiles.read(profile.name)
            if stored is None:
                try:
                    await self.storage.usage_profiles.create(profile)
                except StorageWriteError:
                    if await self.storage.usage_profiles.read(profile.name) is None:
                        self.logger.error("The default usage profile %r cannot be written.", profile.name)
                        raise
                    self.logger.warning("The usage profile %r was written meanwhile: kept.", profile.name)
                    continue
                written += 1
            elif stored.origin is not PriceOrigin.CRAWLER or stored.edited:
                self.logger.debug("The usage profile %r was written or changed by a person: kept.", profile.name)
            elif stored != profile:
                self.logger.info("The shipped usage profile %r changed in the file: written again.", profile.name)
                await self.storage.usage_profiles.update(profile)
                written += 1
        self.logger.info("%d default usage profiles written.", written)
        return written
