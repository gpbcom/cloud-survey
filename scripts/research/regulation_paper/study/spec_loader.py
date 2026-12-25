from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Optional, Type, TypeVar

# Third Party Imports.
import yaml
from pydantic import BaseModel, ValidationError

# First Party Imports.
from scripts.research.regulation_paper.study.spec_error import SpecError

Spec = TypeVar("Spec", bound=BaseModel)


class SpecLoader:
    """Read a study file: the claims, the offers priced at each provider or the providers' names and colours.

    Attributes:
        FOLDER (ClassVar[Path]): The study's configuration folder, where the three files sit.
        CLAIMS_PATH (ClassVar[Path]): The paper's claims, figures and dated events.
        OFFERS_PATH (ClassVar[Path]): The internet egress and object storage offers of each provider.
        PROVIDERS_PATH (ClassVar[Path]): The display name and colour of each provider.
        logger (Logger): The loader logger.
    """

    FOLDER: ClassVar[Path] = Path(__file__).parents[1] / "conf"
    CLAIMS_PATH: ClassVar[Path] = FOLDER / "claims.yaml"
    OFFERS_PATH: ClassVar[Path] = FOLDER / "offers.yaml"
    PROVIDERS_PATH: ClassVar[Path] = FOLDER / "providers.yaml"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            logger (Optional[Logger]): The loader logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self, model: Type[Spec], path: Path) -> Spec:
        """Read a study file.

        Args:
            model (Type[Spec]): The model the file describes.
            path (Path): The file.

        Returns:
            Spec: What the file describes.

        Raises:
            SpecError: If the file cannot be read or does not describe the model.
        """
        self.logger.info("Read a study file (path=%s).", path)
        try:
            spec = model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (OSError, yaml.YAMLError, ValidationError) as e:
            self.logger.error("%s cannot be read: %s", path, e)
            raise SpecError(f"{path} cannot be read: {e}") from e
        self.logger.debug("%s read from %s.", model.__name__, path)
        return spec
