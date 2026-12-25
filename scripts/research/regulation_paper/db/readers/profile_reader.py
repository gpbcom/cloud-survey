from __future__ import annotations

# Standard Library Imports.
import json
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional

# First Party Imports.
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.data.usage_profile import UsageProfile


class ProfileReader:
    """Read the use cases of the cloud-survey database (`usage_profiles`).

    Attributes:
        PROFILES_QUERY (ClassVar[Path]): The query reading the use cases.
        database (Database): The open database.
        logger (Logger): The reader logger.
    """

    PROFILES_QUERY: ClassVar[Path] = Database.QUERY_FOLDER / "usage-profiles.sql"

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database

    ############################
    # Publicly Exposed Methods #
    ############################

    async def profiles(self) -> List[UsageProfile]:
        """Read the use cases not deleted.

        Returns:
            List[UsageProfile]: The use cases, by name.

        Raises:
            DatabaseError: If the use cases cannot be read.
        """
        self.logger.info("Read the use cases not deleted.")
        records = await self.database.select(self.PROFILES_QUERY)
        profiles = [UsageProfile(name=record["name"], items=json.loads(record["items"])) for record in records]
        self.logger.debug("%d use cases read.", len(profiles))
        return profiles
