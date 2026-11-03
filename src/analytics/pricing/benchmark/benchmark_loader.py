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
from conf import PRICE_BENCHMARK_PATH
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig


class BenchmarkLoader:
    """Load the outside price sources the stored prices are benchmarked against.

    Attributes:
        logger (Logger): The loader logger.

    Notes:
        The file is `conf/prices/benchmark.yaml`.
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

    def load(self, path: Path = PRICE_BENCHMARK_PATH) -> BenchmarkConfig:
        """Read and validate the benchmark configuration.

        Args:
            path (Path): The configuration file.

        Returns:
            BenchmarkConfig: The sources, tolerances and series.

        Raises:
            PricingFileError: If the file cannot be read, is not valid YAML or is invalid.
        """
        self.logger.debug("Reading the price benchmark configuration %s.", path)
        try:
            with path.open(encoding="utf-8") as file:
                config = BenchmarkConfig.model_validate(yaml.safe_load(file) or {})
        except OSError as e:
            self.logger.error("The price benchmark configuration %s cannot be read: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except yaml.YAMLError as e:
            self.logger.error("The price benchmark configuration %s is not valid YAML.", path)
            raise PricingFileError(str(path), f"the file is not valid YAML ({e}).") from e
        except ValidationError as e:
            self.logger.error("The price benchmark configuration %s is invalid: %s", path, e.errors()[0]["msg"])
            raise PricingFileError(str(path), f"the configuration is invalid ({e.error_count()} errors).") from e
        if not config.sources:
            self.logger.warning("The price benchmark configuration %s names no source.", path)
        for source, settings in config.sources.items():
            self.logger.debug(
                "Benchmark source %s: %s, %d URLs, %d providers, sample %d, key %s.",
                source.value,
                settings.kind.value,
                len(settings.urls),
                len(settings.providers),
                settings.sample,
                settings.key_env or "none",
            )
        missing = [
            provider.value
            for provider in {
                provider for settings in config.sources.values() for provider in settings.providers.values()
            }
            if provider not in config.stored
        ]
        if missing:
            self.logger.warning(
                "No stored-price filter for %s: every on-demand hourly price of theirs is read.",
                ", ".join(sorted(missing)),
            )
        self.logger.debug(
            "Tolerances: same within %s %%, close within %s %%. %d sources not automatable.",
            config.same_pct,
            config.close_pct,
            len(config.not_automatable),
        )
        self.logger.info(
            "Price benchmark configuration read: %d sources, %d storage series, %d studies.",
            len(config.sources),
            len(config.storage_series),
            len(config.literature),
        )
        return config
