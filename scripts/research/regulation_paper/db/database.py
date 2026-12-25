from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from types import TracebackType
from typing import ClassVar, Dict, List, Optional, Type, Union

# Third Party Imports.
import aiosql
import asyncpg
from aiosql.queries import Queries
from aiosql.types import QueryFn

# First Party Imports.
from scripts.research.regulation_paper.db.database_error import DatabaseError

QueryParameter = Optional[Union[str, List[str]]]


class Database:
    """One connection to the cloud-survey database, read only.

    Attributes:
        SESSION (ClassVar[Dict[str, str]]): The session settings: read only, and no parallel workers (the Docker
            database's shared memory is too small for them on large scans).
        DRIVER (ClassVar[str]): The aiosql driver adapter.
        QUERY_FOLDER (ClassVar[Path]): The folder of the study's SQL query files, one query each, in kebab case.
        url (str): The database address.
        connection (Optional[asyncpg.Connection]): The open connection, once entered.
        queries (Dict[Path, Queries]): The query files loaded, by path.
        logger (Logger): The database logger.
    """

    SESSION: ClassVar[Dict[str, str]] = {
        "default_transaction_read_only": "on",
        "max_parallel_workers_per_gather": "0",
    }
    DRIVER: ClassVar[str] = "asyncpg"
    QUERY_FOLDER: ClassVar[Path] = Path(__file__).parents[1] / "queries"

    def __init__(self, url: str, logger: Optional[Logger] = None) -> None:
        """Initialize the database, not connected yet.

        Args:
            url (str): The database address (`postgresql://user:password@host:port/database`).
            logger (Optional[Logger]): The database logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.url = url
        self.connection: Optional[asyncpg.Connection] = None
        self.queries: Dict[Path, Queries] = {}

    ###############################
    # Asynchronous conext Manager #
    ###############################

    async def __aenter__(self) -> Database:
        """Connect, in a read-only session.

        Returns:
            Database: Itself, connected.

        Raises:
            DatabaseError: If the database cannot be reached.
        """
        try:
            self.connection = await asyncpg.connect(self.url, server_settings=self.SESSION)
        except (OSError, asyncpg.PostgresError) as e:
            self.logger.error("The cloud-survey database cannot be reached: %s", e)
            raise DatabaseError(f"The cloud-survey database cannot be reached: {e}") from e
        self.logger.info("Connected to the cloud-survey database.")
        return self

    async def __aexit__(
        self,
        kind: Optional[Type[BaseException]],
        error: Optional[BaseException],
        trace: Optional[TracebackType],
    ) -> None:
        """Close the connection.

        Args:
            kind (Optional[Type[BaseException]]): The type of the error raised in the block, if any.
            error (Optional[BaseException]): The error raised in the block, if any.
            trace (Optional[TracebackType]): Its traceback, if any.
        """
        if self.connection is not None:
            await self.connection.close()
            self.connection = None

    ############################
    # Internal Helpers Methods #
    ############################

    def _query(self, path: Path) -> QueryFn:
        """Load a query file with aiosql, once.

        Args:
            path (Path): The file, holding one query named as the file (`market-shares.sql` holds `market-shares`).

        Returns:
            QueryFn: The query.

        Raises:
            DatabaseError: If the file cannot be read or holds no query of its name.
        """
        self.logger.debug("Load a query file with aiosql, once (path=%s).", path)
        if path not in self.queries:
            try:
                self.queries[path] = aiosql.from_path(path, self.DRIVER)
            except (OSError, aiosql.SQLLoadException, aiosql.SQLParseException) as e:
                self.logger.error("The query file %s cannot be loaded: %s", path, e)
                raise DatabaseError(f"The query file {path} cannot be loaded: {e}") from e
        name = path.stem.replace("-", "_")
        if name not in self.queries[path].available_queries:
            self.logger.error("The query file %s holds no query named %s.", path, path.stem)
            raise DatabaseError(f"The query file {path} holds no query named {path.stem}.")
        query: QueryFn = getattr(self.queries[path], name)
        return query

    ############################
    # Publicly Exposed Methods #
    ############################

    async def select(self, path: Path, **parameters: QueryParameter) -> List[asyncpg.Record]:
        """Run the query of a query file.

        Args:
            path (Path): The query file (see `QUERY_FOLDER`).
            **parameters (QueryParameter): The query's parameters, by name: a text, a text array, or NULL.

        Returns:
            List[asyncpg.Record]: The rows.

        Raises:
            DatabaseError: If the database is not connected, the query cannot be loaded or it fails.
        """
        self.logger.info("Run the query of a query file (path=%s, parameters=%d).", path.name, len(parameters))
        if self.connection is None:
            self.logger.error("The database is not connected.")
            raise DatabaseError("The database is not connected.")
        query = self._query(path)
        try:
            return [record async for record in query(self.connection, **parameters)]
        except (OSError, asyncpg.PostgresError) as e:
            self.logger.error("The query %s failed: %s", path.stem, e)
            raise DatabaseError(f"The query {path.stem} failed: {e}") from e
