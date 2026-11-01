from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

# First Party Imports.
from gui.theme import Theme
from models.pricing.enums import LeftOutReason
from models.pricing.evolution.results.left_out_service import LeftOutService
from models.pricing.help.pricing_help import PricingHelp


class LeftOutSummary(QWidget):
    """What the price evolution chart says under its lines: where their history comes from, and what is not drawn.

    Attributes:
        HELP_GROUP (ClassVar[str]): The help group of the reasons (`conf/help.yaml`, `pricing.reasons`).
        LIST_ROWS (ClassVar[int]): The most rows the details show before they scroll.
        theme (Theme): The application theme.
        help_texts (PricingHelp): The titles and explanations of the reasons.
        message (QLabel): What the chart says, hidden when nothing needs saying.
        sources (QLabel): Where the history of each provider drawn comes from.
        summary (QLabel): How many services are not drawn.
        toggle (QToolButton): Shows or hides the details.
        details (QTreeWidget): The services not drawn, grouped by reason, each with its provider.
        logger (Logger): The widget logger.

    Notes:
        The services not drawn are counted on one line, their details folded under it: a reason per group, its
        explanation as tooltip, a service per row with its provider's icon.
    """

    HELP_GROUP: ClassVar[str] = "reasons"
    LIST_ROWS: ClassVar[int] = 8

    def __init__(self, theme: Theme, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Build the summary, empty.

        Args:
            theme (Theme): The application theme.
            help_texts (PricingHelp): The titles and explanations of the reasons.
            logger (Optional[Logger]): The widget logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme, self.help_texts = theme, help_texts
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.sources = QLabel()
        self.sources.setObjectName("muted")
        self.sources.setWordWrap(True)
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.details = QTreeWidget()
        self.details.setHeaderHidden(True)
        self.details.setRootIsDecorated(True)
        self.details.setUniformRowHeights(True)
        self.details.setVisible(False)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.summary)
        row.addWidget(self.toggle)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.message)
        layout.addWidget(self.sources)
        layout.addLayout(row)
        layout.addWidget(self.details)
        self.toggle.toggled.connect(self._on_toggled)
        self.show_result("", [], [])
        self.logger.debug("Left-out summary built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_toggled(self, shown: bool) -> None:
        """Show or hide the details.

        Args:
            shown (bool): Whether they are shown.
        """
        self.details.setVisible(shown)
        self.toggle.setText("Hide" if shown else "Details")
        self.toggle.setArrowType(Qt.ArrowType.UpArrow if shown else Qt.ArrowType.DownArrow)
        self.logger.debug("Left-out details %s.", "shown" if shown else "hidden")

    def _fill(self, left_out: Sequence[LeftOutService]) -> None:
        """Fill the details: a group per reason, a row per service.

        Args:
            left_out (Sequence[LeftOutService]): The services not drawn.
        """
        self.details.clear()
        groups: Dict[LeftOutReason, List[LeftOutService]] = {}
        for service in left_out:
            groups.setdefault(service.reason, []).append(service)
        for reason in LeftOutReason:
            services = groups.get(reason, [])
            if not services:
                continue
            title = self.help_texts.title(self.HELP_GROUP, reason.value) or reason.value
            group = QTreeWidgetItem([f"{title} ({len(services)})"])
            group.setToolTip(0, self.help_texts.text(self.HELP_GROUP, reason.value))
            for service in sorted(services, key=lambda item: (item.provider.value, item.name)):
                label = f"{self.theme.provider_label(service.provider)} · {service.name}"
                child = QTreeWidgetItem([f"{label} ({service.detail})" if service.detail else label])
                child.setIcon(0, self.theme.provider_icon(service.provider))
                child.setToolTip(0, label)
                group.addChild(child)
            self.details.addTopLevelItem(group)
            group.setExpanded(True)
        rows = len(left_out) + len(groups)
        height = self.details.sizeHintForRow(0) if self.details.topLevelItemCount() else 0
        self.details.setFixedHeight(max(height, 18) * min(rows, self.LIST_ROWS) + 6)

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_result(self, message: str, sources: Sequence[str], left_out: Sequence[LeftOutService]) -> None:
        """Show what a drawing says.

        Args:
            message (str): What the chart says, empty when nothing needs saying.
            sources (Sequence[str]): Where the history of each provider drawn comes from.
            left_out (Sequence[LeftOutService]): The services picked not drawn, and why.
        """
        self.message.setText(message)
        self.message.setVisible(bool(message))
        self.sources.setText("History: " + " · ".join(sources) if sources else "")
        self.sources.setVisible(bool(sources))
        self._fill(left_out)
        count = len(left_out)
        self.summary.setText(f"{count} service{'s' if count > 1 else ''} not drawn" if count else "")
        self.summary.setVisible(bool(count))
        self.toggle.setVisible(bool(count))
        self.toggle.setChecked(False)
        self._on_toggled(False)
        if count:
            self.logger.info("%d services not drawn, by %d reasons.", count, self.details.topLevelItemCount())
        else:
            self.logger.debug("Every service picked is drawn.")
