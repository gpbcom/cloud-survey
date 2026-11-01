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
from conf import PRICE_COMPARISON_PATH
from models.pricing.comparison.comparison_catalog import ComparisonCatalog


class ComparisonLoader:
    """Load the rules reading the priced items of the prices.

    Attributes:
        logger (Logger): The loader logger.

    Notes:
        The file is `conf/prices/comparison.yaml`.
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

    def load(self, path: Path = PRICE_COMPARISON_PATH) -> ComparisonCatalog:
        """Read and validate the rules.

        Args:
            path (Path): The rules file.

        Returns:
            ComparisonCatalog: The rules.

        Raises:
            PricingFileError: If the file cannot be read, is not valid YAML or is invalid.
        """
        self.logger.debug("Reading the price comparison rules %s.", path)
        try:
            with path.open(encoding="utf-8") as file:
                catalog = ComparisonCatalog.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The price comparison rules %s cannot be read: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The price comparison rules %s are not valid YAML.", path)
            raise PricingFileError(str(path), f"the file is not valid YAML ({e}).") from e
        except ValidationError as e:
            self.logger.error("The price comparison rules %s are invalid.", path)
            raise PricingFileError(str(path), f"the rules are invalid ({e.error_count()} errors).") from e
        if not catalog.providers:
            self.logger.warning("The price comparison rules %s override no provider.", path)
        self.logger.info(
            "Price comparison rules read: %d providers overridden, %d page regions.",
            len(catalog.providers),
            len(catalog.page_regions),
        )
        return catalog
