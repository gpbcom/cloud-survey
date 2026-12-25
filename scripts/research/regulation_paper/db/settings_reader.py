from __future__ import annotations

# Standard Library Imports.
import os
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Optional


class SettingsReader:
    """Find the address of the cloud-survey database: the environment, else the project's `.env`, else the default.

    Attributes:
        URL_VARIABLE (ClassVar[str]): The variable holding the database URL, as the crawler names it.
        ENV_PATH (ClassVar[Path]): The project's `.env` file.
        DEFAULT_URL (ClassVar[str]): The address of the Docker database the project installs.
        DRIVER_PREFIX (ClassVar[str]): The SQLAlchemy driver part of a URL, which asyncpg does not take.
        logger (Logger): The reader logger.
    """

    URL_VARIABLE: ClassVar[str] = "CRAWLER_DATABASE_URL"
    ENV_PATH: ClassVar[Path] = Path(__file__).parents[4] / ".env"
    DEFAULT_URL: ClassVar[str] = "postgresql://crawler:crawler@localhost:5432/poc_crawler"
    DRIVER_PREFIX: ClassVar[str] = "postgresql+asyncpg://"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _from_file(self) -> Optional[str]:
        """Read the URL from the project's `.env`.

        Returns:
            Optional[str]: The URL, `None` when the file or the variable is missing.
        """
        self.logger.debug("Read the URL from the project's `.env`.")
        try:
            lines = self.ENV_PATH.read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        for line in lines:
            name, _, value = line.strip().partition("=")
            if name.strip() == self.URL_VARIABLE and value.strip():
                return value.strip().strip("\"'")
        return None

    ############################
    # Publicly Exposed Methods #
    ############################

    def url(self) -> str:
        """Get the database URL.

        Returns:
            str: A `postgresql://` URL asyncpg can open.
        """
        self.logger.info("Get the database URL.")
        found = os.getenv(self.URL_VARIABLE, "").strip() or self._from_file()
        url = found if found else self.DEFAULT_URL
        if url.startswith(self.DRIVER_PREFIX):
            url = "postgresql://" + url[len(self.DRIVER_PREFIX) :]
        self.logger.debug("Database address read from %s.", "the settings" if found else "the default")
        return url
