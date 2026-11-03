from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import Optional

# Third Party Imports.
from PyQt6.QtWidgets import QTextBrowser

# First Party Imports.
from gui.analysis.drivers.notes.criterion_tooltip import CriterionTooltip
from gui.theme import Theme
from models.drivers.enums import DriverRole, ProviderMetric


class DefinitionView(QTextBrowser):
    """The definition card of the metric focused in a picker: what it measures, how it is analysed, how to read it.

    Attributes:
        theme (Theme): The application theme.
        tooltips (CriterionTooltip): Writes the card (the long form of a criterion's tooltip).
        role (DriverRole): The role the metrics are picked for.
        shown (Optional[ProviderMetric]): The metric shown, `None` before any.
        logger (Logger): The view logger.
    """

    def __init__(
        self, theme: Theme, tooltips: CriterionTooltip, role: DriverRole, logger: Optional[Logger] = None
    ) -> None:
        """Build the card, showing how to use the picker until a metric is focused.

        Args:
            theme (Theme): The application theme.
            tooltips (CriterionTooltip): The card writer.
            role (DriverRole): The role the metrics are picked for.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.theme, self.tooltips, self.role = theme, tooltips, role
        self.logger = logger if logger else getLogger(__name__)
        self.shown: Optional[ProviderMetric] = None
        self.setObjectName("definitionCard")
        self.setOpenLinks(False)
        self.setReadOnly(True)
        self.show_hint()
        self.logger.debug("Definition card of the %s picker ready.", role.value)

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_hint(self) -> None:
        """Show how to use the picker, before a metric is focused."""
        explained = self.tooltips.help.role(self.role)
        if explained is None:
            self.logger.warning("The %s role is not explained: the hint shows no details.", self.role.value)
        details = html.escape(explained.details) if explained is not None else ""
        self.setHtml(
            f"<p style='margin:0px 0px 8px 0px; font-size:15px; font-weight:700'>Hover or select a metric</p>"
            f"<p style='margin:0px 0px 10px 0px; color:{self.theme.TEXT_MUTED}'>Its definition, how it is analysed "
            "and how to read it appear here. Tick the boxes to pick, a family's box picks the whole family, and "
            "type to search.</p>"
            f"<p style='margin:0'>{details}</p>"
        )
        self.shown = None
        self.logger.debug("Hint of the %s picker shown.", self.role.value)

    def show_metric(self, metric: ProviderMetric) -> None:
        """Show the definition card of a metric.

        Args:
            metric (ProviderMetric): The metric.
        """
        if metric is self.shown:
            return
        self.shown = metric
        self.setHtml(self.tooltips.definition(metric, self.role))
        self.logger.debug("Definition of %s shown in the %s picker.", metric.value, self.role.value)
