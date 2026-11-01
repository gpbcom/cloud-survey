from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional

# Third Party Imports.
import yaml
from pydantic import ValidationError

# First Party Imports.
from analytics.niches.exception import NicheFileError
from conf import NICHES_PATH
from models.niches.config.niche_config import NicheConfig


class NicheConfigLoader:
    """Load the scope of the niche-dynamics analysis.

    Attributes:
        logger (Logger): The loader logger.

    Notes:
        The file is `conf/analysis/niches.yaml`.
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

    def load(self, path: Path = NICHES_PATH) -> NicheConfig:
        """Read and validate the configuration.

        Args:
            path (Path): The configuration file.

        Returns:
            NicheConfig: The configuration.

        Raises:
            NicheFileError: If the file cannot be read, is not valid YAML or is invalid.
        """
        self.logger.debug("Reading the niche configuration %s.", path)
        try:
            with path.open(encoding="utf-8") as file:
                config = NicheConfig.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The niche configuration %s cannot be read: %s", path, e.strerror)
            raise NicheFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The niche configuration %s is not valid YAML.", path)
            raise NicheFileError(str(path), f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The niche configuration %s is invalid (%d errors).", path, e.error_count())
            raise NicheFileError(str(path), f"the content is invalid.\n{e}") from e
        if not config.pairs:
            self.logger.warning("The niche configuration follows no pair.")
        self.logger.info(
            "Niche configuration loaded: at least %d products, from %d, %d pairs.",
            config.min_products,
            config.first_year,
            len(config.pairs),
        )
        return config
