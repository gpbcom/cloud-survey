from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import List, Optional

# Third Party Imports.
from sqlalchemy import Table

# First Party Imports.
from models.pricing.credibility.cost_reference import CostReference
from storage.engine.database import Database
from storage.mappers.row_store import RowStore
from storage.repositories.base.repository_base import BaseRepository
from storage.repositories.prices.profiles.internals.quotes.profile_filter import ProfileFilter
from storage.repositories.prices.profiles.internals.references.reference_key import ReferenceKey
from storage.tables.base import Base
from storage.tables.prices.references.cost_reference_row import CostReferenceRow


class CostReferenceRepository(BaseRepository):
    """Create, read, update, delete and list the reference costs of the use cases.

    Attributes:
        table (Table): The `cost_references` table.
        rows (RowStore[CostReference]): The single-row operations.

    Notes:
        The reference costs (recomputed from the providers' official price lists, or published estimates) live in
        the database only: the simulator's results are checked against them (`SimulatorCredibility`).
    """

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, logger)
        self.table: Table = Base.metadata.tables[CostReferenceRow.__tablename__]
        self.rows = RowStore(
            database, self.table, CostReference, "cost reference", self.logger, order=["profile", "provider", "region"]
        )
        self.logger.debug("Repository of the cost references ready.")

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, value: CostReference) -> CostReference:
        """Insert a reference cost.

        Args:
            value (CostReference): The reference.

        Returns:
            CostReference: The reference, as stored.

        Raises:
            StorageWriteError: If a reference has that key or it cannot be written.
        """
        self.logger.debug("Creating the cost reference %s.", value.reference_key)
        return await self.rows.create(value)

    async def read(self, reference_key: str) -> Optional[CostReference]:
        """Read a reference cost.

        Args:
            reference_key (str): Its identifier.

        Returns:
            Optional[CostReference]: The reference, `None` when there is none.

        Raises:
            StorageReadError: If it cannot be read, or does not validate.
        """
        found = await self.rows.read(ReferenceKey(reference_key=reference_key))
        if found is None:
            self.logger.debug("No cost reference %s.", reference_key)
        return found

    async def update(self, value: CostReference) -> bool:
        """Replace a reference cost.

        Args:
            value (CostReference): The reference.

        Returns:
            bool: Whether it existed.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        updated = await self.rows.update(value)
        if not updated:
            self.logger.warning("No cost reference %s to update.", value.reference_key)
        return updated

    async def delete(self, reference_key: str) -> bool:
        """Delete a reference cost.

        Args:
            reference_key (str): Its identifier.

        Returns:
            bool: Whether there was one.

        Raises:
            StorageWriteError: If it cannot be removed.
        """
        deleted = await self.rows.delete(ReferenceKey(reference_key=reference_key))
        if not deleted:
            self.logger.warning("No cost reference %s to delete.", reference_key)
        return deleted

    async def list(
        self, profiles: Optional[List[str]] = None, offset: int = 0, limit: Optional[int] = None
    ) -> List[CostReference]:
        """List the reference costs, by use case, provider and region.

        Args:
            profiles (Optional[List[str]]): The only use cases listed, every one when `None`.
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[CostReference]: The references.

        Raises:
            StorageReadError: If they cannot be read.
        """
        filters = ProfileFilter(profile=profiles) if profiles is not None else None
        listed = await self.rows.list(filters, offset, limit)
        self.logger.debug("%d cost references listed.", len(listed))
        return listed
