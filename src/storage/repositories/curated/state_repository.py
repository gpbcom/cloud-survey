from __future__ import annotations

# Standard Library Imports.
from datetime import UTC, datetime
from logging import Logger
from typing import List, Optional

# Third Party Imports.
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection

# First Party Imports.
from models.curated.enums import CuratedFile
from models.curated.state.curated_state import CuratedState
from storage.engine.database import Database
from storage.exception import StorageWriteError
from storage.internals.revisions.revision_update import RevisionUpdate
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.curated.internals.states.seed_update import SeedUpdate
from storage.repositories.internals.datasets.dataset_key import DatasetKey
from storage.tables.curated.records.curated_state_row import CuratedStateRow


class CuratedStateRepository(TableRepository[CuratedState, CuratedFile]):
    """Read and write the state of each file of the curated bundle: its revision and its last seed.

    Notes:
        The catalogues read from the database are cached
        by revision: every write of a curated row increments the
        revision of its file (`bump`), so a reader reads again only what changed.
    """

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, CuratedStateRow.__tablename__, CuratedState, "curated state", logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, dataset: CuratedFile) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            dataset (CuratedFile): The bundle file.

        Returns:
            RowKey: The value of every primary key column.
        """
        return DatasetKey(dataset=dataset.value)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(self) -> List[CuratedState]:
        """List the state of every bundle file stored.

        Returns:
            List[CuratedState]: The states, by bundle file.

        Raises:
            StorageReadError: If the states cannot be read.
        """
        return await self.rows.list()

    async def bump(self, dataset: CuratedFile) -> None:
        """Increment the revision of a bundle file (its rows were written).

        Args:
            dataset (CuratedFile): The bundle file.

        Raises:
            StorageWriteError: If the state cannot be written.
        """
        table = self.table
        statement = upsert(table).values(dataset=dataset.value, revision=1)
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.dataset], set_=RevisionUpdate(revision=table.c.revision + 1)
        )
        await self._write(
            statement, "curated state", "The revision of the curated %s cannot be incremented", dataset.value
        )
        self.logger.debug("Revision of the curated %s incremented.", dataset.value)

    async def seeded(self, dataset: CuratedFile, seed_hash: str, connection: Optional[AsyncConnection] = None) -> None:
        """Record that a bundle file was applied, and increment its revision.

        Args:
            dataset (CuratedFile): The bundle file.
            seed_hash (str): The hash of the file applied.
            connection (Optional[AsyncConnection]): The connection of the seed, in its transaction (a connection of
                the pool otherwise).

        Raises:
            StorageWriteError: If the state cannot be written.
        """
        table = self.table
        now = datetime.now(UTC)
        statement = upsert(table).values(dataset=dataset.value, revision=1, seed_hash=seed_hash, seeded_at=now)
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.dataset],
            set_=SeedUpdate(revision=table.c.revision + 1, seed_hash=seed_hash, seeded_at=now),
        )
        try:
            if connection is not None:
                await connection.execute(statement)
            else:
                async with self.database.connect() as own, own.begin():
                    await own.execute(statement)
        except SQLAlchemyError as e:
            self.logger.error("The seed of the curated %s cannot be recorded: %s", dataset.value, e)
            raise StorageWriteError("curated state", str(e)) from e
        self.logger.info("Curated %s seeded (hash %s).", dataset.value, seed_hash[:12])
