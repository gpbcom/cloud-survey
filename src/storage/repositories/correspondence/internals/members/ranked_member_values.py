# First Party Imports.
from storage.repositories.correspondence.internals.members.member_values import MemberValues


class RankedMemberValues(MemberValues):
    """The values of a `concept_members` row with its role.

    Attributes:
        role (str): Whether the service does what the concept stands for, or part of it (a `MemberRole` value).
    """

    role: str
