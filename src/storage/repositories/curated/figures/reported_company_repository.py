from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from models.curated.enums import CuratedFile
from models.curated.figures.reported_company_record import ReportedCompanyRecord
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.repositories.internals.companies.company_key import CompanyKey
from storage.tables.curated.figures.reported_company_row import ReportedCompanyRow


class ReportedCompanyRepository(CuratedRepository[ReportedCompanyRecord, str]):
    """Read and write the companies whose figures were researched by hand (currency, fiscal year end, scale).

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
            ReportedCompanyRow.__tablename__,
            ReportedCompanyRecord,
            "researched company",
            self.FILES,
            ["position"],
            logger=logger,
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, company: str) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            company (str): The company key.

        Returns:
            RowKey: The value of every primary key column.
        """
        return CompanyKey(company=company)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(self) -> List[ReportedCompanyRecord]:
        """List the researched companies, in their order.

        Returns:
            List[ReportedCompanyRecord]: The researched companies.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list()
