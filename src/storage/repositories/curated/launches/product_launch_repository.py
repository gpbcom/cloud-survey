from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Sequence, Tuple

# First Party Imports.
from models.curated.enums import CuratedFile
from models.curated.launches.product_launch import ProductLaunch
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.repositories.curated.launches.internals.launches.crawler_filter import CrawlerFilter
from storage.repositories.curated.launches.internals.launches.product_launch_key import ProductLaunchKey
from storage.tables.curated.launches.product_launch_row import ProductLaunchRow


class ProductLaunchRepository(CuratedRepository[ProductLaunch, str, str]):
    """Read and write the curated launches of the cloud products (their date and source, or why they have none).

    Attributes:
        FILES (ClassVar[Tuple[Tuple[str, CuratedFile], ...]]): The bundle file of every row, under the empty
            prefix.
    """

    FILES: ClassVar[Tuple[Tuple[str, CuratedFile], ...]] = (("", CuratedFile.LAUNCHES),)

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
            ProductLaunchRow.__tablename__,
            ProductLaunch,
            "product launch",
            self.FILES,
            ["position"],
            logger=logger,
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, crawler: str, name: str) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            crawler (str): The cloud crawler.
            name (str): The product name.

        Returns:
            RowKey: The value of every primary key column.
        """
        return ProductLaunchKey(crawler=crawler, name=name)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(self, crawlers: Optional[Sequence[str]] = None) -> List[ProductLaunch]:
        """List the product launches, in their order.

        Args:
            crawlers (Optional[Sequence[str]]): Only these crawlers, every one when `None` or empty.

        Returns:
            List[ProductLaunch]: The product launches.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list(CrawlerFilter(crawler=[item for item in crawlers or []]))
