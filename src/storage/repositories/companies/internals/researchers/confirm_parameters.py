# Standard Library Imports.
from typing import List, TypedDict


class ConfirmParameters(TypedDict):
    """The parameters of the statements confirming the researchers of some companies.

    Attributes:
        companies (List[str]): The companies whose researchers are confirmed.
        years (int): The profile years at the company confirming a member.
        papers (int): The stored papers signed with the company confirming a member.
    """

    companies: List[str]
    years: int
    papers: int
