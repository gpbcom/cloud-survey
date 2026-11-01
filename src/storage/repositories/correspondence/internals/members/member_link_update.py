# First Party Imports.
from storage.repositories.internals.links.exclusion_update import ExclusionUpdate


class MemberLinkUpdate(ExclusionUpdate):
    """The columns of a member filed under its concept by hand.

    Attributes:
        role (str): Whether it is equivalent or partial (a `MemberRole` value).
        confidence (int): How sure the filing is, from 0 to 100.
    """

    role: str
    confidence: int
