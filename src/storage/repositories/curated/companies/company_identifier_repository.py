from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Sequence, Tuple

# First Party Imports.
from models.curated.companies.company_identifier import CompanyIdentifier
from models.curated.enums import CuratedFile, IdentifierKind, IdentifierStatus
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.companies.internals.identifiers.company_identifier_filter import (
    CompanyIdentifierFilter,
)
from storage.repositories.curated.companies.internals.identifiers.company_identifier_key import CompanyIdentifierKey
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.tables.curated.companies.company_identifier_row import CompanyIdentifierRow


class CompanyIdentifierRepository(CuratedRepository[CompanyIdentifier, str, IdentifierKind, str]):
    """Read and write the identifiers of the companies at their sources (SEC, OpenAlex, Google Patents).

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
            CompanyIdentifierRow.__tablename__,
            CompanyIdentifier,
            "company identifier",
            self.FILES,
            ["company", "kind", "position"],
            logger=logger,
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, company: str, kind: IdentifierKind, value: str) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            company (str): The company key.
            kind (IdentifierKind): What it identifies the company at.
            value (str): The identifier.

        Returns:
            RowKey: The value of every primary key column.
        """
        return CompanyIdentifierKey(company=company, kind=kind.value, value=value)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(
        self, companies: Optional[Sequence[str]] = None, statuses: Optional[Sequence[IdentifierStatus]] = None
    ) -> List[CompanyIdentifier]:
        """List the company identifiers, in their order.

        Args:
            companies (Optional[Sequence[str]]): Only these companies, every one when `None` or empty.
            statuses (Optional[Sequence[IdentifierStatus]]): Only these statuses, every one when `None` or empty.

        Returns:
            List[CompanyIdentifier]: The company identifiers.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list(
            CompanyIdentifierFilter(
                company=[item for item in companies or []], status=[item.value for item in statuses or []]
            )
        )
