from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional

# Third Party Imports.
import yaml
from pydantic import ValidationError

# First Party Imports.
from conf import STATS_CHARTS_PATH
from crawler.exception import ChartCatalogFileError
from models.stats.charts.chart_catalog import ChartCatalog


class ChartCatalogLoader:
    """Load what the chart crawler reads (`conf/stats/synergy-charts.yaml`).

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

    def load(self, path: Path = STATS_CHARTS_PATH) -> ChartCatalog:
        """Read and validate the catalogue.

        Args:
            path (Path): The catalogue file.

        Returns:
            ChartCatalog: The charts and the figures stated in words.

        Raises:
            ChartCatalogFileError: If the file cannot be read, is not valid YAML or holds invalid entries.
        """
        try:
            with path.open(encoding="utf-8") as file:
                catalog = ChartCatalog.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The chart catalogue %s cannot be read: %s", path, e.strerror)
            raise ChartCatalogFileError(path, f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The chart catalogue %s is not valid YAML.", path)
            raise ChartCatalogFileError(path, f"the file is not valid YAML.\n{e}") from e
        except ValidationError as e:
            self.logger.error("The chart catalogue %s is invalid (%d errors).", path, e.error_count())
            raise ChartCatalogFileError(path, f"the content is invalid.\n{e}") from e
        self.logger.info(
            "Chart catalogue read: %d charts, %d stated figures.", len(catalog.charts), len(catalog.stated)
        )
        return catalog
