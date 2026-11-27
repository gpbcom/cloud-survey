from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from models.curated.companies.company_profile import CompanyProfile
from models.curated.enums import CuratedFile
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.repositories.internals.companies.company_key import CompanyKey
from storage.tables.curated.companies.company_profile_row import CompanyProfileRow


class CompanyProfileRepository(CuratedRepository[CompanyProfile, str]):
    """Read and write the companies crawled: their catalogue entry, without their identifiers.

    Attributes:
        FILES (ClassVar[Tuple[Tuple[str, CuratedFile], ...]]): The bundle file of every row, under the empty
            prefix.
    """

    FILES: ClassVar[Tuple[Tuple[str, CuratedFile], ...]] = (("", CuratedFile.COMPANIES),)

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
            CompanyProfileRow.__tablename__,
            CompanyProfile,
            "company profile",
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

    async def list(self) -> List[CompanyProfile]:
        """List the company profiles, in their order.

        Returns:
            List[CompanyProfile]: The company profiles.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list()
