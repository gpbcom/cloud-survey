from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional

# Third Party Imports.
import yaml
from pydantic import ValidationError

# First Party Imports.
from analytics.ecosystems.exception import EcosystemFileError
from conf import ECOSYSTEMS_PATH
from models.ecosystems.config.ecosystem_config import EcosystemConfig


class EcosystemConfigLoader:
    """Load the scope of the ecosystem-cooperation analysis.

    Attributes:
        logger (Logger): The loader logger.

    Notes:
        The file is `conf/analysis/ecosystems.yaml`.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            logger (Optional[Logger]): The loader logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self, path: Path = ECOSYSTEMS_PATH) -> EcosystemConfig:
        """Read and validate the configuration.

        Args:
            path (Path): The configuration file.

        Returns:
            EcosystemConfig: The configuration.

        Raises:
            EcosystemFileError: If the file cannot be read, is not valid YAML or is invalid.
        """
        self.logger.debug("Reading the ecosystem configuration %s.", path)
        try:
            with path.open(encoding="utf-8") as file:
                config = EcosystemConfig.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The ecosystem configuration %s cannot be read: %s", path, e.strerror)
            raise EcosystemFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The ecosystem configuration %s is not valid YAML.", path)
            raise EcosystemFileError(str(path), f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The ecosystem configuration %s is invalid (%d errors).", path, e.error_count())
            raise EcosystemFileError(str(path), f"the content is invalid.\n{e}") from e
        if not config.platforms:
            self.logger.warning("The ecosystem configuration compares no platform.")
        self.logger.info(
            "Ecosystem configuration loaded: at least %d publishers, from %d, %d pairs, %d platforms.",
            config.min_publishers,
            config.first_year,
            len(config.pairs),
            len(config.platforms),
        )
        return config
