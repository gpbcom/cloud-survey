from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from langchain_core.messages import BaseMessage

from llm.base.base_task import BaseLLMTask

# First Party Imports.
from llm.chat_model_factory import ChatModelFactory
from llm.tasks.taxonomy_prompt import TaxonomyPrompt
from models.cloud.categorized_item import CategorizedItem
from models.cloud.enums import CloudProvider
from models.configuration.llm.enums import LLMTask
from models.configuration.llm.llm_settings import LLMSettings
from models.configuration.llm.model.llm_configuration import LLMConfiguration
from models.storage.pages.stored_item import StoredItem
from models.taxonomy.llm.categorization_batch import CategorizationBatch
from models.taxonomy.nodes.taxonomy import Taxonomy
from storage.repositories.item_repository import ItemRepository
from storage.storage import Storage


class ItemClassifier(BaseLLMTask[CategorizationBatch, TaxonomyPrompt, Optional[CloudProvider], Optional[int]]):
    """File the items nothing else categorized (`other`) under taxonomy categories, with the language model.

    Notes:
        - This is the fifth rung of the categorization:
         the answers are kept until the content of an item changes,
          and never replace categories a person set.
        - Only categories which exist are kept
          (never `other`, never a domain): an item the model cannot file stays
          unclassified, for the Categories manager.
    """

    TASK: ClassVar[LLMTask] = LLMTask.ITEM_CLASSIFICATION
    UNCONFIGURED: ClassVar[str] = "the items stay unclassified"

    def __init__(
        self,
        storage: Storage,
        settings: LLMSettings,
        factory: Optional[ChatModelFactory] = None,
        prompt: Optional[TaxonomyPrompt] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the classifier.

        Args:
            storage (Storage): The open storage.
            settings (LLMSettings): The language model settings.
            factory (Optional[ChatModelFactory]): The builder of the chat models.
            prompt (Optional[TaxonomyPrompt]): The writer of the prompts, of the project prompts by default.
            logger (Optional[Logger]): The classifier logger.
        """
        super().__init__(
            storage, settings, CategorizationBatch, prompt if prompt else TaxonomyPrompt(), factory, logger
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _categories(self, answer: CategorizationBatch, taxonomy: Taxonomy) -> Dict[int, Tuple[List[str], List[str]]]:
        """Keep the known categories of each answer, with their domains.

        Args:
            answer (CategorizationBatch): The answer.
            taxonomy (Taxonomy): The stored taxonomy.

        Returns:
            Dict[int, Tuple[List[str], List[str]]]: The categories and domains of each item filed somewhere.
        """
        kept: Dict[int, Tuple[List[str], List[str]]] = {}
        for item in answer.items:
            slugs = taxonomy.ordered(slug for slug in item.slugs if taxonomy.is_category(slug) and slug != "other")
            if slugs:
                domains = taxonomy.ordered(domain for slug in slugs if (domain := taxonomy.domain_of(slug)))
                kept[item.id] = (slugs, domains)
        if len(kept) < len(answer.items):
            self.logger.debug(
                "%d of the %d answered items got no known category and stay unclassified.",
                len(answer.items) - len(kept),
                len(answer.items),
            )
        return kept

    async def _classify[T: CategorizedItem](
        self,
        cfg: LLMConfiguration,
        repository: ItemRepository[T],
        taxonomy: Taxonomy,
        system: BaseMessage,
        provider: Optional[CloudProvider],
        limit: Optional[int],
    ) -> int:
        """Classify the unclassified items of a repository, batch after batch.

        Args:
            cfg (LLMConfiguration): The model.
            repository (ItemRepository[T]): The products or the software.
            taxonomy (Taxonomy): The stored taxonomy.
            system (BaseMessage): The system prompt.
            provider (Optional[CloudProvider]): Only the items of a provider, every provider when `None`.
            limit (Optional[int]): The largest number of batches sent.

        Returns:
            int: The number of items filed under categories.
        """
        after, batches, changed = 0, 0, 0
        while limit is None or batches < limit:
            await self._check_budget()
            items: List[StoredItem[T]] = await repository.unclassified_batch(self.settings.batch_size, after, provider)
            if not items:
                break
            after, batches = items[-1].id, batches + 1
            batch = [(stored.id, stored.provider.value, stored.item) for stored in items]
            answer = await self._ask(cfg, system, self.prompt.items(batch), f"{len(items)} {repository.kind} items")
            if isinstance(answer, Exception):
                # The items stay under `other`: a later run sends them again.
                continue
            changed += await repository.apply_llm_categories(self._categories(answer, taxonomy))
        return changed

    async def _work(
        self,
        cfg: LLMConfiguration,
        taxonomy: Taxonomy,
        system: BaseMessage,
        provider: Optional[CloudProvider],
        limit: Optional[int],
    ) -> int:
        """Classify the unclassified products, then software.

        Args:
            cfg (LLMConfiguration): The model.
            taxonomy (Taxonomy): The stored taxonomy.
            system (BaseMessage): The system prompt.
            provider (Optional[CloudProvider]): Only the items of a provider, every provider when `None`.
            limit (Optional[int]): The largest number of batches sent per kind of items, all of them when `None`.

        Returns:
            int: The number of items filed under categories.
        """
        changed = await self._classify(cfg, self.storage.catalogues, taxonomy, system, provider, limit)
        changed += await self._classify(cfg, self.storage.marketplaces, taxonomy, system, provider, limit)
        self.logger.info("Item classification over: %d items categorized by the language model.", changed)
        return changed

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, provider: Optional[CloudProvider] = None, limit: Optional[int] = None) -> int:
        """Classify the unclassified products and software.

        Args:
            provider (Optional[CloudProvider]): Only the items of a provider (e.g. the one just crawled), every
                provider when `None`.
            limit (Optional[int]): The largest number of batches sent per kind of items, all of them when `None`.

        Returns:
            int: The number of items filed under categories.

        Raises:
            LLMBudgetExceededError: If the budget is spent (the items classified so far are kept).
            LLMAccountError: If the provider refuses the account (the items classified so far are kept).
        """
        return await super().run(provider, limit)
