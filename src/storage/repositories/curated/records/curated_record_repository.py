from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, List, Optional, Sequence, Tuple

# First Party Imports.
from models.curated.enums import CuratedDataset, CuratedFile
from models.curated.records.curated_record import CuratedRecord
from storage.engine.database import Database
from storage.internals.rows.row_key import RowKey
from storage.repositories.base.curated_repository_base import CuratedRepository
from storage.repositories.curated.curated_state_repository import CuratedStateRepository
from storage.repositories.curated.records.internals.records.curated_record_key import CuratedRecordKey
from storage.repositories.curated.records.internals.records.dataset_filter import DatasetFilter
from storage.tables.curated.records.curated_record_row import CuratedRecordRow


class CuratedRecordRepository(CuratedRepository[CuratedRecord, CuratedDataset, str]):
    """Read and write the curated records: the sections of the chronology and of the markets catalogue.

    Attributes:
        FILES (ClassVar[Tuple[Tuple[str, CuratedFile], ...]]): The prefix of a dataset and the bundle file of its
            rows.
    """

    FILES: ClassVar[Tuple[Tuple[str, CuratedFile], ...]] = (
        ("chronology-", CuratedFile.CHRONOLOGY),
        ("markets-", CuratedFile.MARKETS),
        ("launch-", CuratedFile.LAUNCHES),
    )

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
            CuratedRecordRow.__tablename__,
            CuratedRecord,
            "curated record",
            self.FILES,
            ["dataset", "position"],
            file_column="dataset",
            logger=logger,
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, dataset: CuratedDataset, key: str) -> RowKey:
        """Build the primary key of a row from its key fields.

        Args:
            dataset (CuratedDataset): The section.
            key (str): The natural key of the entry.

        Returns:
            RowKey: The value of every primary key column.
        """
        return CuratedRecordKey(dataset=dataset.value, key=key)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def list(self, datasets: Optional[Sequence[CuratedDataset]] = None) -> List[CuratedRecord]:
        """List the curated records, in their order.

        Args:
            datasets (Optional[Sequence[CuratedDataset]]): Only these sections, every one when `None` or empty.

        Returns:
            List[CuratedRecord]: The curated records.

        Raises:
            StorageReadError: If they cannot be read.
        """
        return await self.rows.list(DatasetFilter(dataset=[item.value for item in datasets or []]))
