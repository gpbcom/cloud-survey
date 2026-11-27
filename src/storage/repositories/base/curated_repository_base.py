from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import Optional, Sequence, Tuple, TypeVar, TypeVarTuple

# Third Party Imports.
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncConnection

# First Party Imports.
from models.curated.enums import CuratedFile
from storage.engine.database import Database
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.curated.curated_rows import CuratedRows
from storage.repositories.curated.curated_state_repository import CuratedStateRepository

# The model of a row of the curated table.
Model = TypeVar("Model", bound=BaseModel)
# The types of the fields naming a row (its primary key), in the order `read` and `delete` take them.
Key = TypeVarTuple("Key")


class CuratedRepository(TableRepository[Model, *Key]):
    """The base of the repositories of a curated table (data researched by hand, seeded from the bundle files).

    Attributes:
        files (Sequence[Tuple[str, CuratedFile]]): The bundle file of the rows, by the prefix of the value of their
            `file_column` (the only file under the prefix `""` when `file_column` is `None`).
        order (Sequence[str]): The columns the rows are listed by.
        file_column (Optional[str]): The column naming the bundle file of a row.
        state (CuratedStateRepository): The revisions of the bundle files, incremented by every write.
        rows (CuratedRows[Model]): The operations on the table, which keep the rows a person changed.

    Notes:
        - Every write increments the revision of the bundle file of its rows, so that the catalogues read from the
          database are read again (`CuratedRows`).
    """

    rows: CuratedRows[Model]

    def __init__(
        self,
        database: Database,
        state: CuratedStateRepository,
        table: str,
        model: type[Model],
        label: str,
        files: Sequence[Tuple[str, CuratedFile]],
        order: Sequence[str],
        file_column: Optional[str] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            state (CuratedStateRepository): The revisions of the bundle files, incremented by every write.
            table (str): The name of the table.
            model (type[Model]): The model of a row.
            label (str): What a row is.
            files (Sequence[Tuple[str, CuratedFile]]): The bundle file of the rows, by the prefix of their
                `file_column`.
            order (Sequence[str]): The columns the rows are listed by.
            file_column (Optional[str]): The column naming the bundle file of a row.
            logger (Optional[Logger]): The repository logger.
        """
        # Set before the parent builds the row store from them (`_store`).
        self.files = files
        self.order = order
        self.file_column = file_column
        self.state = state
        super().__init__(database, table, model, label, logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _store(self, model: type[Model]) -> CuratedRows[Model]:
        """Build the operations on the curated table.

        Args:
            model (type[Model]): The model of a row.

        Returns:
            CuratedRows[Model]: The operations.
        """
        return CuratedRows(
            self.database,
            self.table,
            model,
            self.label,
            self.files,
            self.order,
            self.state,
            file_column=self.file_column,
            logger=self.logger,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def upsert(
        self, values: Sequence[Model], replace_edited: bool = False, connection: Optional[AsyncConnection] = None
    ) -> Tuple[int, int]:
        """Write rows, replacing those of the same key, the ones a person changed kept unless asked.

        Args:
            values (Sequence[Model]): The rows.
            replace_edited (bool): Whether the rows a person changed are replaced too.
            connection (Optional[AsyncConnection]): A connection in a transaction to write on (a seed), whose
                caller records the revision.

        Returns:
            Tuple[int, int]: The rows written, then the rows kept because a person changed them.

        Raises:
            StorageWriteError: If the rows cannot be written.
        """
        return await self.rows.upsert(values, replace_edited, connection)
