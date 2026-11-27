from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Optional

# First Party Imports.
from analytics.pricing.file_loader import PricingFileLoader
from conf import USAGE_ASSUMPTIONS_PATH
from models.cloud.enums import PriceOrigin
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.assumptions.stored_assumption_set import StoredAssumptionSet
from storage.storage import Storage


class AssumptionsStore:
    """Read, save and restore the usage assumptions below the profiles (defaults, company stages, billing rules).

    Attributes:
        CURRENT (ClassVar[str]): The name of the set in force.
        storage (Storage): The open storage, where the assumptions live.
        shipped (Path): The assumptions shipped (`conf/prices/usage-assumptions.yaml`), seeding the database.
        files (PricingFileLoader): Reads the shipped file.
        logger (Logger): The store logger.

    Notes:
        - The assumptions live in the database only (`usage_assumptions`): the shipped file seeds it, and writes it
          again when it changes while nobody edited the set. A person's set is never overwritten until restored.
    """

    CURRENT: ClassVar[str] = "current"

    def __init__(
        self, storage: Storage, shipped: Path = USAGE_ASSUMPTIONS_PATH, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the store.

        Args:
            storage (Storage): The open storage.
            shipped (Path): The assumptions shipped.
            logger (Optional[Logger]): The store logger.
        """
        self.storage, self.shipped = storage, shipped
        self.logger = logger if logger else getLogger(__name__)
        self.files = PricingFileLoader()

    ############################
    # Internal Helpers Methods #
    ############################

    def _stored(self, assumptions: AssumptionSet, edited: bool) -> StoredAssumptionSet:
        """Make the stored form of a set.

        Args:
            assumptions (AssumptionSet): The set.
            edited (bool): Whether a person wrote it.

        Returns:
            StoredAssumptionSet: The set in force, with its origin.
        """
        return StoredAssumptionSet(
            name=self.CURRENT,
            defaults=assumptions.defaults,
            stages=assumptions.stages,
            billing=assumptions.billing,
            origin=PriceOrigin.USER if edited else PriceOrigin.CRAWLER,
            edited=edited,
        )

    async def _write(self, assumptions: AssumptionSet, edited: bool) -> None:
        """Write the set in force, created when the database has none.

        Args:
            assumptions (AssumptionSet): The set.
            edited (bool): Whether a person wrote it.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        stored = self._stored(assumptions, edited)
        if await self.storage.usage_assumptions.read(self.CURRENT) is None:
            await self.storage.usage_assumptions.create(stored)
        else:
            await self.storage.usage_assumptions.update(stored)

    ############################
    # Publicly Exposed Methods #
    ############################

    def defaults(self) -> AssumptionSet:
        """Read the shipped assumptions.

        Returns:
            AssumptionSet: The shipped assumptions.

        Raises:
            PricingFileError: If the shipped file cannot be read or is invalid.
        """
        return self.files.load(AssumptionSet, self.shipped)

    async def load(self) -> AssumptionSet:
        """Read the assumptions in force, the database seeded (or refreshed) from the shipped file first.

        Returns:
            AssumptionSet: The assumptions.

        Raises:
            PricingFileError: If the shipped file cannot be read or is invalid.
            StorageError: If the database cannot be read or written.
        """
        stored = await self.storage.usage_assumptions.read(self.CURRENT)
        if stored is not None and stored.edited:
            self.logger.debug("The usage assumptions a person edited are in force.")
            return stored.assumptions()
        shipped = self.defaults()
        if stored is None:
            self.logger.info("Seeding the usage assumptions from %s.", self.shipped.name)
            await self._write(shipped, False)
        elif stored.assumptions() != shipped:
            self.logger.info("The shipped usage assumptions changed: the database is updated.")
            await self._write(shipped, False)
        return shipped

    async def is_edited(self) -> bool:
        """Say whether a person's assumptions are in force.

        Returns:
            bool: Whether the set in force was edited.

        Raises:
            StorageReadError: If it cannot be read.
        """
        stored = await self.storage.usage_assumptions.read(self.CURRENT)
        return stored is not None and stored.edited

    async def save(self, assumptions: AssumptionSet) -> None:
        """Save a person's assumptions, in force from now on.

        Args:
            assumptions (AssumptionSet): The assumptions.

        Raises:
            StorageWriteError: If they cannot be written.
        """
        await self._write(assumptions, True)
        self.logger.info(
            "Usage assumptions saved: %d stages, %d billing rules.", len(assumptions.stages), len(assumptions.billing)
        )

    async def restore(self) -> bool:
        """Restore the shipped assumptions over a person's.

        Returns:
            bool: Whether a person's assumptions were in force.

        Raises:
            PricingFileError: If the shipped file cannot be read or is invalid.
            StorageError: If the database cannot be read or written.
        """
        edited = await self.is_edited()
        await self._write(self.defaults(), False)
        if edited:
            self.logger.info("The shipped usage assumptions are restored.")
        else:
            self.logger.debug("The shipped usage assumptions were already in force.")
        return edited
