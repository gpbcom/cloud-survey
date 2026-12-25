from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from scripts.research.regulation_paper.gui.detail import ClaimDetail
from scripts.research.regulation_paper.gui.style.look import StudyTheme
from scripts.research.regulation_paper.gui.style.palette import VerdictPalette
from scripts.research.regulation_paper.gui.table import ClaimTable
from scripts.research.regulation_paper.gui.worker import ValidationWorker
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.study.results_markdown import ResultsMarkdown
from scripts.research.regulation_paper.study.validation_runner import ValidationRunner


class ReportWindow(QMainWindow):
    """The validation report: the paper, a scorecard of verdicts, the claims and the evidence of the one selected.

    Attributes:
        TITLE (ClassVar[str]): The window title.
        EXPORT_PATH (ClassVar[Path]): Where the Markdown export is offered (`output/` is not versioned).
        paper (PaperSpec): The paper and its claims.
        runner (ValidationRunner): Tests the claims on the database.
        theme (StudyTheme): The study's colours and fonts.
        palette_ (VerdictPalette): The verdict colours.
        markdown (ResultsMarkdown): Writes the scorecard and the exported report.
        results (List[ClaimResult]): The result of each claim, in the order of `claims.yaml`.
        rows (Dict[str, int]): The row of each claim, by key.
        worker (Optional[ValidationWorker]): The running validation, if any.
        scorecard (QHBoxLayout): One pill per verdict.
        headline (QLabel): The one-line conclusion.
        table (ClaimTable): The claims.
        detail (ClaimDetail): The evidence of the selected claim.
        status (QLabel): The progress line.
        bar (QProgressBar): The claims checked.
        run_button (QPushButton): Runs the validation again on the database.
        export_button (QPushButton): Exports the report as Markdown.
        logger (Logger): The window logger.
    """

    TITLE: ClassVar[str] = "Regulation paper — validation against the project's data"
    EXPORT_PATH: ClassVar[Path] = Path(__file__).parents[4] / "output" / "research" / "regulation-paper-results.md"

    def __init__(
        self,
        paper: PaperSpec,
        runner: ValidationRunner,
        theme: StudyTheme,
        parent: Optional[QWidget] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the window, every claim pending.

        Args:
            paper (PaperSpec): The paper and its claims.
            runner (ValidationRunner): Tests the claims on the database.
            theme (StudyTheme): The study's colours and fonts.
            parent (Optional[QWidget]): The parent widget.
            logger (Optional[Logger]): The window logger.
        """
        super().__init__(parent)
        self.logger = logger if logger else getLogger(__name__)
        self.paper = paper
        self.runner = runner
        self.theme = theme
        self.palette_ = VerdictPalette()
        self.markdown = ResultsMarkdown()
        self.worker: Optional[ValidationWorker] = None
        self.rows: Dict[str, int] = {claim.key: row for row, claim in enumerate(paper.claims)}
        self.results: List[ClaimResult] = [
            runner.placeholder(claim, Verdict.PENDING, "Checking…", "The check has not finished yet.")
            for claim in paper.claims
        ]
        self.scorecard = QHBoxLayout()
        self.headline = QLabel()
        self.table = ClaimTable(self.palette_)
        self.detail = ClaimDetail(theme, self.palette_)
        self.status = QLabel()
        self.bar = QProgressBar()
        self.run_button = QPushButton("Run again")
        self.export_button = QPushButton("Export Markdown…")
        self.setWindowTitle(self.TITLE)
        self.resize(1500, 940)
        self.setCentralWidget(self._body())
        self._status_bar()
        self.table.setRowCount(len(self.results))
        for row, result in enumerate(self.results):
            self.table.show_result(row, result)
        self.table.itemSelectionChanged.connect(self._selected)
        self.run_button.clicked.connect(self.start)
        self.export_button.clicked.connect(self._export)
        self.table.selectRow(0)
        self._refresh_summary()

    ############################
    # Internal Helpers Methods #
    ############################

    def _body(self) -> QWidget:
        """Build the header above the claims and their evidence.

        Returns:
            QWidget: The central widget.
        """
        self.logger.debug("Build the header above the claims and their evidence.")
        theme, paper = self.theme, self.paper
        title = QLabel(paper.title)
        title.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {theme.TEXT};")
        title.setWordWrap(True)
        citation = QLabel(
            f"{paper.authors} · {paper.journal}, {paper.year} · doi:{paper.doi} · Funded by {paper.funding}"
        )
        citation.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        citation.setWordWrap(True)
        self.headline.setStyleSheet(f"font-size: 15px; font-weight: 600; color: {theme.TEXT};")
        self.headline.setWordWrap(True)
        actions = QHBoxLayout()
        actions.addLayout(self.scorecard)
        actions.addStretch(1)
        actions.addWidget(self.run_button)
        actions.addWidget(self.export_button)
        header = QFrame()
        header.setStyleSheet(f"QFrame {{ background: {theme.SURFACE}; border-bottom: 1px solid {theme.BORDER}; }}")
        column = QVBoxLayout(header)
        column.setContentsMargins(24, 18, 24, 16)
        column.setSpacing(8)
        for widget in (title, citation, self.headline):
            widget.setStyleSheet(widget.styleSheet() + " border: none;")
            column.addWidget(widget)
        column.addLayout(actions)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.table)
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        splitter.setSizes([640, 860])
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(header)
        layout.addWidget(splitter, 1)
        return body

    def _status_bar(self) -> None:
        """Put the progress line and the progress bar in the status bar."""
        self.logger.debug("Put the progress line and the progress bar in the status bar.")
        self.bar.setRange(0, len(self.results))
        self.bar.setTextVisible(True)
        self.bar.setFormat("%v / %m claims")
        self.bar.setMaximumWidth(260)
        self.status.setStyleSheet(f"color: {self.theme.TEXT_MUTED};")
        bar = self.statusBar()
        if bar is not None:
            bar.addWidget(self.status, 1)
            bar.addPermanentWidget(self.bar)

    def _refresh_summary(self) -> None:
        """Redraw the verdict pills, the headline and the progress bar."""
        self.logger.debug("Redraw the verdict pills, the headline and the progress bar.")
        while self.scorecard.count():
            item = self.scorecard.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        for count in self.markdown.counts(self.results):
            pill = QLabel(f"{count.verdict.label}  {count.count}")
            pill.setStyleSheet(self.palette_.badge(count.verdict, 13))
            self.scorecard.addWidget(pill)
        self.headline.setText(self.markdown.headline(self.results))
        self.bar.setValue(sum(1 for result in self.results if result.verdict != Verdict.PENDING))

    def _selected(self) -> None:
        """Show the evidence of the selected claim."""
        self.logger.debug("Show the evidence of the selected claim.")
        row = self.table.selected_row()
        if row is not None:
            self.detail.show_result(self.results[row])

    def _received(self, result: ClaimResult) -> None:
        """Place a claim's result.

        Args:
            result (ClaimResult): The result.
        """
        self.logger.debug("Place a claim's result.")
        row = self.rows.get(result.key)
        if row is None:
            self.logger.warning("A result of an unknown claim %r was dropped.", result.key)
            return
        self.results[row] = result
        self.table.show_result(row, result)
        self.table.resizeRowToContents(row)
        if self.table.selected_row() == row:
            self.detail.show_result(result)
        self._refresh_summary()

    def _failed(self, message: str) -> None:
        """Say why the validation could not run.

        Args:
            message (str): The error.
        """
        self.logger.debug("Say why the validation could not run (message=%s).", message)
        self.status.setText(f"The validation could not run: {message}")
        QMessageBox.critical(self, self.TITLE, f"The validation could not run.\n\n{message}")

    def _finished(self) -> None:
        """Enable the actions again once the validation is over."""
        self.logger.debug("Enable the actions again once the validation is over.")
        self.run_button.setEnabled(True)
        self.export_button.setEnabled(True)
        if not self.status.text().startswith("The validation could not run"):
            self.status.setText(f"Done on {date.today():%d %B %Y}. {self.markdown.headline(self.results)}")
        self.worker = None

    def _export(self) -> None:
        """Export the report as Markdown, where the user picks."""
        self.logger.debug("Export the report as Markdown, where the user picks.")
        self.EXPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        chosen, _ = QFileDialog.getSaveFileName(self, "Export the report", str(self.EXPORT_PATH), "Markdown (*.md)")
        if not chosen:
            return
        try:
            Path(chosen).write_text(self.markdown.render(self.paper, self.results, date.today()), encoding="utf-8")
        except OSError as e:
            self.logger.error("The report cannot be written to %s: %s", chosen, e)
            QMessageBox.warning(self, self.TITLE, f"The report cannot be written:\n{e}")
            return
        self.status.setText(f"Report exported to {chosen}.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def start(self) -> None:
        """Run the validation on the database, every claim pending again."""
        self.logger.info("Run the validation on the database, every claim pending again.")
        if self.worker is not None:
            return
        for row in range(len(self.results)):
            self.results[row] = self.results[row].model_copy(update={"verdict": Verdict.PENDING})
            self.table.show_result(row, self.results[row])
        self._refresh_summary()
        self.run_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.status.setText("Reading the database…")
        self.worker = ValidationWorker(self.runner)
        self.worker.progress.connect(self.status.setText)
        self.worker.result.connect(self._received)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._finished)
        self.worker.start()
