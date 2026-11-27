from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Optional

# Third Party Imports.
from langchain_core.messages import BaseMessage

from llm.base.base_task import BaseLLMTask

# First Party Imports.
from llm.chat_model_factory import ChatModelFactory
from llm.tasks.taxonomy_prompt import TaxonomyPrompt
from models.configuration.llm.enums import LLMTask
from models.configuration.llm.llm_settings import LLMSettings
from models.configuration.llm.model.llm_configuration import LLMConfiguration
from models.taxonomy.llm.translation_batch import TranslationBatch
from models.taxonomy.nodes.taxonomy import Taxonomy
from storage.storage import Storage


class LabelTranslator(BaseLLMTask[TranslationBatch, TaxonomyPrompt, Optional[int]]):
    """Translate the pending source labels with the language model, and link them to the taxonomy.

    Notes:
        - The labels are claimed by batches (`batch_size` of the settings): concurrent runs never translate the same
          label, and a batch whose call fails is released with its error, retried by a later run (three attempts).
        - The answers never overwrite what a person set, and the items of the translated labels (and of their aliases)
          are categorized again.
    """

    TASK: ClassVar[LLMTask] = LLMTask.LABEL_TRANSLATION
    UNCONFIGURED: ClassVar[str] = "the labels wait in the Categories manager"

    def __init__(
        self,
        storage: Storage,
        settings: LLMSettings,
        factory: Optional[ChatModelFactory] = None,
        prompt: Optional[TaxonomyPrompt] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the translator.

        Args:
            storage (Storage): The open storage.
            settings (LLMSettings): The language model settings.
            factory (Optional[ChatModelFactory]): The builder of the chat models.
            prompt (Optional[TaxonomyPrompt]): The writer of the prompts, of the project prompts by default.
            logger (Optional[Logger]): The translator logger.
        """
        super().__init__(storage, settings, TranslationBatch, prompt if prompt else TaxonomyPrompt(), factory, logger)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _batch(self, cfg: LLMConfiguration, taxonomy: Taxonomy, system: BaseMessage) -> Optional[int]:
        """Claim, translate and write a batch of pending labels.

        Args:
            cfg (LLMConfiguration): The model.
            taxonomy (Taxonomy): The stored taxonomy.
            system (BaseMessage): The system prompt.

        Returns:
            Optional[int]: The number of labels translated, `None` when no label is pending any more.
        """
        await self._check_budget()
        labels = await self.storage.labels.claim_pending(self.settings.batch_size)
        if not labels:
            return None
        ids = [label.id for label in labels]
        seen = await self.storage.labels.seen_at(ids)
        answer = await self._ask(cfg, system, self.prompt.labels(labels, seen), f"{len(ids)} labels")
        if isinstance(answer, Exception):
            await self.storage.labels.release(ids, str(answer))
            return 0
        answered = [translation for translation in answer.labels if translation.id in set(ids)]
        slugs = {node.slug for node in taxonomy.nodes if not node.hidden}
        affected = await self.storage.labels.apply_translations(answered, slugs)
        missing = sorted(set(ids) - {translation.id for translation in answered})
        if missing:
            await self.storage.labels.release(missing, "no answer for the label")
        await self.storage.recategorize(label_ids=affected)
        self.logger.info("%d of %d labels translated.", len(answered), len(ids))
        return len(answered)

    async def _work(self, cfg: LLMConfiguration, taxonomy: Taxonomy, system: BaseMessage, limit: Optional[int]) -> int:
        """Translate the pending labels, batch after batch.

        Args:
            cfg (LLMConfiguration): The model.
            taxonomy (Taxonomy): The stored taxonomy.
            system (BaseMessage): The system prompt.
            limit (Optional[int]): The largest number of batches sent, every pending label when `None`.

        Returns:
            int: The number of labels translated.
        """
        translated, batches = 0, 0
        while limit is None or batches < limit:
            done = await self._batch(cfg, taxonomy, system)
            if done is None:
                break
            translated += done
            batches += 1
        self.logger.info("Label translation over: %d labels translated in %d batches.", translated, batches)
        return translated

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, limit: Optional[int] = None) -> int:
        """Translate the pending labels, batch after batch.

        Args:
            limit (Optional[int]): The largest number of batches sent, every pending label when `None`.

        Returns:
            int: The number of labels translated.

        Raises:
            LLMBudgetExceededError: If the budget is spent (the labels translated so far are kept).
            LLMAccountError: If the provider refuses the account (the labels translated so far are kept).
        """
        return await super().run(limit)
