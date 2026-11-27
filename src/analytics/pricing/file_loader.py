from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional

# Third Party Imports.
import yaml
from pydantic import BaseModel, ValidationError

# First Party Imports.
from analytics.pricing.exception import PricingFileError


class PricingFileLoader:
    """Read and write the YAML files of the price comparisons as their models (regions, assumptions, scenarios).

    Attributes:
        logger (Logger): The loader logger.

    Notes:
        - Every file is validated by its model: a bad value is reported with its field and what was expected.
        - A file written back keeps only the values set (`exclude_none`), so that the levels below still apply.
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

    def load[Model: BaseModel](self, model: type[Model], path: Path) -> Model:
        """Read and validate a file.

        Args:
            model (type[Model]): The model of the file.
            path (Path): The file.

        Returns:
            Model: The file's content.

        Raises:
            PricingFileError: If the file cannot be read, is not valid YAML or is invalid.
        """
        self.logger.debug("Reading the %s file %s.", model.__name__, path)
        try:
            with path.open(encoding="utf-8") as file:
                loaded = model.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The file %s cannot be read: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The file %s is not valid YAML.", path)
            raise PricingFileError(str(path), f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The file %s is invalid (%d errors).", path, e.error_count())
            raise PricingFileError(str(path), f"the content is invalid.\n{e}") from e
        self.logger.info("The %s file %s is loaded.", model.__name__, path.name)
        return loaded

    def save(self, value: BaseModel, path: Path) -> None:
        """Write a model as a file, its folder created.

        Args:
            value (BaseModel): The content.
            path (Path): The file.

        Raises:
            PricingFileError: If the file cannot be written.
        """
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            content = yaml.safe_dump(
                value.model_dump(mode="json", exclude_none=True), sort_keys=False, allow_unicode=True
            )
            path.write_text(content, encoding="utf-8")
        except OSError as e:
            self.logger.error("The file %s cannot be written: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be written ({e.strerror}).") from e
        self.logger.info("The %s file %s is written.", type(value).__name__, path.name)

    def remove(self, path: Path) -> bool:
        """Remove a file written over a shipped one.

        Args:
            path (Path): The file.

        Returns:
            bool: Whether there was one.

        Raises:
            PricingFileError: If it cannot be removed.
        """
        try:
            path.unlink()
        except FileNotFoundError:
            self.logger.debug("No file %s to remove.", path)
            return False
        except OSError as e:
            self.logger.error("The file %s cannot be removed: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be removed ({e.strerror}).") from e
        self.logger.info("The file %s is removed: the shipped one applies again.", path.name)
        return True
