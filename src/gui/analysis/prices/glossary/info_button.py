from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QToolButton

# First Party Imports.
from gui.analysis.prices.glossary.definition_html import DefinitionHtml
from models.pricing.help.pricing_help import PricingHelp


class InfoButton(QToolButton):
    """An ⓘ beside an indicator: hovering it shows its definition, clicking it opens the glossary on it.

    Attributes:
        requested (pyqtSignal): Emitted with the indicator's key when clicked.
        key (str): The indicator explained.
        logger (Logger): The button logger.

    Notes:
        The popover is the rich tooltip of the definition (`DefinitionHtml.tooltip`): its formula coloured, how to
        read it and its scale.
    """

    requested = pyqtSignal(str)

    def __init__(
        self, key: str, help_texts: PricingHelp, writer: DefinitionHtml, logger: Optional[Logger] = None
    ) -> None:
        """Build the button.

        Args:
            key (str): The indicator explained (a `PriceIndicator` value).
            help_texts (PricingHelp): The definitions.
            writer (DefinitionHtml): Writes a definition as rich text.
            logger (Optional[Logger]): The button logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.key = key
        self.setObjectName("infoButton")
        self.setText("ⓘ")
        self.setAutoRaise(True)
        definition = help_texts.indicator(key)
        if definition is None:
            self.logger.warning("No definition of the indicator %s: its ⓘ explains nothing.", key)
            self.setToolTip(f"No definition of {key} yet.")
        else:
            self.setToolTip(writer.tooltip(definition))
        self.clicked.connect(self._on_click)
        self.logger.debug("Info button of %s built.", key)

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_click(self) -> None:
        """Ask for the glossary on the indicator."""
        self.logger.debug("Glossary asked for %s.", self.key)
        self.requested.emit(self.key)
