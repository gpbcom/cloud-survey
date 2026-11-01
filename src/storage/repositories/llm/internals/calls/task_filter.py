# Standard Library Imports.
from typing import List, TypedDict


class TaskFilter(TypedDict):
    """The tasks kept by a listing of the language model calls.

    Attributes:
        task (List[str]): The tasks kept, every one when empty.
    """

    task: List[str]
