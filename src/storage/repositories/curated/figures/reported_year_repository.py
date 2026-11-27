from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Sequence, Tuple

# First Party Imports.
from models.curated.enums import CuratedFile
from models.curated.figures.reported_year_record import ReportedYearRecord
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.repositories.curated.figures.internals.years.reported_year_key import ReportedYearKey
from storage.repositories.curated.internals.companies.company_filter import CompanyFilter
from storage.tables.curated.figures.reported_year_row import ReportedYearRow


class ReportedYearRepository(CuratedRepository[ReportedYearRecord, str, int]):
    """Read and write the fiscal years researched by hand.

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
            ReportedYearRow.__tablename__,
            ReportedYearRecord,
            "researched year",
            self.FILES,
            ["company", "position"],
            logger=logger,
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, company: str, fiscal_year: int) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            company (str): The company key.
            fiscal_year (int): The fiscal year.

        Returns:
            RowKey: The value of every primary key column.
        """
        return ReportedYearKey(company=company, fiscal_year=fiscal_year)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(self, companies: Optional[Sequence[str]] = None) -> List[ReportedYearRecord]:
        """List the researched years, in their order.

        Args:
            companies (Optional[Sequence[str]]): Only these companies, every one when `None` or empty.

        Returns:
            List[ReportedYearRecord]: The researched years.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list(CompanyFilter(company=[item for item in companies or []]))
