from __future__ import annotations

# Standard Library Imports.
import os
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional

# First Party Imports.
from conf import ENV_FILE_PATH


class EnvFileLoader:
    """Read the `KEY=value` lines of the project's `.env` file into the environment (the API keys).

    Attributes:
        PATH_VARIABLE (ClassVar[str]): The environment variable naming another file (the tests name a missing one).
        path (Path): The file read, `.env` at the root of the project unless `PATH_VARIABLE` names another.
        logger (Logger): The loader logger.

    Notes:
        - A variable already set in the environment wins over the file, and an empty value sets nothing: the file
          fills only what the shell left unset.
        - Blank lines and `#` comments are skipped, an `export ` prefix and quotes around the value are removed.
        - Only the names of the variables are logged, never their values.
    """

    PATH_VARIABLE: ClassVar[str] = "CRAWLER_ENV_FILE"

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            logger (Optional[Logger]): The loader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        named = os.getenv(self.PATH_VARIABLE, "").strip()
        self.path = Path(named) if named else ENV_FILE_PATH

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self) -> List[str]:
        """Set the variables of the file the environment does not set yet.

        Returns:
            List[str]: The names of the variables set from the file.
        """
        if not self.path.is_file():
            self.logger.debug("No environment file at %s.", self.path)
            return []
        loaded: List[str] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            text = line.strip().removeprefix("export ").strip()
            name, separator, value = text.partition("=")
            name, value = name.strip(), value.strip()
            if text.startswith("#") or not separator or not name:
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if not value or os.environ.get(name):
                self.logger.debug("%s is left as the environment sets it.", name)
                continue
            os.environ[name] = value
            loaded.append(name)
        self.logger.info("%d variables read from %s: %s.", len(loaded), self.path, ", ".join(loaded) or "none")
        return loaded
