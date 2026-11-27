from __future__ import annotations

# Standard Library Imports.
import hashlib
import json
from logging import Logger, getLogger
from pathlib import Path
from typing import List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue, ValidationError

# First Party Imports.
from analytics.pricing.exception import PricingFileError
from models.pricing.credibility.cost_reference import CostReference
from storage.storage import Storage

type ImportCount = Tuple[int, int]


class ReferenceImporter:
    """Write the reference costs of the use cases, collected from credible public sources, into the database.

    Attributes:
        logger (Logger): The importer logger.

    Notes:
        - The collected file (a JSON list, `docs/analysis/simulator-credibility.md`) is a staging file only: the
          references live in the `cost_references` table.
        - A reference's key is a hash of its use case, provider, region, method and first source: importing the
          same file again updates the references rather than adding them twice.
        - A reference of a provider the explorer does not follow (UK G-Cloud's Redcentric) is skipped, and said so.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the importer.

        Args:
            logger (Optional[Logger]): The importer logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, raw: JsonValue) -> str:
        """Get the key of a raw reference.

        Args:
            raw (JsonValue): The raw reference.

        Returns:
            str: A hash of its use case, provider, region, method and first source.
        """
        fields = raw if isinstance(raw, dict) else {}
        urls = fields.get("source_urls")
        first = urls[0] if isinstance(urls, list) and urls else ""
        parts = (fields.get("profile"), fields.get("provider"), fields.get("region"), fields.get("method"), first)
        text = "|".join(str(part) for part in parts)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]

    ############################
    # Publicly Exposed Methods #
    ############################

    def read(self, path: Path) -> Tuple[List[CostReference], List[str]]:
        """Read and validate a collected file.

        Args:
            path (Path): The JSON file.

        Returns:
            Tuple[List[CostReference], List[str]]: The references, and why each one skipped was skipped.

        Raises:
            PricingFileError: If the file cannot be read or is not a JSON list.
        """
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except OSError as e:
            self.logger.error("The reference file %s cannot be read: %s", path, e.strerror)
            raise PricingFileError(str(path), f"the file cannot be read ({e.strerror}).") from e
        except json.JSONDecodeError as e:
            self.logger.error("The reference file %s is not valid JSON.", path)
            raise PricingFileError(str(path), f"the file is not valid JSON ({e.msg}).") from e
        if not isinstance(raw, list):
            self.logger.error("The reference file %s is not a list.", path)
            raise PricingFileError(str(path), "the file is not a list of references.")
        references: List[CostReference] = []
        skipped: List[str] = []
        for entry in raw:
            try:
                fields = entry if isinstance(entry, dict) else {}
                references.append(CostReference.model_validate({**fields, "reference_key": self._key(entry)}))
            except ValidationError as e:
                reason = f"{str(entry)[:80]}…: {e.errors()[0]['msg']}"
                self.logger.warning("Reference skipped: %s", reason)
                skipped.append(reason)
        self.logger.info("%d references read from %s, %d skipped.", len(references), path.name, len(skipped))
        return references, skipped

    async def write(self, storage: Storage, references: List[CostReference]) -> ImportCount:
        """Write references, updating those already stored.

        Args:
            storage (Storage): The open storage.
            references (List[CostReference]): The references.

        Returns:
            ImportCount: The references created and updated.

        Raises:
            StorageError: If they cannot be written.
        """
        created = updated = 0
        for reference in references:
            if await storage.cost_references.read(reference.reference_key) is not None:
                await storage.cost_references.update(reference)
                updated += 1
            else:
                await storage.cost_references.create(reference)
                created += 1
        self.logger.info("Cost references written: %d created, %d updated.", created, updated)
        return created, updated
