from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.stats.charts.chart_spec import ChartSpec
from models.stats.charts.stated_share import StatedShare


class ChartCatalog(BaseModel):
    """What the chart crawler reads: the charts, and the figures stated in words in older releases.

    Attributes:
        charts (List[ChartSpec]): The charts and their calibration.
        stated (List[StatedShare]): The figures stated in words.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    charts: List[ChartSpec] = Field(default_factory=list, description="The charts and their calibration.")
    stated: List[StatedShare] = Field(default_factory=list, description="The figures stated in words.")

    def articles(self) -> List[str]:
        """List the articles to read, each once, in the order of the catalogue.

        Returns:
            List[str]: The slugs.
        """
        slugs = [chart.article for chart in self.charts] + [entry.article for entry in self.stated]
        return list(dict.fromkeys(slugs))
