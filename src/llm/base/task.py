from __future__ import annotations

# Standard Library Imports.
from abc import ABC, abstractmethod
from logging import Logger, getLogger
from typing import ClassVar, Generic, List, Optional, TypeVar, TypeVarTuple, Union

# Third Party Imports.
from langchain_core.messages import BaseMessage, HumanMessage
from pydantic import BaseModel

from llm.base.prompt import BasePrompt

# First Party Imports.
from llm.chat_model_factory import ChatModelFactory
from llm.exception import CALL_ERRORS, LLMAccountError, LLMResponseError
from llm.usage_meter import UsageMeter
from models.configuration.llm.enums import LLMTask
from models.configuration.llm.model.llm_configuration import LLMConfiguration
from models.configuration.llm.settings import LLMSettings
from models.taxonomy.nodes.taxonomy import Taxonomy
from storage.storage import Storage

# The structured answer of one call (e.g. `TranslationBatch`).
Answer = TypeVar("Answer", bound=BaseModel)
# The writer of the task's prompts (e.g. `TaxonomyPrompt`).
Prompt = TypeVar("Prompt", bound=BasePrompt)
# The types of the arguments narrowing a run (e.g. the provider, the largest number of calls), in `run`'s order.
Scope = TypeVarTuple("Scope")


