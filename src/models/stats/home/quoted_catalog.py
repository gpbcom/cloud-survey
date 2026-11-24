from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.stats.home.quoted_figure import QuotedFigure


class QuotedCatalog(BaseModel):
    """The figures a home market crawler reads.

    Attributes:
        figures (List[QuotedFigure]): The figures, each with its page and the words stating it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    figures: List[QuotedFigure] = Field(default_factory=list, description="The figures and their pages.")

    def pages(self) -> List[str]:
        """List the pages to read, each once, in the order of the catalogue.

        Returns:
            List[str]: The addresses.
        """
        return list(dict.fromkeys(figure.url for figure in self.figures))
