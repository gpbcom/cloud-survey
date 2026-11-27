from __future__ import annotations

# Standard Library Imports.
from datetime import datetime
from logging import Logger
from typing import ClassVar, Dict, Optional, Sequence, Set, Tuple, Union, cast

# Third Party Imports.
from pydantic import BaseModel, JsonValue
from sqlalchemy import ColumnElement, Table, func
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection

# First Party Imports.
from models.curated.enums import CuratedFile
from storage.engine.database import Database
from storage.exception import StorageWriteError
from storage.internals.rows.row_key import RowKey
from storage.mappers.row_store import RowStore, RowValue
from storage.repositories.curated.curated_state_repository import CuratedStateRepository

type CuratedValue = Union[JsonValue, datetime]
type CuratedColumn = Union[str, int, bool, datetime, JsonValue]


class CuratedRows[Model: BaseModel](RowStore[Model]):
    """The rows of one curated table, each row a model: a row store whose writes mark the bundle files changed.

    Attributes:
        CHUNK (ClassVar[int]): The rows written per statement.
        files (Dict[str, CuratedFile]): The bundle file of a row, by the prefix of the value of its `file_column`
            (the only file under `""` when `file_column` is `None`).
        file_column (Optional[str]): The column naming the bundle file of a row (the records of two files).
        state (CuratedStateRepository): The revisions of the bundle files, incremented by every write.

    Notes:
        - A row a person changed (`edited`) is never overwritten by an upsert (a reseed), unless asked.
        - Every write increments the revision of the bundle file of its rows, so that the catalogues read from the
          database are read again.
        - The rows are listed by their `order` columns (their position last).
    """

    CHUNK: ClassVar[int] = 1000

    def __init__(
        self,
        database: Database,
        table: Table,
        model: type[Model],
        label: str,
        files: Sequence[Tuple[str, CuratedFile]],
        order: Sequence[str],
        state: CuratedStateRepository,
        file_column: Optional[str] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the rows.

        Args:
            database (Database): The open database.
            table (Table): The table.
            model (type[Model]): The model of a row.
            label (str): What a row is.
            files (Sequence[Tuple[str, CuratedFile]]): The prefixes of the values of its `file_column`, each with the
                bundle file of its rows (the only file under the prefix `""` when `file_column` is `None`).
            order (Sequence[str]): The columns the rows are listed by.
            state (CuratedStateRepository): The revisions of the bundle files.
            file_column (Optional[str]): The column naming the bundle file of a row.
            logger (Optional[Logger]): The rows logger.
        """
        super().__init__(database, table, model, label, logger, order)
        self.files: Dict[str, CuratedFile] = dict(files)
        self.file_column = file_column
        self.state = state
        self.logger.debug("Curated rows of %s ready.", table.name)

    ############################
    # Internal Helpers Methods #
    ############################

    def _file_of(self, raw: Optional[RowValue]) -> CuratedFile:
        """Get the bundle file of a row from the value of its file column.

        Args:
            raw (Optional[RowValue]): The value of the row's `file_column`, `None` for a table of one file.

        Returns:
            CuratedFile: Its bundle file.
        """
        if self.file_column is None or raw is None:
            return self.files[""]
        text = str(raw)
        return next(file for prefix, file in self.files.items() if prefix and text.startswith(prefix))

    async def _bump(self, raws: Sequence[Optional[RowValue]]) -> None:
        """Increment the revision of the bundle files of some rows.

        Args:
            raws (Sequence[Optional[RowValue]]): The values of the file column of the rows written.

        Raises:
            StorageWriteError: If a revision cannot be written.
        """
        files: Set[CuratedFile] = {self._file_of(raw) for raw in raws}
        for file in sorted(files):
            await self.state.bump(file)

    def _raw(self, value: Model) -> Optional[RowValue]:
        """Get the value of the file column of a row.

        Args:
            value (Model): The row.

        Returns:
            Optional[RowValue]: The value, `None` for a table of one file.
        """
        if self.file_column is None:
            return None
        raw = value.model_dump()[self.file_column]
        return str(raw) if raw is not None else None

    def _upserted(self, value: Model) -> Dict[str, CuratedValue]:
        """Write a model as a row of an upsert: its fields that are columns, every row with the same columns.

        Args:
            value (Model): The model.

        Returns:
            Dict[str, CuratedValue]: The row.
        """
        dumped = value.model_dump()
        return {name: item for name, item in dumped.items() if name in self.table.columns}

    async def _write(self, connection: AsyncConnection, values: Sequence[Model], replace_edited: bool) -> int:
        """Upsert rows on a connection, the rows a person changed kept unless asked.

        Args:
            connection (AsyncConnection): The connection, in a transaction.
            values (Sequence[Model]): The rows.
            replace_edited (bool): Whether the rows a person changed are replaced too.

        Returns:
            int: The rows written.
        """
        rows = [self._upserted(value) for value in values]
        written = 0
        for start in range(0, len(rows), self.CHUNK):
            inserted = upsert(self.table).values(rows[start : start + self.CHUNK])
            excluded = inserted.excluded
            updated: Dict[str, ColumnElement[CuratedColumn]] = {
                name: excluded[name] for name in rows[0] if name not in self.keys and name != "updated_at"
            }
            updated["updated_at"] = cast(ColumnElement[CuratedColumn], func.now())
            statement = inserted.on_conflict_do_update(
                index_elements=[self.table.c[name] for name in self.keys],
                set_=updated,
                where=None if replace_edited else ~self.table.c.edited,
            ).returning(self.table.c[self.keys[0]])
            written += len((await connection.execute(statement)).all())
        return written

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, value: Model, extra: Optional[RowKey] = None) -> Model:
        """Insert a row, marking its bundle file changed.

        Args:
            value (Model): The row.
            extra (Optional[RowKey]): The columns the model lacks.

        Returns:
            Model: The row, as stored.

        Raises:
            StorageWriteError: If the row exists or cannot be written.
        """
        created = await super().create(value, extra)
        await self._bump([self._raw(value)])
        return created

    async def update(self, value: Model, extra: Optional[RowKey] = None) -> bool:
        """Replace a row (that of the same primary key), marking its bundle file changed.

        Args:
            value (Model): The row.
            extra (Optional[RowKey]): The columns the model lacks.

        Returns:
            bool: Whether the row existed (none is created otherwise).

        Raises:
            StorageWriteError: If the row cannot be written.
        """
        found = await super().update(value, extra)
        if found:
            await self._bump([self._raw(value)])
        return found

    async def delete(self, key: RowKey) -> bool:
        """Remove a row, marking its bundle file changed.

        Args:
            key (RowKey): Its primary key.

        Returns:
            bool: Whether there was a row.

        Raises:
            StorageWriteError: If the row cannot be removed.
        """
        found = await super().delete(key)
        if found:
            raw = key.get(self.file_column) if self.file_column else None
            await self._bump([str(raw) if raw is not None else None])
        return found

    async def upsert(
        self, values: Sequence[Model], replace_edited: bool = False, connection: Optional[AsyncConnection] = None
    ) -> Tuple[int, int]:
        """Write rows, replacing those of the same key, the rows a person changed kept unless asked.

        Args:
            values (Sequence[Model]): The rows.
            replace_edited (bool): Whether the rows a person changed are replaced too.
            connection (Optional[AsyncConnection]): A connection in a transaction to write on (a seed), whose
                caller records the revision. A connection of the pool otherwise, the revision incremented here.

        Returns:
            Tuple[int, int]: The rows written, then the rows kept because a person changed them.

        Raises:
            StorageWriteError: If the rows cannot be written.
        """
        if not values:
            return 0, 0
        try:
            if connection is not None:
                written = await self._write(connection, values, replace_edited)
            else:
                async with self.database.connect() as own, own.begin():
                    written = await self._write(own, values, replace_edited)
        except SQLAlchemyError as e:
            self.logger.error("The %s rows cannot be written: %s", self.label, e)
            raise StorageWriteError(self.label, str(e)) from e
        if connection is None:
            await self._bump([self._raw(value) for value in values])
        kept = len(values) - written
        if kept:
            self.logger.warning("%d %s rows changed by a person were kept.", kept, self.label)
        self.logger.info("%d %s rows written.", written, self.label)
        return written, kept
