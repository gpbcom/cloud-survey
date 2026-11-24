from __future__ import annotations

# Standard Library Imports.
from operator import attrgetter
from typing import ClassVar, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, field_validator

# First Party Imports.
from models.drivers.dynamics.correlation_point import CorrelationPoint
from models.drivers.enums import ProviderMetric


class CriterionEvolution(BaseModel):
    """How the correlation of a criterion with the target evolves over a time frame.

    Attributes:
        POINTS (ClassVar[TypeAdapter[List[CorrelationPoint]]]): Validates the raw points.
        criterion (ProviderMetric): The criterion.
        points (List[CorrelationPoint]): Its correlation at each quarter it can be computed, oldest first.
    """

    POINTS: ClassVar[TypeAdapter[List[CorrelationPoint]]] = TypeAdapter(List[CorrelationPoint])

    model_config = ConfigDict(frozen=True)

    criterion: ProviderMetric = Field(description="The criterion.")
    points: List[CorrelationPoint] = Field(default_factory=list, description="Its correlation at each quarter.")

    @field_validator("points", mode="before")
    def validate_points(cls, value: JsonValue) -> List[CorrelationPoint]:
        """Validate the raw points: valid correlations, put oldest first.

        Args:
            value (JsonValue): The raw points.

        Returns:
            List[CorrelationPoint]: The points, ordered by quarter.

        Raises:
            ValidationError: If a point is not a valid correlation.
        """
        return sorted(cls.POINTS.validate_python(value), key=attrgetter("period"))
