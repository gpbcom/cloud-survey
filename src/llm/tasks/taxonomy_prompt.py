from __future__ import annotations

# Standard Library Imports.
import json
from typing import ClassVar, Dict, List, Sequence, Tuple, Union

# First Party Imports.
from llm.base.base_prompt import BasePrompt
from models.cloud.categorized_item import CategorizedItem
from models.configuration.llm.enums import LLMTask
from models.taxonomy.labels.source_label import SourceLabel
from models.taxonomy.nodes.taxonomy import Taxonomy

type PromptValue = Union[str, int, List[str]]


class TaxonomyPrompt(BasePrompt):
    """Write the prompts of the label translation and the item classification: the system prompt, then the batch.

    Attributes:
        DESCRIPTION_LIMIT (ClassVar[int]): The largest number of description characters sent per item.

    Notes:
        The system prompt is the task instructions followed by the whole taxonomy (every visible slug with its
        English path and description), so that the answers name existing slugs. The batch goes in the user message,
        as JSON.
    """

    DESCRIPTION_LIMIT: ClassVar[int] = 600

    ############################
    # Publicly Exposed Methods #
    ############################

    def system(self, task: LLMTask, taxonomy: Taxonomy) -> str:
        """Write the system prompt of a task.

        Args:
            task (LLMTask): The task.
            taxonomy (Taxonomy): The taxonomy the answers must name.

        Returns:
            str: The task instructions, then one line per visible node (`slug: Domain > Category: description`), the
                domains marked as such (`other` left out: the model never answers it).
        """
        lines: List[str] = []
        for domain in taxonomy.domains():
            if domain.hidden:
                continue
            lines.append(f"{domain.slug}: {domain.name_en} (domain): {domain.description_en}")
            for node in taxonomy.children(domain.slug):
                if not node.hidden:
                    lines.append(f"{node.slug}: {domain.name_en} > {node.name_en}: {node.description_en}")
        return f"{self.instructions(task)}\n\nTaxonomy (slug: path: description):\n" + "\n".join(lines)

    def labels(self, labels: Sequence[SourceLabel], seen: Dict[int, List[str]]) -> str:
        """Write the batch of a label translation.

        Args:
            labels (Sequence[SourceLabel]): The labels.
            seen (Dict[int, List[str]]): The providers each label was seen at (context), by identifier.

        Returns:
            str: The labels, as a JSON list of `{id, text, providers}`.
        """
        batch: List[Dict[str, PromptValue]] = [
            {"id": label.id, "text": label.text, "providers": seen.get(label.id, [])} for label in labels
        ]
        return json.dumps({"labels": batch}, ensure_ascii=False)

    def items(self, items: Sequence[Tuple[int, str, CategorizedItem]]) -> str:
        """Write the batch of an item classification.

        Args:
            items (Sequence[Tuple[int, str, CategorizedItem]]): The identifier, provider and item of each item.

        Returns:
            str: The items, as a JSON list of `{id, provider, name, description, labels}`.
        """
        batch: List[Dict[str, PromptValue]] = []
        for item_id, provider, item in items:
            name, description = item.name_and_description()
            batch.append(
                {
                    "id": item_id,
                    "provider": provider,
                    "name": name,
                    "description": description[: self.DESCRIPTION_LIMIT],
                    "labels": item.raw_labels(),
                }
            )
        return json.dumps({"items": batch}, ensure_ascii=False)
