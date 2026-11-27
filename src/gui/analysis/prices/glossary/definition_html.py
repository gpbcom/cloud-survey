from __future__ import annotations

# Standard Library Imports.
import html
import re
from logging import Logger, getLogger
from typing import List, Optional

# First Party Imports.
from gui.theme import Theme
from models.pricing.glossary.indicator_definition import IndicatorDefinition
from models.pricing.glossary.scale_band import ScaleBand


class DefinitionHtml:
    """Write the definition of a price indicator as rich text: its formula coloured, how to read it, its scale.

    Attributes:
        theme (Theme): The application theme (the colours of the terms and of the readings).
        logger (Logger): The writer logger.

    Notes:
        - Each term of the formula takes a colour (`Theme.TERM_COLORS`), the same in the formula and in its
          explanation, so that the eye links them.
        - The scale shows each band in the colour of its reading (`Theme.TONE_COLORS`), the band of a value hovered
          marked.
        - The popover (`tooltip`) is the short form: formula, terms, reading and scale. The glossary (`page`) adds
          the meaning, an example and the pitfalls.
    """

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The writer logger.
        """
        self.theme = theme
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _color(self, index: int) -> str:
        """Get the colour of a term.

        Args:
            index (int): The term's position in the definition.

        Returns:
            str: Its colour.
        """
        return self.theme.TERM_COLORS[index % len(self.theme.TERM_COLORS)]

    def _bound(self, band: ScaleBand, before: Optional[ScaleBand]) -> str:
        """Describe the values of a band.

        Args:
            band (ScaleBand): The band.
            before (Optional[ScaleBand]): The band before it, if any.

        Returns:
            str: E.g. `0.95 to 1.05`, `< 0.95` or `≥ 1.05`.
        """
        low = before.upto if before is not None else None
        if low is None and band.upto is not None:
            return f"&lt; {band.upto:g}"
        if band.upto is None:
            return f"≥ {low:g}" if low is not None else "any value"
        return f"{low:g} to {band.upto:g}"

    def _scale(self, definition: IndicatorDefinition, value: Optional[float]) -> str:
        """Write the scale of a definition as a table, the band of a value marked.

        Args:
            definition (IndicatorDefinition): The definition.
            value (Optional[float]): The value hovered, if any.

        Returns:
            str: The table, empty without scale.
        """
        if not definition.scale:
            return ""
        marked = definition.band(value)
        rows: List[str] = []
        for index, band in enumerate(definition.scale):
            color = self.theme.TONE_COLORS[band.tone]
            mark = " ◀ this value" if band is marked else ""
            bound = self._bound(band, definition.scale[index - 1] if index else None)
            rows.append(
                f"<tr><td style='color:{color}'>■</td><td>{bound}</td>"
                f"<td style='color:{color}'><b>{html.escape(band.label)}</b>{mark}</td></tr>"
            )
        return "<p><b>Scale</b></p><table cellspacing='4'>" + "".join(rows) + "</table>"

    ############################
    # Publicly Exposed Methods #
    ############################

    def formula(self, definition: IndicatorDefinition) -> str:
        """Write a formula, each term in its colour.

        Args:
            definition (IndicatorDefinition): The definition.

        Returns:
            str: The formula as rich text.
        """
        text = html.escape(definition.formula)
        absent = [term.symbol for term in definition.terms if term.symbol not in definition.formula]
        if absent:
            self.logger.warning("The formula of %s does not show the terms %s.", definition.key, ", ".join(absent))
        symbols = sorted(enumerate(definition.terms), key=lambda pair: -len(pair[1].symbol))
        if not symbols:
            return f"<code>{text}</code>"
        alternatives = "|".join(re.escape(html.escape(term.symbol)) for _, term in symbols)
        pattern = re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)")
        colors = {html.escape(term.symbol): self._color(index) for index, term in symbols}
        coloured = pattern.sub(lambda match: f"<b style='color:{colors[match.group(0)]}'>{match.group(0)}</b>", text)
        return f"<code style='font-size:110%'>{coloured}</code>"

    def terms(self, definition: IndicatorDefinition) -> str:
        """Write the terms of a formula, each in its colour.

        Args:
            definition (IndicatorDefinition): The definition.

        Returns:
            str: The list of the terms, empty without terms.
        """
        if not definition.terms:
            return ""
        items = "".join(
            f"<li><b style='color:{self._color(index)}'>{html.escape(term.symbol)}</b>: "
            f"{html.escape(term.meaning)}</li>"
            for index, term in enumerate(definition.terms)
        )
        return f"<ul style='margin-left:12px'>{items}</ul>"

    def tooltip(self, definition: IndicatorDefinition, value: Optional[float] = None) -> str:
        """Write the popover of an indicator: formula, terms, reading and scale.

        Args:
            definition (IndicatorDefinition): The definition.
            value (Optional[float]): The value hovered, its band marked.

        Returns:
            str: The rich text.
        """
        self.logger.debug("Popover of the indicator %s written.", definition.key)
        return (
            f"<qt><p><b>{html.escape(definition.title)}</b></p><p>{self.formula(definition)}</p>"
            f"{self.terms(definition)}<p><i>How to read it:</i> {html.escape(definition.reading)}</p>"
            f"{self._scale(definition, value)}<p style='color:{self.theme.TEXT_MUTED}'>ⓘ opens the glossary.</p></qt>"
        )

    def page(self, definition: IndicatorDefinition, value: Optional[float] = None) -> str:
        """Write the glossary page of an indicator.

        Args:
            definition (IndicatorDefinition): The definition.
            value (Optional[float]): The value hovered, its band marked.

        Returns:
            str: The rich text.
        """
        example = f"<p><b>Example</b><br>{html.escape(definition.example)}</p>" if definition.example else ""
        pitfalls = (
            f"<p><b style='color:{self.theme.WARNING}'>Pitfalls</b><br>{html.escape(definition.pitfalls)}</p>"
            if definition.pitfalls
            else ""
        )
        self.logger.debug("Glossary page of the indicator %s written.", definition.key)
        return (
            f"<h3>{html.escape(definition.title)}</h3><p>{html.escape(definition.meaning)}</p>"
            f"<p><b>Formula</b><br>{self.formula(definition)}</p>{self.terms(definition)}"
            f"<p><b>How to read and use it</b><br>{html.escape(definition.reading)}</p>"
            f"{self._scale(definition, value)}{example}{pitfalls}"
        )
