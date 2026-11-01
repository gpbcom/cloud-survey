from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional

# Third Party Imports.
import yaml
from pydantic import ValidationError

# First Party Imports.
from analytics.pricing.exception import PricingFileError
from conf import PRICING_PATH
from models.pricing.config.pricing_config import PricingConfig


class PricingConfigLoader:
    """Load the scope of the price-history analysis.

    Attributes:
        logger (Logger): The loader logger.

    Notes:
        The file is `conf/analysis/pricing.yaml`.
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

    def load(self, path: Path = PRICING_PATH) -> PricingConfig:
        """Read and validate the configuration.

        Args:
            path (Path): The configuration file.

        Returns:
            PricingConfig: The configuration.

        Raises:
            PricingFileError: If the file cannot be read, is not valid YAML or is invalid.
        """
        self.logger.debug("Reading the price-history configuration %s.", path)
        try:
            with path.open(encoding="utf-8") as file:
                config = PricingConfig.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The price-history configuration %s cannot be read: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The price-history configuration %s is not valid YAML.", path)
            raise PricingFileError(str(path), f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The price-history configuration %s is invalid (%d errors).", path, e.error_count())
            raise PricingFileError(str(path), f"the content is invalid.\n{e}") from e
        if not config.egress:
            self.logger.warning("The price-history configuration has no egress rule.")
        self.logger.info(
            "Price-history configuration loaded: %d egress rules, %d events, from %s.",
            len(config.egress),
            len(config.events),
            config.first_month,
        )
        return config
