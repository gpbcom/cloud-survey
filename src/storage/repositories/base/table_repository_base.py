from __future__ import annotations

# Standard Library Imports.
from abc import ABC, abstractmethod
from logging import Logger
from typing import Generic, Optional, TypeVar, TypeVarTuple

# Third Party Imports.
from pydantic import BaseModel
from sqlalchemy import Table

# First Party Imports.
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.mappers.row_store import RowStore
from storage.repositories.base.repository_base import BaseRepository
from storage.tables.base import Base

# The model of a row of the table.
Model = TypeVar("Model", bound=BaseModel)
# The types of the fields naming a row (its primary key), in the order `read` and `delete` take them.
Key = TypeVarTuple("Key")


class TableRepository(BaseRepository, ABC, Generic[Model, *Key]):  # noqa: UP046 (explicit TypeVar and TypeVarTuple)
    """The base of the repositories of one table, each row a model: create, read, update and delete a row.

    Attributes:
        table (Table): The table.
        label (str): What a row is, in the logs and the errors, e.g. `exchange rate`.
        rows (RowStore[Model]): The single-row operations on the table.

    Notes:
        - A repository names its model and its key fields as the type arguments, e.g.
          `TableRepository[FxRate, str, date]` for the rates read by currency and day, and builds the primary key
          from them in `_key`.
        - The row store logs and raises: a duplicate `create` raises a `StorageWriteError`, `update` and `delete`
          tell whether there was a row.
    """

    def __init__(
        self, database: Database, table: str, model: type[Model], label: str, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            table (str): The name of the table.
            model (type[Model]): The model of a row (its fields named as the table's columns).
            label (str): What a row is.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database)
        self.table: Table = Base.metadata.tables[table]
        self.label = label
        self.rows = self._store(model)
        self.logger.debug("Repository of the %s rows ready.", label)

    ############################
    # Internal Helpers Methods #
    ############################

    def _store(self, model: type[Model]) -> RowStore[Model]:
        """Build the single-row operations on the table.

        Args:
            model (type[Model]): The model of a row.

        Returns:
            RowStore[Model]: The operations.
        """
        return RowStore(self.database, self.table, model, self.label, self.logger)

    @abstractmethod
    def _key(self, *key: *Key) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            *key (*Key): The key fields.

        Returns:
            RowKey: The value of every primary key column.
        """

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, value: Model) -> Model:
        """Insert one row.

        Args:
            value (Model): The row.

        Returns:
            Model: The row, as stored (with its generated key).

        Raises:
            StorageWriteError: If a row has the same key, or the row cannot be written.
        """
        self.logger.debug("Creating one %s.", self.label)
        return await self.rows.create(value)

    async def read(self, *key: *Key) -> Optional[Model]:
        """Read one row.

        Args:
            *key (*Key): The key fields of the row, as `_key` takes them.

        Returns:
            Optional[Model]: The row, `None` when there is none.

        Raises:
            StorageReadError: If the row cannot be read.
        """
        return await self.rows.read(self._key(*key))

    async def update(self, value: Model) -> bool:
        """Replace one row (that of the same key).

        Args:
            value (Model): The row.

        Returns:
            bool: Whether the row existed (none is created otherwise).

        Raises:
            StorageWriteError: If the row cannot be written.
        """
        self.logger.debug("Updating one %s.", self.label)
        return await self.rows.update(value)

    async def delete(self, *key: *Key) -> bool:
        """Delete one row.

        Args:
            *key (*Key): The key fields of the row, as `_key` takes them.

        Returns:
            bool: Whether a row was deleted.

        Raises:
            StorageWriteError: If the row cannot be deleted.
        """
        return await self.rows.delete(self._key(*key))
