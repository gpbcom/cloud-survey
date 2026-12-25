from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional

# Third Party Imports.
from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication

# First Party Imports.
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory


class StudyTheme:
    """The report's dark colours, fonts and the colour of each provider.

    Attributes:
        WINDOW (ClassVar[str]): The window background.
        SURFACE (ClassVar[str]): The panels' background.
        SURFACE_ALT (ClassVar[str]): The background of selected or raised items.
        BORDER (ClassVar[str]): The borders and grid lines.
        TEXT (ClassVar[str]): The main text.
        TEXT_MUTED (ClassVar[str]): The secondary text.
        ACCENT (ClassVar[str]): The selection and the buttons.
        UI_FONT_SIZE (ClassVar[int]): The point size of the interface text.
        providers (ProviderDirectory): The display name and colour of each provider.
        logger (Logger): The theme logger.
    """

    WINDOW: ClassVar[str] = "#11151c"
    SURFACE: ClassVar[str] = "#181d26"
    SURFACE_ALT: ClassVar[str] = "#212835"
    BORDER: ClassVar[str] = "#2c3442"
    TEXT: ClassVar[str] = "#e6e9ef"
    TEXT_MUTED: ClassVar[str] = "#9aa4b2"
    ACCENT: ClassVar[str] = "#4f8cff"
    UI_FONT_SIZE: ClassVar[int] = 12

    def __init__(self, providers: ProviderDirectory, logger: Optional[Logger] = None) -> None:
        """Initialize the theme.

        Args:
            providers (ProviderDirectory): The display name and colour of each provider.
            logger (Optional[Logger]): The theme logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.providers = providers

    ############################
    # Internal Helpers Methods #
    ############################

    def _stylesheet(self) -> str:
        """Write the application's stylesheet.

        Returns:
            str: The Qt stylesheet.
        """
        self.logger.debug("Write the application's stylesheet.")
        return f"""
            QWidget {{ background: {self.WINDOW}; color: {self.TEXT}; }}
            QTableWidget {{ background: {self.SURFACE}; border: none; gridline-color: {self.BORDER};
                selection-background-color: {self.SURFACE_ALT}; selection-color: {self.TEXT}; }}
            QHeaderView::section {{ background: {self.WINDOW}; color: {self.TEXT_MUTED}; border: none;
                border-bottom: 1px solid {self.BORDER}; padding: 6px 8px; font-weight: 600; }}
            QScrollArea {{ border: none; }}
            QPushButton {{ background: {self.SURFACE_ALT}; border: 1px solid {self.BORDER}; border-radius: 6px;
                padding: 6px 14px; }}
            QPushButton:hover {{ border-color: {self.ACCENT}; }}
            QPushButton:disabled {{ color: {self.TEXT_MUTED}; }}
            QProgressBar {{ background: {self.SURFACE}; border: 1px solid {self.BORDER}; border-radius: 4px;
                text-align: center; height: 16px; }}
            QProgressBar::chunk {{ background: {self.ACCENT}; border-radius: 3px; }}
            QStatusBar {{ background: {self.SURFACE}; border-top: 1px solid {self.BORDER}; }}
            QSplitter::handle {{ background: {self.BORDER}; width: 1px; }}
            QScrollBar:vertical {{ background: {self.WINDOW}; width: 10px; }}
            QScrollBar::handle:vertical {{ background: {self.BORDER}; border-radius: 5px; min-height: 24px; }}
        """

    ############################
    # Publicly Exposed Methods #
    ############################

    def provider_color(self, provider: str) -> QColor:
        """Colour a provider.

        Args:
            provider (str): Its identifier.

        Returns:
            QColor: Its colour.
        """
        self.logger.info("Colour a provider (provider=%s).", provider)
        return QColor(self.providers.color(provider))

    def apply(self, app: QApplication) -> None:
        """Dress the application.

        Args:
            app (QApplication): The application.
        """
        self.logger.info("Dress the application.")
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(self.WINDOW))
        palette.setColor(QPalette.ColorRole.Base, QColor(self.SURFACE))
        palette.setColor(QPalette.ColorRole.Text, QColor(self.TEXT))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(self.TEXT))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(self.ACCENT))
        palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(self.SURFACE_ALT))
        palette.setColor(QPalette.ColorRole.ToolTipText, QColor(self.TEXT))
        app.setPalette(palette)
        font = QFont(app.font())
        font.setPointSize(self.UI_FONT_SIZE)
        app.setFont(font)
        app.setStyleSheet(self._stylesheet())
