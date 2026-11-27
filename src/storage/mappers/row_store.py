from __future__ import annotations

# Standard Library Imports.
from datetime import date, datetime
from enum import Enum
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Union

# Third Party Imports.
from pydantic import BaseModel, JsonValue, ValidationError
from sqlalchemy import ColumnElement, RowMapping, Table, delete, insert, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.internals.rows.row_filter import RowFilter
from storage.internals.rows.row_key import RowKey

type RowValue = Optional[Union[str, int, float, bool, date, datetime]]
type RowData = Dict[str, Union[JsonValue, date, datetime]]


class RowStore[Model: BaseModel]:
    """Create, read, update, delete and list the rows of one table, each row a model.

    Attributes:
        database (Database): The open database.
        table (Table): The table.
        model (type[Model]): The model of a row (its fields named as the table's columns).
        label (str): What a row is, in the logs and the errors, e.g. `company financial line`.
        keys (List[str]): The primary key columns of the table.
        order (List[str]): The columns the rows are listed by (the primary key by default).
        logger (Logger): The store logger.

    Notes:
        - A row is the model's fields that are columns of the table (the columns the model lacks, or leaves empty,
          keep their server default, e.g. the time a row was written). A row is read back into the model from the
          columns it has.
        - A row is found by its primary key: every primary key column must be given, no other. A key the database
          generates (an identity) is left empty by `create` and read back from the inserted row.
        - The keys, the extra columns and the filters are TypedDicts of the repositories (`RowKey`, `RowFilter`):
          their values reach the statements as they are.
        - `create` refuses a row whose key exists (a duplicate), `update` changes the row of the model's key and
          tells whether there was one, `delete` tells whether a row was removed.
    """

    def __init__(
        self,
        database: Database,
        table: Table,
        model: type[Model],
        label: str,
        logger: Optional[Logger] = None,
        order: Optional[Sequence[str]] = None,
    ) -> None:
        """Initialize the store.

        Args:
            database (Database): The open database.
            table (Table): The table.
            model (type[Model]): The model of a row.
            label (str): What a row is.
            logger (Optional[Logger]): The store logger.
            order (Optional[Sequence[str]]): The columns the rows are listed by, the primary key by default.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.table = table
        self.model = model
        self.label = label
        self.keys: List[str] = [column.name for column in table.primary_key.columns]
        self.order: List[str] = list(order) if order else list(self.keys)
        self.logger.debug("Row store of the %s rows ready (key %s).", table.name, ", ".join(self.keys))

    ############################
    # Internal Helpers Methods #
    ############################

    def _generated(self, name: str) -> bool:
        """Tell whether the database fills a column left empty (a server default or an identity).

        Args:
            name (str): The column.

        Returns:
            bool: Whether the column has a server default or is an identity.
        """
        column = self.table.c[name]
        return column.server_default is not None or column.identity is not None

    def _row(self, value: Model) -> RowData:
        """Write a model as a row: its fields that are columns, the enumerations as their values.

        Args:
            value (Model): The model.

        Returns:
            RowData: The row.
        """
        dumped = value.model_dump(mode="python")
        row: RowData = {
            name: (field.value if isinstance(field, Enum) else field)
            for name, field in dumped.items()
            if name in self.table.columns and (field is not None or not self._generated(name))
        }
        return row

    def _model(self, row: RowMapping) -> Model:
        """Read a row back into its model.

        Args:
            row (RowMapping): The row.

        Returns:
            Model: The model.

        Raises:
            StorageReadError: If the row does not validate as the model.
        """
        try:
            return self.model.model_validate({name: row[name] for name in self.model.model_fields if name in row})
        except ValidationError as e:
            self.logger.error("A stored %s does not validate: %s", self.label, e.errors()[0]["msg"])
            raise StorageReadError(self.label, str(e)) from e

    def _where(self, key: RowKey) -> List[ColumnElement[bool]]:
        """Build the condition of a primary key.

        Args:
            key (RowKey): The value of every primary key column.

        Returns:
            List[ColumnElement[bool]]: The equality of each key column.

        Raises:
            StorageReadError: If the key names other columns than the primary key, or misses one.
        """
        if set(key) != set(self.keys):
            self.logger.error("A %s key must name %s, not %s.", self.label, self.keys, sorted(key))
            raise StorageReadError(self.label, f"the key must name {self.keys}, not {sorted(key)}")
        return [self.table.c[name] == value for name, value in key.items()]

    def _key_where(self, row: RowData, extra: Optional[RowKey]) -> List[ColumnElement[bool]]:
        """Build the condition of the primary key of a row.

        Args:
            row (RowData): The row.
            extra (Optional[RowKey]): The columns the model lacks, which may hold key columns.

        Returns:
            List[ColumnElement[bool]]: The equality of each key column.

        Raises:
            StorageWriteError: If neither the row nor the extra columns hold a key column.
        """
        given = extra or RowKey()
        missing = [name for name in self.keys if name not in row and name not in given]
        if missing:
            self.logger.error("A %s lacks its key columns %s.", self.label, missing)
            raise StorageWriteError(self.label, f"the key columns {missing} are missing")
        return [self.table.c[name] == (row[name] if name in row else given.get(name)) for name in self.keys]

    async def _read(self, conditions: List[ColumnElement[bool]], shown: str) -> Optional[Model]:
        """Read the row matching key conditions.

        Args:
            conditions (List[ColumnElement[bool]]): The equality of each key column.
            shown (str): The key, as logged.

        Returns:
            Optional[Model]: The row, `None` when there is none.

        Raises:
            StorageReadError: If the row cannot be read.
        """
        statement = select(self.table).where(*conditions)
        try:
            async with self.database.connect() as connection:
                row = (await connection.execute(statement)).mappings().first()
        except SQLAlchemyError as e:
            self.logger.error("The %s %s cannot be read: %s", self.label, shown, e)
            raise StorageReadError(self.label, str(e)) from e
        if row is None:
            self.logger.debug("No %s for %s.", self.label, shown)
            return None
        return self._model(row)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def read(self, key: RowKey) -> Optional[Model]:
        """Read a row by its primary key.

        Args:
            key (RowKey): The value of every primary key column.

        Returns:
            Optional[Model]: The row, `None` when there is none.

        Raises:
            StorageReadError: If the key is malformed or the row cannot be read.
        """
        return await self._read(self._where(key), str(dict(key)))

    async def create(self, value: Model, extra: Optional[RowKey] = None) -> Model:
        """Insert a row.

        Args:
            value (Model): The row (its generated key columns left empty).
            extra (Optional[RowKey]): The columns the model lacks.

        Returns:
            Model: The row, as stored (with its generated key).

        Raises:
            StorageWriteError: If a row has the same key (or the row breaks another constraint), or cannot be written.
        """
        row = self._row(value)
        given = extra or RowKey()
        missing = [name for name in self.keys if name not in row and name not in given and not self._generated(name)]
        if missing:
            self.logger.error("A %s lacks its key columns %s.", self.label, missing)
            raise StorageWriteError(self.label, f"the key columns {missing} are missing")
        inserting = insert(self.table).values(row)
        if extra:
            inserting = inserting.values(extra)
        statement = inserting.returning(*(self.table.c[name] for name in self.keys))
        try:
            async with self.database.connect() as connection, connection.begin():
                inserted = (await connection.execute(statement)).mappings().one()
        except IntegrityError as e:
            shown = {name: row[name] if name in row else given.get(name) for name in self.keys}
            self.logger.error("The %s %s breaks a constraint (a duplicate key?): not created.", self.label, shown)
            raise StorageWriteError(self.label, f"the row {shown} breaks a constraint: {e.orig}") from e
        except SQLAlchemyError as e:
            self.logger.error("The %s cannot be created: %s", self.label, e)
            raise StorageWriteError(self.label, str(e)) from e
        key = {name: inserted[name] for name in self.keys}
        self.logger.info("%s %s created.", self.label.capitalize(), key)
        return await self._read([self.table.c[name] == inserted[name] for name in self.keys], str(key)) or value

    async def update(self, value: Model, extra: Optional[RowKey] = None) -> bool:
        """Replace the row of the model's key by the model.

        Args:
            value (Model): The row, its key naming the row replaced.
            extra (Optional[RowKey]): The columns the model lacks.

        Returns:
            bool: Whether a row had that key (none is created otherwise).

        Raises:
            StorageWriteError: If the row cannot be written.
        """
        row = self._row(value)
        given = extra or RowKey()
        conditions = self._key_where(row, extra)
        key = {name: row[name] if name in row else given.get(name) for name in self.keys}
        changes = {name: field for name, field in row.items() if name not in self.keys}
        statement = update(self.table).where(*conditions).values(changes)
        if extra:
            statement = statement.values(extra)
        try:
            async with self.database.connect() as connection, connection.begin():
                result = await connection.execute(statement)
        except SQLAlchemyError as e:
            self.logger.error("The %s %s cannot be updated: %s", self.label, key, e)
            raise StorageWriteError(self.label, str(e)) from e
        found = bool(result.rowcount)
        if found:
            self.logger.info("%s %s updated.", self.label.capitalize(), key)
        else:
            self.logger.warning("No %s for %s: nothing updated.", self.label, key)
        return found

    async def delete(self, key: RowKey) -> bool:
        """Delete a row by its primary key.

        Args:
            key (RowKey): The value of every primary key column.

        Returns:
            bool: Whether a row was deleted.

        Raises:
            StorageReadError: If the key is malformed.
            StorageWriteError: If the row cannot be deleted.
        """
        statement = delete(self.table).where(*self._where(key))
        try:
            async with self.database.connect() as connection, connection.begin():
                result = await connection.execute(statement)
        except SQLAlchemyError as e:
            self.logger.error("The %s %s cannot be deleted: %s", self.label, dict(key), e)
            raise StorageWriteError(self.label, str(e)) from e
        found = bool(result.rowcount)
        if found:
            self.logger.info("%s %s deleted.", self.label.capitalize(), dict(key))
        else:
            self.logger.debug("No %s for %s: nothing deleted.", self.label, dict(key))
        return found

    async def list(
        self,
        filters: Optional[RowFilter] = None,
        offset: int = 0,
        limit: Optional[int] = None,
    ) -> List[Model]:
        """List rows, in their order (`order`, the primary key by default).

        Args:
            filters (Optional[RowFilter]): For each column, the list of the values kept (a column given no value
                keeps every row).
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[Model]: The rows.

        Raises:
            StorageReadError: If a filter names an unknown column, gives no list, or the rows cannot be read.
        """
        statement = select(self.table).order_by(*(self.table.c[name] for name in self.order)).offset(offset)
        for name, values in (filters or RowFilter()).items():
            if name not in self.table.columns:
                self.logger.error("The %s rows have no column %r to filter on.", self.label, name)
                raise StorageReadError(self.label, f"no column {name!r}")
            if not isinstance(values, list):
                self.logger.error("The %s filter of %r is not a list of values.", self.label, name)
                raise StorageReadError(self.label, f"the filter of {name!r} is not a list")
            if values:
                statement = statement.where(self.table.c[name].in_(values))
        if limit is not None:
            statement = statement.limit(limit)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(statement)).mappings().all()
        except SQLAlchemyError as e:
            self.logger.error("The %s rows cannot be listed: %s", self.label, e)
            raise StorageReadError(self.label, str(e)) from e
        models = [self._model(row) for row in rows]
        self.logger.debug("%d %s rows listed.", len(models), self.label)
        return models
