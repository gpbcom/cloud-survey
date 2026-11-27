from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional

# Third Party Imports.
from pydantic import ValidationError

# First Party Imports.
from curated.bundle.settings_reader import SettingsReader
from curated.exception import CuratedError
from models.cloud.prices.settings.prices_settings import PricesSettings
from models.configuration.storage.storage_settings import StorageSettings


class PricesSettingsReader:
    """Read the resource caps of the price crawl, and give its storage the time its large statements need.

    Attributes:
        logger (Logger): The reader logger.

    Notes:
        A price crawl merges, links and compares millions of rows in single statements (AWS: 8.6 million prices,
        linked in more than 5 minutes): its storage lets a statement run `merge_timeout_s`, not the default
        `command_timeout_s` which is cut short for every other storage use.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug("Prices settings reader ready.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def read(self) -> PricesSettings:
        """Read the resource caps of the price crawl.

        Returns:
            PricesSettings: The settings, the defaults when the block cannot be read (logged).
        """
        try:
            settings = PricesSettings.model_validate(SettingsReader().block("prices"))
        except (CuratedError, ValidationError) as e:
            self.logger.error("The prices settings cannot be read, the defaults are used: %s", e)
            return PricesSettings()
        self.logger.debug(
            "Prices settings read: %d ms between requests, merges up to %d s.",
            settings.request_delay_ms,
            settings.merge_timeout_s,
        )
        return settings

    def storage(self, settings: StorageSettings) -> StorageSettings:
        """Let the statements of a price crawl run as long as its merges may.

        Args:
            settings (StorageSettings): The storage settings.

        Returns:
            StorageSettings: The same settings, their statement timeout raised to `merge_timeout_s` when shorter.
        """
        timeout = max(settings.command_timeout_s, self.read().merge_timeout_s)
        self.logger.info("The price statements may run %d s.", timeout)
        return settings.model_copy(update={"command_timeout_s": timeout})
