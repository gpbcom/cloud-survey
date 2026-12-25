from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import Optional

# Third Party Imports.
import yaml
from pydantic import ValidationError

# First Party Imports.
from conf import TAXONOMY_PROMPTS_PATH
from llm.exception import LLMConfigurationFileError
from models.configuration.llm.enums import LLMTask
from models.configuration.llm.model.prompt_set import PromptSet
from models.taxonomy.nodes.taxonomy import Taxonomy


class BasePrompt:
    """The base of the prompt writers of the language model tasks: the instructions of every task, read once.

    Attributes:
        prompts (PromptSet): The instructions of the tasks.
        logger (Logger): The writer logger.

    Notes:
        - The system prompt is the same from one call to the next, so the provider caches it: what changes from one
          call to the next (the batch) goes in the user message, written by each writer's own methods.
        - By default the system prompt is the task's instructions alone. A writer whose answers name the taxonomy
          appends it in `system`.
    """

    def __init__(self, path: Path = TAXONOMY_PROMPTS_PATH, logger: Optional[Logger] = None) -> None:
        """Read the instructions of the tasks.

        Args:
            path (Path): The prompts file.
            logger (Optional[Logger]): The writer logger, the one of the writer's module by default.

        Raises:
            LLMConfigurationFileError: If the prompts cannot be read.
        """
        self.logger = logger if logger else getLogger(type(self).__module__)
        try:
            self.prompts = PromptSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        except (OSError, yaml.YAMLError, ValidationError) as e:
            self.logger.error("The prompts %s cannot be read: %s", path, e)
            raise LLMConfigurationFileError(path, f"the prompts cannot be read ({e})") from e
        self.logger.debug("Prompts read from %s.", path)

    ############################
    # Publicly Exposed Methods #
    ############################

    def instructions(self, task: LLMTask) -> str:
        """Get the instructions of a task.

        Args:
            task (LLMTask): The task.

        Returns:
            str: Its instructions, as written in the prompts file.
        """
        match task:
            case LLMTask.LABEL_TRANSLATION:
                return self.prompts.label_translation
            case LLMTask.ITEM_CLASSIFICATION:
                return self.prompts.item_classification
            case LLMTask.SERVICE_CORRESPONDENCE:
                return self.prompts.service_correspondence

    def system(self, task: LLMTask, taxonomy: Taxonomy) -> str:
        """Write the system prompt of a task.

        Args:
            task (LLMTask): The task.
            taxonomy (Taxonomy): The stored taxonomy, for the writers whose answers name it.

        Returns:
            str: The instructions of the task.
        """
        return self.instructions(task)
