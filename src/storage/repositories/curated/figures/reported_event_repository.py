from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Sequence, Tuple

# First Party Imports.
from models.curated.enums import CuratedFile
from models.curated.figures.reported_event_record import ReportedEventRecord
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.repositories.curated.figures.internals.events.reported_event_key import ReportedEventKey
from storage.repositories.curated.internals.companies.company_filter import CompanyFilter
from storage.tables.curated.figures.reported_event_row import ReportedEventRow


class ReportedEventRepository(CuratedRepository[ReportedEventRecord, str, int]):
    """Read and write the dated figures researched by hand (the private companies' funding rounds and run rates).

    Attributes:
        FILES (ClassVar[Tuple[Tuple[str, CuratedFile], ...]]): The bundle file of every row, under the empty
            prefix.
    """

    FILES: ClassVar[Tuple[Tuple[str, CuratedFile], ...]] = (("", CuratedFile.FIGURES),)

    def __init__(self, database: Database, state: CuratedStateRepository, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            state (CuratedStateRepository): The revisions of the bundle files, incremented by every write.
            logger (Optional[Logger]): The repository logger.
        """
        super().__init__(
            database,
            state,
            ReportedEventRow.__tablename__,
            ReportedEventRecord,
            "researched event",
            self.FILES,
            ["company", "position"],
            logger=logger,
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, company: str, position: int) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            company (str): The company key.
            position (int): Its rank among the company's events.

        Returns:
            RowKey: The value of every primary key column.
        """
        return ReportedEventKey(company=company, position=position)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(self, companies: Optional[Sequence[str]] = None) -> List[ReportedEventRecord]:
        """List the researched events, in their order.

        Args:
            companies (Optional[Sequence[str]]): Only these companies, every one when `None` or empty.

        Returns:
            List[ReportedEventRecord]: The researched events.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list(CompanyFilter(company=[item for item in companies or []]))
