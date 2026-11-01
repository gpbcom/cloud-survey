from __future__ import annotations

# Standard Library Imports.
import os
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from pydantic import ValidationError
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

# First Party Imports.
from models.configuration.storage.storage_settings import StorageSettings
from storage.engine.internals.settings.storage_settings_values import StorageSettingsValues
from storage.engine.internals.settings.storage_variables import StorageVariables


class StorageSettingsReader:
    """Read the storage settings from the environment, the defaults filling the missing or invalid variables.

    Attributes:
        URL_VARIABLE (ClassVar[str]): The environment variable holding the database URL.
        NUMBER_VARIABLES (ClassVar[StorageVariables]): The environment variables holding the numeric settings, by
            setting.
        ECHO_VARIABLE (ClassVar[str]): The environment variable turning the SQL logging on (`1`, `true`, `yes`).
        TRUE_VALUES (ClassVar[Tuple[str, ...]]): The values turning a flag on.
        logger (Logger): The reader logger.
    """

    URL_VARIABLE: ClassVar[str] = "CRAWLER_DATABASE_URL"
    NUMBER_VARIABLES: ClassVar[StorageVariables] = StorageVariables(
        pool_size="CRAWLER_DATABASE_POOL_SIZE",
        max_overflow="CRAWLER_DATABASE_MAX_OVERFLOW",
        batch_size="CRAWLER_DATABASE_BATCH_SIZE",
    )
    ECHO_VARIABLE: ClassVar[str] = "CRAWLER_DATABASE_ECHO"
    TRUE_VALUES: ClassVar[Tuple[str, ...]] = ("1", "true", "yes", "on")

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug("Storage settings reader ready (%s).", self.URL_VARIABLE)

    ############################
    # Internal Helpers Methods #
    ############################

    def _number(self, setting: str, variable: str) -> Optional[int]:
        """Read a numeric setting set in the environment.

        Args:
            setting (str): The setting, for the logs.
            variable (str): The environment variable holding it.

        Returns:
            Optional[int]: The number, `None` when the variable is not set or not a number (logged, the default then
                applies).
        """
        raw = os.getenv(variable, "").strip()
        if not raw:
            self.logger.debug("%s is not set: the default %s is used.", variable, setting)
            return None
        if not raw.isdigit():
            self.logger.warning("%s=%r is not a number: the default %s is used.", variable, raw, setting)
            return None
        return int(raw)

    def _values(self) -> StorageSettingsValues:
        """Read the raw settings set in the environment.

        Returns:
            StorageSettingsValues: The URL and the valid numbers set, and the SQL logging flag.
        """
        values = StorageSettingsValues(echo=os.getenv(self.ECHO_VARIABLE, "").strip().casefold() in self.TRUE_VALUES)
        url = os.getenv(self.URL_VARIABLE, "").strip()
        if url:
            values["url"] = url
        pool_size = self._number("pool_size", self.NUMBER_VARIABLES["pool_size"])
        if pool_size is not None:
            values["pool_size"] = pool_size
        max_overflow = self._number("max_overflow", self.NUMBER_VARIABLES["max_overflow"])
        if max_overflow is not None:
            values["max_overflow"] = max_overflow
        batch_size = self._number("batch_size", self.NUMBER_VARIABLES["batch_size"])
        if batch_size is not None:
            values["batch_size"] = batch_size
        self.logger.debug("%d storage settings set in the environment.", len(values))
        return values

    def _without(self, values: StorageSettingsValues, invalid: List[str]) -> StorageSettingsValues:
        """Remove the invalid settings, so that their defaults apply.

        Args:
            values (StorageSettingsValues): The raw settings.
            invalid (List[str]): The settings the validation refused.

        Returns:
            StorageSettingsValues: The same settings, without the invalid ones.
        """
        kept = values.copy()
        for name in invalid:
            match name:
                case "url":
                    kept.pop("url", None)
                case "pool_size":
                    kept.pop("pool_size", None)
                case "max_overflow":
                    kept.pop("max_overflow", None)
                case "batch_size":
                    kept.pop("batch_size", None)
                case _:
                    self.logger.warning("The invalid storage setting %s has no default: it is kept.", name)
        return kept

    ############################
    # Publicly Exposed Methods #
    ############################

    def safe_url(self, url: str) -> str:
        """Get a database URL which can be logged: without its password.

        Args:
            url (str): The database URL.

        Returns:
            str: The URL with its password masked, the URL unchanged when it cannot be parsed.
        """
        try:
            return make_url(url).render_as_string(hide_password=True)
        except ArgumentError, ValueError:
            return url

    def read(self) -> StorageSettings:
        """Read the storage settings from the environment.

        Returns:
            StorageSettings: The settings, the defaults replacing the missing or invalid values (logged).
        """
        values = self._values()
        try:
            settings = StorageSettings.model_validate(values)
        except ValidationError as e:
            invalid = sorted({str(error["loc"][0]) for error in e.errors() if error["loc"]})
            self.logger.warning("Invalid storage settings (%s): their defaults are used.", ", ".join(invalid))
            settings = StorageSettings.model_validate(self._without(values, invalid))
        self.logger.debug(
            "Storage settings: %s, pool of %d (+%d), batches of %d.",
            self.safe_url(settings.url),
            settings.pool_size,
            settings.max_overflow,
            settings.batch_size,
        )
        return settings
