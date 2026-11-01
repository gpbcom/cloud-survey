# Standard Library Imports.
from typing import TypedDict


class RunParameters(TypedDict):
    """The parameters of a statement over the staged rows of a run.

    Attributes:
        run (str): The run identifier of the staged rows (a crawl, or a snapshot).
    """

    run: str
