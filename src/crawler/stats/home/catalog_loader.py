from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional, Type, TypeVar

# Third Party Imports.
import yaml
from pydantic import BaseModel, ValidationError

# First Party Imports.
from crawler.exception import StatsCatalogFileError

CatalogT = TypeVar("CatalogT", bound=BaseModel)


class StatsCatalogLoader:
    """Load a catalogue of the home market crawlers (`conf/stats/`).

    Attributes:
        logger (Logger): The loader logger.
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

    def load(self, path: Path, model: Type[CatalogT]) -> CatalogT:
        """Read and validate a catalogue.

        Args:
            path (Path): The catalogue file.
            model (Type[CatalogT]): The model of its content.

        Returns:
            CatalogT: The validated catalogue.

        Raises:
            StatsCatalogFileError: If the file cannot be read, is not valid YAML or holds invalid entries.
        """
        try:
            with path.open(encoding="utf-8") as file:
                catalog = model.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The statistics catalogue %s cannot be read: %s", path, e.strerror)
            raise StatsCatalogFileError(path, f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The statistics catalogue %s is not valid YAML.", path)
            raise StatsCatalogFileError(path, f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The statistics catalogue %s is invalid (%d errors).", path, e.error_count())
            raise StatsCatalogFileError(path, f"the content is invalid.\n{e}") from e
        self.logger.info("Statistics catalogue %s read.", path.name)
        return catalog
