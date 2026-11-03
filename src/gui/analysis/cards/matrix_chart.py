from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QHelpEvent, QLinearGradient, QPainter, QPaintEvent, QPen, QResizeEvent
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget

# First Party Imports.
from gui.theme import Theme

type MatrixValues = List[List[Optional[float]]]
type MatrixTexts = List[List[str]]


class MatrixChart(QWidget):
    """A matrix of coloured cells (rows by columns), each cell coloured by its value and printed with its text.

    Attributes:
        HEADER_HEIGHT (ClassVar[int]): The height of the column titles written across, in pixels (the least).
        SLANT_ANGLE (ClassVar[float]): The angle of the column titles written diagonally, in degrees.
        SLANT_RATIO (ClassVar[float]): The sine (and cosine) of that angle.
        LEGEND_HEIGHT (ClassVar[int]): The height of the colour scale below the cells (one line), in pixels.
        ROW_HEIGHT (ClassVar[int]): The height of a row while every row fits `FIT_HEIGHT`, in pixels.
        MIN_ROW_HEIGHT (ClassVar[int]): The smallest height of a row, in pixels.
        FIT_HEIGHT (ClassVar[int]): The tallest chart, in pixels: the rows shrink beyond it.
        LABEL_LIMIT (ClassVar[int]): The widest row title, in pixels.
        NEGATIVE (ClassVar[str]): The colour of the lowest values of a diverging scale.
        theme (Theme): The application theme.
        rows (List[str]): The row titles.
        columns (List[str]): The column titles.
        values (MatrixValues): The value of each cell, `None` for an empty cell.
        texts (MatrixTexts): The text printed in each cell.
        tooltips (MatrixTexts): The explanation of each cell.
        diverging (bool): Whether the scale is centered on `center` (two colours), else sequential (one colour).
        center (float): The neutral value of a diverging scale.
        scale_title (str): What the colours mean, under the cells.
        message (str): Why there is no cell (before a run), shown instead of the matrix.
        logger (Logger): The chart logger.

    Notes:
        - The scale spans the lowest to the highest value (around the center for a diverging scale), every cell keeps
          its exact value in its text and tooltip.
        - The rows shrink to fit `FIT_HEIGHT`, so that the matrix is seen whole without scrolling.
        - A column title wider than its column turns every title diagonal (45°), never cut: the header grows to
          the longest title and the cells leave room on the right for the titles of the last columns.
    """

    HEADER_HEIGHT: ClassVar[int] = 30
    SLANT_ANGLE: ClassVar[float] = -45.0
    SLANT_RATIO: ClassVar[float] = 0.7071
    LEGEND_HEIGHT: ClassVar[int] = 28
    ROW_HEIGHT: ClassVar[int] = 24
    MIN_ROW_HEIGHT: ClassVar[int] = 12
    FIT_HEIGHT: ClassVar[int] = 400
    LABEL_LIMIT: ClassVar[int] = 220
    NEGATIVE: ClassVar[str] = "#f85149"

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Build an empty matrix.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The chart logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.rows: List[str] = []
        self.columns: List[str] = []
        self.values: MatrixValues = []
        self.texts: MatrixTexts = []
        self.tooltips: MatrixTexts = []
        self.diverging = False
        self.center = 0.0
        self.scale_title = ""
        self.message = "Run the analysis to see the matrix."
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(self._height())

    ############################
    # Internal Helpers Methods #
    ############################

    def _range(self) -> Tuple[float, float]:
        """Get the span of the colour scale.

        Returns:
            Tuple[float, float]: The lowest and highest values (symmetric around the center when diverging).
        """
        found = [value for row in self.values for value in row if value is not None]
        if not found:
            return 0.0, 1.0
        low, high = min(found), max(found)
        if self.diverging:
            reach = max(abs(low - self.center), abs(high - self.center)) or 1.0
            return self.center - reach, self.center + reach
        return (low, high) if high > low else (low, low + 1.0)

    def _color(self, value: Optional[float]) -> QColor:
        """Colour a cell.

        Args:
            value (Optional[float]): Its value.

        Returns:
            QColor: The surface colour for an empty cell, else a mix towards the accent (or the negative colour
                below the center of a diverging scale).
        """
        surface = QColor(self.theme.SURFACE_ALT)
        if value is None:
            return QColor(self.theme.SURFACE)
        low, high = self._range()
        if self.diverging:
            ratio = (value - self.center) / ((high - self.center) or 1.0)
            target = QColor(self.theme.DRIVER_POSITIVE if ratio >= 0 else self.NEGATIVE)
            ratio = min(abs(ratio), 1.0)
        else:
            ratio = min(max((value - low) / (high - low), 0.0), 1.0)
            target = QColor(self.theme.ACCENT)
        return QColor(
            round(surface.red() + (target.red() - surface.red()) * ratio),
            round(surface.green() + (target.green() - surface.green()) * ratio),
            round(surface.blue() + (target.blue() - surface.blue()) * ratio),
        )

    def _label_width(self) -> float:
        """Get the width of the row titles.

        Returns:
            float: The widest title, `LABEL_LIMIT` at most, in pixels.
        """
        metrics = self.fontMetrics()
        return float(min(max((metrics.horizontalAdvance(row) for row in self.rows), default=60) + 16, self.LABEL_LIMIT))

    def _base_width(self) -> float:
        """Get the width of a column before the room left for the diagonal titles.

        Returns:
            float: The width of a column, in pixels.
        """
        return max(self.width() - self._label_width() - 8, 40) / max(len(self.columns), 1)

    def _slanted(self) -> bool:
        """Tell whether the column titles are written diagonally.

        Returns:
            bool: Whether a column title is wider than its column.
        """
        metrics = self.fontMetrics()
        room = self._base_width() - 4
        return any(metrics.horizontalAdvance(title) > room for title in self.columns)

    def _reserve(self) -> float:
        """Get the room on the right of the cells, where the diagonal titles of the last columns end.

        Returns:
            float: The margin, in pixels (8 when the titles are written across).
        """
        if not self._slanted():
            return 8.0
        metrics = self.fontMetrics()
        base = self._base_width()
        reach = max(
            (index + 0.5) * base + metrics.horizontalAdvance(title) * self.SLANT_RATIO - len(self.columns) * base
            for index, title in enumerate(self.columns)
        )
        return max(8.0, reach + 8.0)

    def _header(self) -> float:
        """Get the height of the column titles.

        Returns:
            float: `HEADER_HEIGHT` when they are written across, else the height of the longest diagonal title.
        """
        if not self._slanted():
            return float(self.HEADER_HEIGHT)
        metrics = self.fontMetrics()
        widest = max(metrics.horizontalAdvance(title) for title in self.columns)
        return max(float(self.HEADER_HEIGHT), (widest + metrics.ascent()) * self.SLANT_RATIO + 10)

    def _row(self) -> float:
        """Get the height of a row: the full height while every row fits `FIT_HEIGHT`, less beyond.

        Returns:
            float: The height of a row, in pixels.
        """
        count = max(len(self.rows), 3)
        free = self.FIT_HEIGHT - self._header() - self.LEGEND_HEIGHT
        return float(max(self.MIN_ROW_HEIGHT, min(self.ROW_HEIGHT, free / count)))

    def _height(self) -> int:
        """Get the height the matrix needs.

        Returns:
            int: The column titles (across or diagonal), the rows and the scale, in pixels.
        """
        return round(self._header() + self._row() * max(len(self.rows), 3) + self.LEGEND_HEIGHT)

    def _cell(self, row: int, column: int) -> QRectF:
        """Get the area of a cell.

        Args:
            row (int): The row index.
            column (int): The column index.

        Returns:
            QRectF: Its area.
        """
        left = self._label_width()
        width = max(self.width() - left - self._reserve(), 40) / max(len(self.columns), 1)
        return QRectF(left + column * width, self._header() + row * self._row(), width, self._row())

    def _paint_legend(self, painter: QPainter) -> None:
        """Paint the colour scale below the cells: its lowest value, the colour bar, its highest value and its title.

        Args:
            painter (QPainter): The painter.
        """
        low, high = self._range()
        left = self._label_width()
        top = self._header() + self._row() * len(self.rows) + 8
        bar = QRectF(left, top, min(240.0, max(self.width() - left - 8, 40)), 10)
        gradient = QLinearGradient(bar.topLeft(), bar.topRight())
        gradient.setColorAt(0.0, self._color(low))
        if self.diverging:
            gradient.setColorAt(0.5, self._color(self.center))
        gradient.setColorAt(1.0, self._color(high))
        painter.fillRect(bar, gradient)
        painter.setPen(QColor(self.theme.TEXT_MUTED))
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.drawText(QRectF(4, bar.top() - 3, left - 10, 16), Qt.AlignmentFlag.AlignRight | middle, f"{low:.3g}")
        highest = f"{high:.3g}"
        width = painter.fontMetrics().horizontalAdvance(highest)
        after = QRectF(bar.right() + 6, bar.top() - 3, width + 2, 16)
        painter.drawText(after, Qt.AlignmentFlag.AlignLeft | middle, highest)
        painter.drawText(
            QRectF(bar.right() + width + 20, bar.top() - 3, max(self.width() - bar.right() - width - 28, 40), 16),
            Qt.AlignmentFlag.AlignLeft | middle,
            self.scale_title,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_matrix(
        self,
        rows: List[str],
        columns: List[str],
        values: MatrixValues,
        texts: MatrixTexts,
        tooltips: Optional[MatrixTexts] = None,
        diverging: bool = False,
        center: float = 0.0,
        scale_title: str = "",
        message: str = "",
    ) -> None:
        """Show a matrix.

        Args:
            rows (List[str]): The row titles.
            columns (List[str]): The column titles.
            values (MatrixValues): The value of each cell (one list per row), `None` for an empty cell.
            texts (MatrixTexts): The text printed in each cell.
            tooltips (Optional[MatrixTexts]): The explanation of each cell, its text by default.
            diverging (bool): Whether the scale is centered on `center`.
            center (float): The neutral value of a diverging scale.
            scale_title (str): What the colours mean.
            message (str): What to show without rows (e.g. no data).
        """
        self.rows, self.columns, self.values, self.texts = list(rows), list(columns), values, texts
        self.tooltips = tooltips if tooltips is not None else texts
        self.diverging, self.center, self.scale_title = diverging, center, scale_title
        self.message = message if not rows else ""
        if not rows:
            self.logger.warning("Matrix without rows: it shows %r.", message)
        self.setMinimumHeight(self._height())
        self.updateGeometry()
        self.update()
        self.logger.debug("Matrix of %d rows by %d columns.", len(self.rows), len(self.columns))

    def set_message(self, message: str) -> None:
        """Show a message instead of the matrix.

        Args:
            message (str): The message.
        """
        self.set_matrix([], [], [], [], message=message)

    def cell_text(self, row: int, column: int) -> str:
        """Get the text of a cell (tests).

        Args:
            row (int): The row index.
            column (int): The column index.

        Returns:
            str: Its text, empty outside the matrix.
        """
        if 0 <= row < len(self.texts) and 0 <= column < len(self.texts[row]):
            return self.texts[row][column]
        return ""

    def sizeHint(self) -> QSize:
        """Get the preferred size: every row (Qt override).

        Returns:
            QSize: The preferred size.
        """
        return QSize(720, self._height())

    def event(self, event: Optional[QEvent]) -> bool:
        """Explain the cell under the mouse (Qt override).

        Args:
            event (Optional[QEvent]): The event.

        Returns:
            bool: Whether the event was handled.
        """
        if isinstance(event, QHelpEvent) and event.type() == QEvent.Type.ToolTip:
            position = QPointF(event.pos())
            for row in range(len(self.rows)):
                for column in range(len(self.columns)):
                    if self._cell(row, column).contains(position) and row < len(self.tooltips):
                        text = self.tooltips[row][column] if column < len(self.tooltips[row]) else ""
                        QToolTip.showText(event.globalPos(), f"{self.rows[row]} · {self.columns[column]}\n{text}", self)
                        return True
            QToolTip.hideText()
            return True
        return super().event(event)

    def resizeEvent(self, event: Optional[QResizeEvent]) -> None:
        """Follow the width: the column titles turn diagonal (a taller header) once they no longer fit (Qt override).

        Args:
            event (Optional[QResizeEvent]): The resize event.
        """
        super().resizeEvent(event)
        height = self._height()
        if height != self.minimumHeight():
            self.setMinimumHeight(height)
            self.updateGeometry()
            self.logger.debug("Matrix header %s: %d px tall.", "diagonal" if self._slanted() else "across", height)

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        """Paint the column titles, the row titles, the cells and the colour scale (Qt override).

        Args:
            event (Optional[QPaintEvent]): The paint event.
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.rows:
            painter.setPen(QColor(self.theme.TEXT_MUTED))
            painter.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.message)
            painter.end()
            return
        metrics = painter.fontMetrics()
        left = self._label_width()
        header, slanted = self._header(), self._slanted()
        painter.setPen(QColor(self.theme.TEXT_MUTED))
        for column, title in enumerate(self.columns):
            area = self._cell(0, column)
            if slanted:
                painter.save()
                painter.translate(area.center().x() + metrics.ascent() * self.SLANT_RATIO / 2, header - 6)
                painter.rotate(self.SLANT_ANGLE)
                painter.drawText(QPointF(0, 0), title)
                painter.restore()
                continue
            box = QRectF(area.left() + 2, 4, area.width() - 4, header - 8)
            painter.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, title)
        for row, title in enumerate(self.rows):
            first = self._cell(row, 0)
            painter.setPen(QColor(self.theme.TEXT))
            elided = metrics.elidedText(title, Qt.TextElideMode.ElideRight, int(left - 12))
            painter.drawText(
                QRectF(4, first.top(), left - 10, first.height()),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )
            for column in range(len(self.columns)):
                area = self._cell(row, column).adjusted(1, 1, -1, -1)
                value = self.values[row][column] if column < len(self.values[row]) else None
                painter.fillRect(area, self._color(value))
                text = self.texts[row][column] if column < len(self.texts[row]) else ""
                if text and area.height() >= 11:
                    painter.setPen(QColor(self.theme.TEXT))
                    painter.drawText(
                        area,
                        Qt.AlignmentFlag.AlignCenter,
                        metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(area.width() - 4)),
                    )
        painter.setPen(QPen(QColor(self.theme.BORDER), 1))
        self._paint_legend(painter)
        painter.end()
