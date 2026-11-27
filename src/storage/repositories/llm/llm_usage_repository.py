from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger
from typing import List, Optional, Tuple

# Third Party Imports.
from sqlalchemy import func, insert, select
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.storage.usage.llm_call import LlmCall
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.table_repository_base import TableRepository
from storage.repositories.internals.keys.id_key import IdKey
from storage.repositories.llm.internals.calls.task_filter import TaskFilter
from storage.tables.llm.llm_usage_row import LlmUsageRow


class LlmUsageRepository(TableRepository[LlmCall, int]):
    """Record the language model calls and what they cost, for the budget and the Categories manager."""

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(database, LlmUsageRow.__tablename__, LlmCall, "language model call", logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, call_id: int) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            call_id (int): The identifier of the call.

        Returns:
            RowKey: The value of every primary key column.
        """
        return IdKey(id=call_id)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def update(self, call: LlmCall) -> bool:
        """Replace one call (that of the same identifier).

        Args:
            call (LlmCall): The call.

        Returns:
            bool: Whether the call existed (none is created otherwise).

        Raises:
            StorageWriteError: If the call has no identifier, or cannot be written.
        """
        if call.id is None:
            self.logger.error("A %s call to %s without identifier cannot be updated.", call.task, call.model)
            raise StorageWriteError("language model usage", "the call to update has no identifier")
        return await self.rows.update(call)

    async def list(
        self, tasks: Optional[List[str]] = None, offset: int = 0, limit: Optional[int] = None
    ) -> List[LlmCall]:
        """List calls, the oldest first.

        Args:
            tasks (Optional[List[str]]): Only these tasks, every one when `None` or empty.
            offset (int): The calls skipped.
            limit (Optional[int]): The most calls returned, every one when `None`.

        Returns:
            List[LlmCall]: The calls.

        Raises:
            StorageReadError: If the calls cannot be read.
        """
        return await self.rows.list(TaskFilter(task=tasks or []), offset, limit)

    async def record(
        self,
        task: str,
        provider: str,
        model: str,
        tokens: Tuple[int, int, int, int],
        cost: Decimal,
        currency: str,
    ) -> None:
        """Record a call.

        Args:
            task (str): The task of the call.
            provider (str): The provider of the model.
            model (str): The model.
            tokens (Tuple[int, int, int, int]): The uncached input, output, cache read and cache write tokens.
            cost (Decimal): The cost of the call.
            currency (str): Its currency.

        Raises:
            StorageWriteError: If the call cannot be recorded.
        """
        uncached, output, cache_read, cache_write = tokens
        await self._write(
            insert(self.table).values(
                task=task,
                provider=provider,
                model=model,
                input_tokens=uncached,
                output_tokens=output,
                cache_read_tokens=cache_read,
                cache_write_tokens=cache_write,
                cost=cost,
                currency=currency,
            ),
            "language model usage",
            "The %s call to %s cannot be recorded",
            task,
            model,
        )
        self.logger.info("%s call to %s recorded: %.6f %s.", task, model, cost, currency)

    async def spent(self, currency: str) -> Decimal:
        """Sum what the recorded calls cost.

        Args:
            currency (str): The currency summed (the calls of another currency are left out).

        Returns:
            Decimal: The total cost.

        Raises:
            StorageReadError: If the calls cannot be read.
        """
        try:
            async with self.database.connect() as connection:
                total = await connection.scalar(
                    select(func.coalesce(func.sum(self.table.c.cost), 0)).where(self.table.c.currency == currency)
                )
        except SQLAlchemyError as e:
            self.logger.error("The language model spending cannot be read: %s", e)
            raise StorageReadError("language model usage", str(e)) from e
        spent = Decimal(str(total or 0))
        self.logger.debug("Language model calls spent %.4f %s.", spent, currency)
        return spent
