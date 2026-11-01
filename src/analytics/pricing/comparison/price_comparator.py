from __future__ import annotations

# Standard Library Imports.
import re
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceModel, PriceSourceKind, PriceTerm
from models.pricing.comparison.comparison_catalog import ComparisonCatalog
from models.pricing.comparison.comparison_rules import ComparisonRules
from models.pricing.enums import ComparisonNameMode, ComparisonQualifier


class PriceComparator:
    """Read the priced item of a price from its texts: the comparison key shared by its prices across sources.

    Attributes:
        SEPARATOR (ClassVar[str]): The separator of the parts of a key.
        LONGEST (ClassVar[int]): The most characters of a key.
        PAGE_KINDS (ClassVar[FrozenSet[str]]): The sources whose prices are read from a page (a table row or a text
            label), named by their texts rather than by their instance type.
        COMMITTED (ClassVar[FrozenSet[str]]): The pricing models of a commitment.
        LABEL_NOISE (ClassVar[re.Pattern[str]]): The marks of a label that name nothing (footnote stars, `(new)`).
        SPACING (ClassVar[re.Pattern[str]]): The spaces and underscores of a name, written `-`.
        NOT_WORD (ClassVar[re.Pattern[str]]): The runs of characters of a label that are not letters nor digits.
        catalog (ComparisonCatalog): The rules of every provider.
        rules (Dict[CloudProvider, ComparisonRules]): The rules of each provider read so far, its own merged into
            the default ones.
        names (Dict[CloudProvider, List[re.Pattern[str]]]): The compiled name patterns of each provider.
        strips (Dict[CloudProvider, List[re.Pattern[str]]]): The compiled patterns removed from the names.
        rejects (Dict[CloudProvider, List[re.Pattern[str]]]): The compiled patterns of the names naming no item.
        vocabulary (Dict[CloudProvider, Dict[ComparisonQualifier, List[Tuple[str, List[re.Pattern[str]]]]]]): The
            compiled qualifier values of each provider, in their order of precedence.
        logger (Logger): The comparator logger.

    Notes:
        - A key is `name|engine|system|variant|commitment|term|unit`. The name is the first machine or plan name of
          the texts (`Standard_D2s_v3` and `D2s v3` are both `d2s-v3`), or the whole label for the providers whose
          items have no such name (`label` mode). A price without name has no key.
        - A page price is named by its row label and qualified by its table, column and row. An API price is named
          by its instance type (or its named attributes) and qualified by its operating system and attributes, its
          commitment and term coming from its pricing model and term.
        - The system meant when a page names none (`linux`) is written empty, so that a page's base price and the
          Linux price of an API compare.
    """

    SEPARATOR: ClassVar[str] = "|"
    LONGEST: ClassVar[int] = 300
    PAGE_KINDS: ClassVar[FrozenSet[str]] = frozenset(
        {PriceSourceKind.PAGE, PriceSourceKind.WAYBACK, PriceSourceKind.DOCS, PriceSourceKind.DOCUMENT, "commoncrawl"}
    )
    COMMITTED: ClassVar[FrozenSet[str]] = frozenset(
        {PriceModel.RESERVED, PriceModel.SAVINGS_PLAN, PriceModel.COMMITMENT}
    )
    LABEL_NOISE: ClassVar[re.Pattern[str]] = re.compile(r"\*+|†|\(new\)", re.I)
    SPACING: ClassVar[re.Pattern[str]] = re.compile(r"[\s_]+")
    NOT_WORD: ClassVar[re.Pattern[str]] = re.compile(r"[\W_]+")

    def __init__(self, catalog: ComparisonCatalog, logger: Optional[Logger] = None) -> None:
        """Initialize the comparator.

        Args:
            catalog (ComparisonCatalog): The rules of every provider.
            logger (Optional[Logger]): The comparator logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.catalog = catalog
        self.rules: Dict[CloudProvider, ComparisonRules] = {}
        self.names: Dict[CloudProvider, List[re.Pattern[str]]] = {}
        self.strips: Dict[CloudProvider, List[re.Pattern[str]]] = {}
        self.rejects: Dict[CloudProvider, List[re.Pattern[str]]] = {}
        self.vocabulary: Dict[CloudProvider, Dict[ComparisonQualifier, List[Tuple[str, List[re.Pattern[str]]]]]] = {}
        self.logger.debug("Price comparator ready: %d providers with their own rules.", len(catalog.providers))

    ############################
    # Internal Helpers Methods #
    ############################

    def _rules(self, provider: CloudProvider) -> ComparisonRules:
        """Get the rules of a provider, its own merged into the default ones, compiled once.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            ComparisonRules: Its rules.
        """
        known = self.rules.get(provider)
        if known is not None:
            return known
        merged = self.catalog.defaults
        own = self.catalog.providers.get(provider)
        if own is not None:
            fields = {name: getattr(own, name) for name in own.model_fields_set if name != "qualifiers"}
            qualifiers = dict(merged.qualifiers)
            for qualifier, values in own.qualifiers.items():
                qualifiers[qualifier] = {**values, **merged.qualifiers.get(qualifier, {})}
            merged = merged.model_copy(update={**fields, "qualifiers": qualifiers})
            self.logger.debug("Comparison rules of %s: %s overridden.", provider.value, ", ".join(own.model_fields_set))
        self.rules[provider] = merged
        self.names[provider] = [re.compile(pattern, re.I) for pattern in merged.name_patterns]
        self.strips[provider] = [re.compile(pattern, re.I) for pattern in merged.strip]
        self.rejects[provider] = [re.compile(pattern, re.I) for pattern in merged.reject]
        self.vocabulary[provider] = {
            qualifier: [
                (value, [re.compile(pattern, re.I) for pattern in patterns]) for value, patterns in values.items()
            ]
            for qualifier, values in merged.qualifiers.items()
        }
        if not merged.name_patterns and merged.name_mode is ComparisonNameMode.TOKEN:
            self.logger.warning("The comparison rules of %s have no name pattern: no price has a key.", provider.value)
        self.logger.info("Comparison rules of %s ready (%s names).", provider.value, merged.name_mode.value)
        return merged

    def _texts(self, attributes: Mapping[str, JsonValue], fields: Sequence[str]) -> List[str]:
        """Get the texts of some attributes, the empty and non-text ones left out.

        Args:
            attributes (Mapping[str, JsonValue]): The attributes of a price.
            fields (Sequence[str]): The attributes read, in order.

        Returns:
            List[str]: Their texts, in order.
        """
        return [value for field in fields if isinstance(value := attributes.get(field), str) and value.strip()]

    def _name(self, provider: CloudProvider, texts: Sequence[str], table: str) -> str:
        """Read the name of a priced item from its texts.

        Args:
            provider (CloudProvider): The provider.
            texts (Sequence[str]): The texts naming it, the closest first.
            table (str): The heading of its table, for a label named with its table.

        Returns:
            str: The normalised name, empty when none is read.
        """
        rules = self._rules(provider)
        for text in texts:
            cleaned = text
            for strip in self.strips[provider]:
                cleaned = strip.sub("", cleaned)
            if rules.name_mode is ComparisonNameMode.LABEL:
                label = self.NOT_WORD.sub("-", self.LABEL_NOISE.sub("", cleaned).casefold()).strip("-")
                if not label:
                    continue
                heading = self.NOT_WORD.sub("-", self.LABEL_NOISE.sub("", table).casefold()).strip("-")
                return f"{heading}/{label}" if rules.label_with_table and heading else label
            for pattern in self.names[provider]:
                for found in pattern.finditer(cleaned):
                    name = self.SPACING.sub("-", found.group(1).casefold()).strip("-.")
                    if not any(reject.fullmatch(name) for reject in self.rejects[provider]):
                        return name
        return ""

    def _qualifier(self, provider: CloudProvider, qualifier: ComparisonQualifier, texts: Sequence[str]) -> str:
        """Read a qualifier of a priced item from its texts: the first value stated.

        Args:
            provider (CloudProvider): The provider.
            qualifier (ComparisonQualifier): The qualifier read.
            texts (Sequence[str]): The texts qualifying it.

        Returns:
            str: The value, empty when no text states one.
        """
        for value, patterns in self.vocabulary[provider].get(qualifier, []):
            if any(pattern.search(text) for pattern in patterns for text in texts):
                return value
        return ""

    ############################
    # Publicly Exposed Methods #
    ############################

    def key(
        self,
        provider: CloudProvider,
        source_kind: str,
        unit: str,
        model: str,
        term: str,
        instance_type: Optional[str],
        os: Optional[str],
        attributes: Mapping[str, JsonValue],
    ) -> Optional[str]:
        """Get the comparison key of a price.

        Args:
            provider (CloudProvider): Its provider.
            source_kind (str): The kind of its source (a page price is named by its texts).
            unit (str): Its normalised unit.
            model (str): Its pricing model.
            term (str): Its commitment term.
            instance_type (Optional[str]): Its instance type, if any.
            os (Optional[str]): Its operating system, if any.
            attributes (Mapping[str, JsonValue]): Its attributes.

        Returns:
            Optional[str]: The key, `None` when no name is read from its texts.
        """
        rules = self._rules(provider)
        page = source_kind in self.PAGE_KINDS
        table = attributes.get("table")
        heading = table if isinstance(table, str) else ""
        if page:
            named = [text for text in (instance_type,) if text] + self._texts(attributes, rules.page_fields)
            qualifying = [text for text in (os,) if text] + self._texts(attributes, rules.page_qualifier_fields)
        else:
            named = [text for text in (instance_type,) if text] + self._texts(attributes, rules.name_fields)
            qualifying = [text for text in (os, instance_type) if text] + self._texts(
                attributes, rules.qualifier_fields
            )
        name = self._name(provider, named, heading)
        if not name:
            self.logger.debug("No item named in the %s price %s.", provider.value, named[:1])
            return None
        system = self._qualifier(provider, ComparisonQualifier.SYSTEM, qualifying)
        if system in rules.base_systems:
            system = ""
        if page:
            variant = self._qualifier(provider, ComparisonQualifier.VARIANT, qualifying)
            commitment = self._qualifier(provider, ComparisonQualifier.COMMITMENT, qualifying)
            period = self._qualifier(provider, ComparisonQualifier.TERM, qualifying) if commitment else ""
        else:
            spot = model == PriceModel.SPOT
            variant = "spot" if spot else self._qualifier(provider, ComparisonQualifier.VARIANT, qualifying)
            commitment = "committed" if model in self.COMMITTED else ""
            period = term if commitment and term != PriceTerm.NONE else ""
        parts = [
            name,
            self._qualifier(provider, ComparisonQualifier.ENGINE, qualifying),
            system,
            variant,
            commitment,
            period,
            unit,
        ]
        return self.SEPARATOR.join(parts)[: self.LONGEST]

    def page_region(self, provider: CloudProvider) -> Optional[str]:
        """Get the region a provider's pricing pages show by default.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            Optional[str]: The region, `None` when its prices are the same everywhere.
        """
        region = self.catalog.page_regions.get(provider)
        if region is None:
            self.logger.debug("The %s pricing pages show no region of their own.", provider.value)
        return region
