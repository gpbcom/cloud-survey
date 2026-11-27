from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import List, Optional

# Third Party Imports.
from sqlalchemy import Table

# First Party Imports.
from models.pricing.assumptions.stored_assumption_set import StoredAssumptionSet
from storage.engine.database import Database
from storage.internals.names.name_key import NameKey
from storage.mappers.row_store import RowStore
from storage.repositories.base.repository_base import BaseRepository
from storage.tables.base import Base
from storage.tables.prices.assumptions.usage_assumptions_row import UsageAssumptionsRow


class UsageAssumptionsRepository(BaseRepository):
    """Create, read, update, delete and list the usage assumptions and billing rules the workloads are costed under.

    Attributes:
        table (Table): The `usage_assumptions` table.
        rows (RowStore[StoredAssumptionSet]): The single-row operations.

    Notes:
        - The set in force is the row `current`: shipped (`conf/prices/usage-assumptions.yaml`, origin `crawler`)
          until a person changes it (`edited`), then theirs until they restore the shipped one.
        - The prices and their assumptions live in the database only: no file holds a person's assumptions.
    """

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, logger)
        self.table: Table = Base.metadata.tables[UsageAssumptionsRow.__tablename__]
        self.rows = RowStore(database, self.table, StoredAssumptionSet, "usage assumption set", self.logger)
        self.logger.debug("Repository of the usage assumptions ready.")

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, value: StoredAssumptionSet) -> StoredAssumptionSet:
        """Insert a set of usage assumptions.

        Args:
            value (StoredAssumptionSet): The set.

        Returns:
            StoredAssumptionSet: The set, as stored.

        Raises:
            StorageWriteError: If a set has that name or it cannot be written.
        """
        self.logger.debug("Creating the usage assumption set %s.", value.name)
        created = await self.rows.create(value)
        self.logger.info(
            "Usage assumption set %s created: %d stages, %d billing rules.",
            value.name,
            len(value.stages),
            len(value.billing),
        )
        return created

    async def read(self, name: str) -> Optional[StoredAssumptionSet]:
        """Read a set of usage assumptions.

        Args:
            name (str): Its name.

        Returns:
            Optional[StoredAssumptionSet]: The set, `None` when there is none.

        Raises:
            StorageReadError: If it cannot be read, or does not validate.
        """
        self.logger.debug("Reading the usage assumption set %s.", name)
        found = await self.rows.read(NameKey(name=name))
        if found is None:
            self.logger.info("No usage assumption set %s stored yet.", name)
        return found

    async def update(self, value: StoredAssumptionSet) -> bool:
        """Replace a set of usage assumptions.

        Args:
            value (StoredAssumptionSet): The set.

        Returns:
            bool: Whether it existed.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        self.logger.debug("Updating the usage assumption set %s.", value.name)
        updated = await self.rows.update(value)
        if updated:
            self.logger.info("Usage assumption set %s updated (edited: %s).", value.name, value.edited)
        else:
            self.logger.warning("No usage assumption set %s to update.", value.name)
        return updated

    async def delete(self, name: str) -> bool:
        """Delete a set of usage assumptions.

        Args:
            name (str): Its name.

        Returns:
            bool: Whether there was one.

        Raises:
            StorageWriteError: If it cannot be removed.
        """
        self.logger.debug("Deleting the usage assumption set %s.", name)
        deleted = await self.rows.delete(NameKey(name=name))
        if not deleted:
            self.logger.warning("No usage assumption set %s to delete.", name)
        return deleted

    async def list(self, offset: int = 0, limit: Optional[int] = None) -> List[StoredAssumptionSet]:
        """List the sets of usage assumptions, by name.

        Args:
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[StoredAssumptionSet]: The sets.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the usage assumption sets from %d.", offset)
        listed = await self.rows.list(offset=offset, limit=limit)
        self.logger.debug("%d usage assumption sets listed.", len(listed))
        return listed