class BaseLLMTask(ABC, Generic[Answer, Prompt, *Scope]):  # noqa: UP046 (explicit TypeVar and TypeVarTuple)
    """The base of the language model tasks: send the work batch after batch, under the budget, and write the answers.

    Attributes:
        TASK (ClassVar[LLMTask]): The routing task of the calls.
        UNCONFIGURED (ClassVar[str]): What becomes of the work when no model is configured, for the log.
        storage (Storage): The open storage.
        settings (LLMSettings): The language model settings.
        answer (type[Answer]): The pydantic model of an answer.
        prompt (Prompt): The writer of the prompts.
        factory (ChatModelFactory): The builder of the chat models.
        meter (UsageMeter): The pricer of the calls, keeping them under the budget.
        logger (Logger): The task logger.

    Notes:
        - A task names its answer, its prompt writer and the types of its run arguments as the type arguments, e.g.
          `BaseLLMTask[TranslationBatch, TaxonomyPrompt, Optional[int]]` for the label translation, run with the
          largest number of batches.
        - `run` reads the model, the taxonomy and the system prompt once, then hands them to `_work`, which sends the
          batches. Nothing is sent without a configured model: the run then does nothing and returns 0.
        - Every call is recorded with its tokens and cost, and the budget is checked before each batch.
        - A failed call (`CALL_ERRORS`) skips its batch, which `_work` leaves for a later run. An account the provider
          refuses (`LLMAccountError`) stops the task, since every next call would fail the same way.
    """

    TASK: ClassVar[LLMTask]
    UNCONFIGURED: ClassVar[str]

    def __init__(
        self,
        storage: Storage,
        settings: LLMSettings,
        answer: type[Answer],
        prompt: Prompt,
        factory: Optional[ChatModelFactory] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the task.

        Args:
            storage (Storage): The open storage.
            settings (LLMSettings): The language model settings.
            answer (type[Answer]): The pydantic model of an answer.
            prompt (Prompt): The writer of the prompts.
            factory (Optional[ChatModelFactory]): The builder of the chat models.
            logger (Optional[Logger]): The task logger, the one of the task's module by default.
        """
        self.logger = logger if logger else getLogger(type(self).__module__)
        self.storage = storage
        self.settings = settings
        self.answer = answer
        self.prompt = prompt
        self.factory = factory if factory else ChatModelFactory(self.logger)
        self.meter = UsageMeter(settings.llm_budget, self.logger)
        self.logger.debug("Language model task %s ready.", self.TASK.value)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _check_budget(self) -> None:
        """Refuse the next batch once the budget is spent.

        Raises:
            LLMBudgetExceededError: If the ceiling is reached and enforced.
        """
        self.meter.check(await self.storage.llm_usage.spent(self.settings.llm_budget.currency))

    async def _call(self, cfg: LLMConfiguration, messages: List[BaseMessage]) -> Answer:
        """Send a batch, record its usage and read the answer.

        Args:
            cfg (LLMConfiguration): The model.
            messages (List[BaseMessage]): The system prompt and the batch.

        Returns:
            Answer: The answer.

        Raises:
            LLMResponseError: If the answer is not of the expected shape.
        """
        result = await self.factory.structured(cfg, self.answer).ainvoke(messages)
        outcome = result if isinstance(result, dict) else {}
        usage = getattr(outcome.get("raw"), "usage_metadata", None)
        cost, tokens = self.meter.cost(cfg, usage), self.meter.tokens(usage)
        currency = self.settings.llm_budget.currency
        await self.storage.llm_usage.record(self.TASK.value, cfg.provider.value, cfg.model_name, tokens, cost, currency)
        parsed = outcome.get("parsed")
        if not isinstance(parsed, self.answer):
            error = outcome.get("parsing_error")
            self.logger.error("The %s answer cannot be read: %s", self.TASK.value, error)
            raise LLMResponseError(self.TASK.value, f"unexpected answer ({error})")
        return parsed

    async def _ask(self, cfg: LLMConfiguration, system: BaseMessage, batch: str, sent: str) -> Union[Answer, Exception]:
        """Send a batch, telling a failed call (returned, to leave the batch for a later run) from a refused account.

        Args:
            cfg (LLMConfiguration): The model.
            system (BaseMessage): The system prompt.
            batch (str): The user message: the batch to answer.
            sent (str): What the batch holds, for the log (e.g. `2 labels`).

        Returns:
            Union[Answer, Exception]: The answer, else the error of the failed call: the caller leaves its batch for a
                later run.

        Raises:
            LLMAccountError: If the provider refuses the account: the task stops.
        """
        try:
            return await self._call(cfg, [system, HumanMessage(content=batch)])
        except CALL_ERRORS as e:
            if LLMAccountError(self.TASK.value, str(e)).refuses(e):
                self.logger.error("%s: the provider refuses the account, the task stops: %s", self.TASK.value, e)
                raise LLMAccountError(self.TASK.value, str(e)) from e
            self.logger.warning("%s: the call on %s failed, left for a later run: %s", self.TASK.value, sent, e)
            return e

    @abstractmethod
    async def _work(self, cfg: LLMConfiguration, taxonomy: Taxonomy, system: BaseMessage, *scope: *Scope) -> int:
        """Send the batches of a run and write their answers.

        Args:
            cfg (LLMConfiguration): The model.
            taxonomy (Taxonomy): The stored taxonomy.
            system (BaseMessage): The system prompt.
            *scope (*Scope): The arguments narrowing the run, as given to `run`.

        Returns:
            int: The number of records the answers changed.
        """

    ############################
    # Publicly Exposed Methods #
    ############################

    def is_configured(self) -> bool:
        """Tell whether a model answers the task.

        Returns:
            bool: Whether the task has a model with its API key.
        """
        return self.settings.is_configured(self.TASK)

    async def run(self, *scope: *Scope) -> int:
        """Run the task: send its batches to the model and write the answers.

        Args:
            *scope (*Scope): The arguments narrowing the run (each task documents its own).

        Returns:
            int: The number of records the answers changed, 0 when no model is configured.

        Raises:
            LLMBudgetExceededError: If the budget is spent (the answers written so far are kept).
            LLMAccountError: If the provider refuses the account (the answers written so far are kept).
        """
        cfg = self.settings.configuration(self.TASK)
        if cfg is None:
            self.logger.info("No language model answers %s: %s.", self.TASK.value, self.UNCONFIGURED)
            return 0
        taxonomy = await self.storage.taxonomy.list()
        system = self.factory.system_message(cfg, self.prompt.system(self.TASK, taxonomy))
        return await self._work(cfg, taxonomy, system, *scope)
