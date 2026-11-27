from __future__ import annotations

from datetime import date

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional, Sequence, TypeVarTuple, Union

# Third Party Imports.
from sqlalchemy import Executable, Row, RowMapping, Select
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.internals.names.name_key import NameKey
from storage.repositories.internals.keys.provider_parameters import ProviderParameters

# The types of the columns a statement selects, one per column.
Columns = TypeVarTuple("Columns")

# The values of the bound parameters of a statement, by name: a provider's (or a parameter set extending it), or a
# name's.
type SqlParameters = Union[ProviderParameters, NameKey]

# A value shown in a log message about a read or a write.
type LogArgument = Union[str, int, date, Sequence[int], Sequence[str]]


class BaseRepository:
    """The base of every repository: the open database, the repository logger, and the reads they all run.

    Attributes:
        database (Database): The open database.
        logger (Logger): The repository logger, named after the repository's module unless one is given.

    Notes:
        - A read that fails logs an error and raises a `StorageReadError`: its message, given by the repository,
          names what could not be read ("The market shares of %s cannot be read"), the error is appended to it.
        - A write that fails does the same and raises a `StorageWriteError`.
    """

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger, one named after the repository's module by default.
        """
        self.database = database
        self.logger = logger if logger else getLogger(type(self).__module__)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _fetch_rows(
        self, statement: Select[*Columns], label: str, message: str, *args: LogArgument
    ) -> Sequence[Row[*Columns]]:
        """Run a query and return its rows, typed as the columns it selects.

        Args:
            statement (Select[*Columns]): The query.
            label (str): What is read, in the error raised, e.g. `market shares`.
            message (str): The log message of a failure, e.g. `The market shares of %s cannot be read`.
            *args (LogArgument): The values of the message's placeholders.

        Returns:
            Sequence[Row[*Columns]]: The rows.

        Raises:
            StorageReadError: If the query fails.
        """
        try:
            async with self.database.connect() as connection:
                return (await connection.execute(statement)).all()
        except SQLAlchemyError as e:
            self.logger.error("%s: %s", message % args, e)
            raise StorageReadError(label, str(e)) from e

    async def _fetch_mappings(
        self,
        statement: Executable,
        label: str,
        message: str,
        *args: LogArgument,
        parameters: Optional[SqlParameters] = None,
    ) -> Sequence[RowMapping]:
        """Run a query and return its rows as mappings of their columns.

        Args:
            statement (Executable): The query.
            label (str): What is read, in the error raised, e.g. `market shares`.
            message (str): The log message of a failure, e.g. `The market shares of %s cannot be read`.
            *args (LogArgument): The values of the message's placeholders.
            parameters (Optional[SqlParameters]): The values of the query's bound parameters, none by default.

        Returns:
            Sequence[RowMapping]: The rows.

        Raises:
            StorageReadError: If the query fails.
        """
        try:
            async with self.database.connect() as connection:
                return (await connection.execute(statement, parameters)).mappings().all()
        except SQLAlchemyError as e:
            self.logger.error("%s: %s", message % args, e)
            raise StorageReadError(label, str(e)) from e

    async def _fetch_first(
        self,
        statement: Executable,
        label: str,
        message: str,
        *args: LogArgument,
        parameters: Optional[SqlParameters] = None,
    ) -> Optional[RowMapping]:
        """Run a query and return its first row as a mapping of its columns.

        Args:
            statement (Executable): The query.
            label (str): What is read, in the error raised, e.g. `crawls`.
            message (str): The log message of a failure, e.g. `The crawl %s cannot be read`.
            *args (LogArgument): The values of the message's placeholders.
            parameters (Optional[SqlParameters]): The values of the query's bound parameters, none by default.

        Returns:
            Optional[RowMapping]: The first row, `None` when the query returns none.

        Raises:
            StorageReadError: If the query fails.
        """
        try:
            async with self.database.connect() as connection:
                return (await connection.execute(statement, parameters)).mappings().first()
        except SQLAlchemyError as e:
            self.logger.error("%s: %s", message % args, e)
            raise StorageReadError(label, str(e)) from e

    async def _write(
        self,
        statement: Executable,
        label: str,
        message: str,
        *args: LogArgument,
        parameters: Optional[SqlParameters] = None,
    ) -> int:
        """Run a statement that changes rows, in its own transaction.

        Args:
            statement (Executable): The statement (an insert, update or delete).
            label (str): What is written, in the error raised, e.g. `datasets`.
            message (str): The log message of a failure, e.g. `The %s %s cannot be deleted`.
            *args (LogArgument): The values of the message's placeholders.
            parameters (Optional[SqlParameters]): The values of the statement's bound parameters, none by default.

        Returns:
            int: The number of rows the statement changed.

        Raises:
            StorageWriteError: If the statement fails, nothing is then changed.
        """
        try:
            async with self.database.connect() as connection, connection.begin():
                return int((await connection.execute(statement, parameters)).rowcount or 0)
        except SQLAlchemyError as e:
            self.logger.error("%s: %s", message % args, e)
            raise StorageWriteError(label, str(e)) from e
