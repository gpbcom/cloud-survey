from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Optional, Tuple

# Third Party Imports.
from langchain_core.messages import BaseMessage

from llm.base.base_task import BaseLLMTask

# First Party Imports.
from llm.chat_model_factory import ChatModelFactory
from llm.tasks.correspondence.correspondence_prompt import CorrespondencePrompt
from models.cloud.enums import CloudProvider
from models.configuration.llm.enums import LLMTask
from models.configuration.llm.llm_settings import LLMSettings
from models.configuration.llm.model.llm_configuration import LLMConfiguration
from models.correspondence.llm.concept_batch import ConceptBatch
from models.taxonomy.nodes.taxonomy import Taxonomy
from storage.storage import Storage


class ServiceMatcher(BaseLLMTask[ConceptBatch, CorrespondencePrompt, Optional[CloudProvider], Optional[int]]):
    """Group the equivalent catalogue services of the providers into service concepts, with the language model.

    Attributes:
        BATCH_LIMIT (ClassVar[int]): The largest number of services sent per call.
        UNLIMITED_CALLS (ClassVar[int]): The number of calls of a run given no limit.

    Notes:
        - The services are matched category by category (the taxonomy categories holding services of two providers
          at least): each call sends the services waiting to be matched with the concepts already found, so that a
          new service joins the concepts of its category.
        - A category is matched by one run at a time (an advisory lock): a run skips a category another one holds.
        - A failed call (or a service the answer forgets) is tried again by a later run, three times at most.
    """

    TASK: ClassVar[LLMTask] = LLMTask.SERVICE_CORRESPONDENCE
    UNCONFIGURED: ClassVar[str] = "their correspondences wait"
    BATCH_LIMIT: ClassVar[int] = 60
    UNLIMITED_CALLS: ClassVar[int] = 1_000_000

    def __init__(
        self,
        storage: Storage,
        settings: LLMSettings,
        factory: Optional[ChatModelFactory] = None,
        prompt: Optional[CorrespondencePrompt] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the matcher.

        Args:
            storage (Storage): The open storage.
            settings (LLMSettings): The language model settings.
            factory (Optional[ChatModelFactory]): The builder of the chat models.
            prompt (Optional[CorrespondencePrompt]): The writer of the prompts, of the project prompts by default.
            logger (Optional[Logger]): The matcher logger.
        """
        super().__init__(storage, settings, ConceptBatch, prompt if prompt else CorrespondencePrompt(), factory, logger)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _batch(self, cfg: LLMConfiguration, system: BaseMessage, taxonomy: Taxonomy, slug: str) -> Optional[int]:
        """Match the next services waiting in a category.

        Args:
            cfg (LLMConfiguration): The model.
            system (BaseMessage): The system prompt.
            taxonomy (Taxonomy): The stored taxonomy.
            slug (str): The category.

        Returns:
            Optional[int]: The number of services filed under concepts, `None` when no service waits any more or the
                call failed (the category is left for a later run).
        """
        repository = self.storage.correspondences
        await self._check_budget()
        bucket = await repository.bucket(slug, self.BATCH_LIMIT)
        if not bucket.pending:
            return None
        sent = [service.product_id for service in bucket.pending]
        message = self.prompt.batch(taxonomy, slug, bucket.concepts, bucket.pending)
        answer = await self._ask(cfg, system, message, f"the {len(sent)} services of {slug}")
        if isinstance(answer, Exception):
            await repository.release(slug, sent, str(answer))
            return None
        answered = sorted({member.id for concept in answer.concepts for member in concept.members} & set(sent))
        added = await repository.apply_answer(slug, answer.concepts, answered)
        missing = sorted(set(sent) - set(answered))
        if missing:
            await repository.release(slug, missing, "no answer for the service")
        self.logger.info(
            "%s: %d of %d services matched, %d filed under concepts.", slug, len(answered), len(sent), added
        )
        return added

    async def _match(
        self, cfg: LLMConfiguration, system: BaseMessage, taxonomy: Taxonomy, slug: str, calls: int
    ) -> Tuple[int, int]:
        """Match the services waiting in a category, under its lock.

        Args:
            cfg (LLMConfiguration): The model.
            system (BaseMessage): The system prompt.
            taxonomy (Taxonomy): The stored taxonomy.
            slug (str): The category.
            calls (int): The largest number of calls sent.

        Returns:
            Tuple[int, int]: The number of services filed under concepts, then of calls sent.
        """
        repository = self.storage.correspondences
        added, sent = 0, 0
        async with self.storage.database.connect() as connection:
            if not await repository.lock(connection, slug):
                self.logger.info("The category %s is matched by another run: skipped.", slug)
                return 0, 0
            try:
                while sent < calls:
                    done = await self._batch(cfg, system, taxonomy, slug)
                    sent += 1
                    if done is None:
                        break
                    added += done
            finally:
                await repository.unlock(connection, slug)
        return added, sent

    async def _work(
        self,
        cfg: LLMConfiguration,
        taxonomy: Taxonomy,
        system: BaseMessage,
        provider: Optional[CloudProvider],
        limit: Optional[int],
    ) -> int:
        """Match the services waiting in every category (or in the categories of a provider's waiting services).

        Args:
            cfg (LLMConfiguration): The model.
            taxonomy (Taxonomy): The stored taxonomy.
            system (BaseMessage): The system prompt.
            provider (Optional[CloudProvider]): Only the categories holding waiting services of this provider, every
                category when `None`.
            limit (Optional[int]): The largest number of calls sent, no limit when `None`.

        Returns:
            int: The number of services filed under concepts.
        """
        remaining = limit if limit is not None else self.UNLIMITED_CALLS
        added = 0
        for slug in await self.storage.correspondences.pending_buckets(provider):
            if remaining <= 0:
                break
            done, calls = await self._match(cfg, system, taxonomy, slug, remaining)
            added, remaining = added + done, remaining - calls
        self.logger.info("Service matching over: %d services filed under concepts.", added)
        return added

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, provider: Optional[CloudProvider] = None, limit: Optional[int] = None) -> int:
        """Match the services waiting in every category (or in the categories of a provider's waiting services).

        Args:
            provider (Optional[CloudProvider]): Only the categories holding waiting services of this provider (e.g.
                the one just crawled), every category when `None`.
            limit (Optional[int]): The largest number of calls sent, no limit when `None`.

        Returns:
            int: The number of services filed under concepts.

        Raises:
            LLMBudgetExceededError: If the budget is spent (the services matched so far are kept).
            LLMAccountError: If the provider refuses the account (the services matched so far are kept).
        """
        return await super().run(provider, limit)
