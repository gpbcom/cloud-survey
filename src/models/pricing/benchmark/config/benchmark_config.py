from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.literature_figure import LiteratureFigure
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.config.storage_series_map import StorageSeriesMap
from models.pricing.benchmark.config.stored_filter import StoredFilter
from models.pricing.enums import BenchmarkSource
from models.pricing.exception import InvalidPricingValueError


class BenchmarkConfig(BaseModel):
    """The benchmark of the stored prices against the outside sources (`conf/prices/benchmark.yaml`).

    Attributes:
        same_pct (Decimal): The largest difference of a price called the same, in percent.
        close_pct (Decimal): The largest difference of a price called close, in percent.
        outliers (int): The farthest prices listed per source.
        delay_ms (int): The wait between two requests to a source.
        timeout_s (int): The longest wait for an answer.
        retries (int): The requests sent again after a busy answer (HTTP 429 or 503).
        retry_s (int): The first wait before sending a request again, doubled each time (unless the source says
            how long in `Retry-After`).
        cache_dir (str): Where the files read are kept for the day, under the repository.
        output_dir (str): Where the matched prices are written as CSV.
        user_agent (str): How the requests name the benchmark.
        sources (Dict[BenchmarkSource, ReferenceSourceConfig]): The sources.
        stored (Dict[CloudProvider, StoredFilter]): Which stored prices are each provider's on-demand instance
            prices.
        storage_series (List[StorageSeriesMap]): The datahub series and their stored prices.
        literature (List[LiteratureFigure]): The yearly changes of the studies.
        not_automatable (Dict[str, str]): The sources no script can read, with the reason.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    same_pct: Decimal = Field(default=Decimal("0.5"), ge=0, le=100, description="The same tolerance.")
    close_pct: Decimal = Field(default=Decimal(5), ge=0, le=100, description="The close tolerance.")
    outliers: int = Field(default=10, ge=0, le=100, description="The farthest prices listed per source.")
    delay_ms: int = Field(default=1000, ge=0, le=60000, description="The wait between two requests.")
    timeout_s: int = Field(default=300, ge=1, le=3600, description="The longest wait for an answer.")
    retries: int = Field(default=4, ge=0, le=10, description="The requests sent again after a busy answer.")
    retry_s: int = Field(default=10, ge=1, le=600, description="The first wait before sending again.")
    cache_dir: str = Field(default="output/benchmark/cache", min_length=1, description="The day's cache.")
    output_dir: str = Field(default="output/benchmark", min_length=1, description="Where the CSV is written.")
    user_agent: str = Field(
        default="poc-crawler price benchmark", min_length=1, max_length=200, description="The agent."
    )
    sources: Dict[BenchmarkSource, ReferenceSourceConfig] = Field(default_factory=dict, description="The sources.")
    stored: Dict[CloudProvider, StoredFilter] = Field(default_factory=dict, description="The stored prices.")
    storage_series: List[StorageSeriesMap] = Field(default_factory=list, description="The storage series.")
    literature: List[LiteratureFigure] = Field(default_factory=list, description="The studies' changes.")
    not_automatable: Dict[str, str] = Field(default_factory=dict, description="The sources no script reads.")

    @field_validator("close_pct", mode="before")
    def validate_close_pct(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw close tolerance: a number not below the same one.

        Args:
            value (JsonValue): The raw close tolerance.
            info (ValidationInfo): The fields validated before (the same tolerance).

        Returns:
            JsonValue: The checked tolerance.

        Raises:
            InvalidPricingValueError: If it is not a number, or is below the same tolerance.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise InvalidPricingValueError("close tolerance", repr(value), "a number of percent")
        try:
            close = Decimal(str(value))
        except ArithmeticError as e:
            raise InvalidPricingValueError("close tolerance", repr(value), "a number of percent") from e
        same = info.data.get("same_pct")
        if isinstance(same, Decimal) and close < same:
            raise InvalidPricingValueError("close tolerance", str(value), f"at least the same tolerance {same}")
        return value

    @field_validator("cache_dir", "output_dir", mode="before")
    def validate_directory(cls, value: JsonValue) -> JsonValue:
        """Validate a raw directory: relative to the repository, without parent steps.

        Args:
            value (JsonValue): The raw directory.

        Returns:
            JsonValue: The checked directory.

        Raises:
            InvalidPricingValueError: If it is not a path, is absolute or goes up a directory.
        """
        if not isinstance(value, str) or value.startswith("/") or ".." in value.split("/"):
            raise InvalidPricingValueError("benchmark directory", repr(value), "a path inside the repository")
        return value

    @field_validator("not_automatable", mode="before")
    def validate_not_automatable(cls, value: JsonValue) -> JsonValue:
        """Validate the sources no script reads: a reason of 1 to 400 characters for each.

        Args:
            value (JsonValue): The raw reason of each source.

        Returns:
            JsonValue: The checked reasons.

        Raises:
            InvalidPricingValueError: If it is not a mapping, or a reason is empty or too long.
        """
        if not isinstance(value, dict):
            raise InvalidPricingValueError("sources not automatable", repr(value), "a mapping of sources to reasons")
        for reason in value.values():
            if not isinstance(reason, str) or not 0 < len(reason.strip()) <= 400:
                raise InvalidPricingValueError("reason", repr(reason), "a sentence of 1 to 400 characters")
        return value
