from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Optional

# Third Party Imports.
import yaml
from pydantic import ValidationError

# First Party Imports.
from analytics.pricing.exception import PricingFileError
from conf import HELP_PATH
from models.pricing.help.pricing_help import PricingHelp


class PricingHelpLoader:
    """Load the explanations of the Price history section.

    Attributes:
        BLOCK (ClassVar[str]): The block of `conf/help.yaml` holding the explanations.
        logger (Logger): The loader logger.
    """

    BLOCK: ClassVar[str] = "pricing"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            logger (Optional[Logger]): The loader logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self, path: Path = HELP_PATH) -> PricingHelp:
        """Read and validate the explanations.

        Args:
            path (Path): The help file, whose block holds the explanations.

        Returns:
            PricingHelp: The explanations.

        Raises:
            PricingFileError: If the file cannot be read, is not valid YAML, has no block or is invalid.
        """
        self.logger.debug("Reading the price-history help %s.", path)
        try:
            with path.open(encoding="utf-8") as file:
                content = yaml.safe_load(file) or {}
                block = content.get(self.BLOCK) if isinstance(content, dict) else None
                if not isinstance(block, dict):
                    self.logger.error("The price-history help %s has no %s block.", path, self.BLOCK)
                    raise PricingFileError(str(path), f"the file has no `{self.BLOCK}` block.")
                help_texts = PricingHelp.model_validate(block)
        except OSError as e:
            self.logger.error("The price-history help %s cannot be read: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The price-history help %s is not valid YAML.", path)
            raise PricingFileError(str(path), f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The price-history help %s is invalid (%d errors).", path, e.error_count())
            raise PricingFileError(str(path), f"the content is invalid.\n{e}") from e
        if not help_texts.cards:
            self.logger.warning("The price-history help %s explains no card.", path)
        self.logger.info(
            "Price-history help loaded: %d columns, %d cards.", len(help_texts.columns), len(help_texts.cards)
        )
        return help_texts
