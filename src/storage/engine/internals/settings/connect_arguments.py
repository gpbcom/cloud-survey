# Standard Library Imports.
from typing import TypedDict

# First Party Imports.
from storage.engine.internals.settings.server_settings import ServerSettings


class ConnectArguments(TypedDict):
    """The arguments of the asyncpg connections of the pool.

    Attributes:
        server_settings (ServerSettings): The session settings.
        command_timeout (float): The longest a statement may run, in seconds.
    """

    server_settings: ServerSettings
    command_timeout: float
