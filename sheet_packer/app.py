"""Sheet Packer main window."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import job, output, sources
from .canvas import Canvas, page_image
from .store import Store

# Files with more pages than this start with every page left out.
AUTO_PAGES = 20
FILE_FILTER = ("Supported files (" + " ".join(f"*{e}" for e in sorted(sources.SUPPORTED))
               + ");;All files (*)")


class Entry:
    """One added file and the boxes chosen on its pages."""

    def __init__(self, source: sources.Source, saved: dict | None):
        self.source = source
        self._suggestions: dict[int, tuple | None] = {}
        pages = source.doc.page_count
        if saved is not None:
            self.boxes = {p: list(b) for p, b in saved.items()}
        elif pages <= AUTO_PAGES:
            self.boxes = {p: [s] for p in range(pages) if (s := self.suggestion(p))}
        else:
            self.boxes = {}

    def suggestion(self, pno: int):
        if pno not in self._suggestions:
            self._suggestions[pno] = sources.suggest_box(self.source.doc[pno])
        return self._suggestions[pno]

    def page_boxes(self, pno: int) -> list:
        return self.boxes.setdefault(pno, [])

    def count(self) -> int:
        return sum(len(b) for b in self.boxes.values())


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, store: Store | None = None):
        super().__init__()
        self.setWindowTitle("Sheet Packer")
        self.setAcceptDrops(True)
        self.store = store or Store()
        self.entries: list[Entry] = []
        self.position: tuple[int, int] | None = None  # (entry index, page number)
        self.result: job.Result | None = None
        self.prefs = QtCore.QSettings("sheet-packer", "sheet-packer")

        self.timer = QtCore.QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.refresh)

        splitter = QtWidgets.QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_files())
        splitter.addWidget(self._build_page())
        splitter.addWidget(self._build_preview())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 3)
        splitter.setStretchFactor(2, 2)
        splitter.setSizes([260, 620, 440])
        self.setCentralWidget(splitter)
        self.resize(1360, 860)
        geometry = self.prefs.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self._load_settings()
        self._sync()

    # ---- building the window --------------------------------------------

    def _build_files(self):
        panel = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(panel)
        col.addWidget(QtWidgets.QLabel("<b>Files</b>"))
        self.file_list = QtWidgets.QListWidget()
        self.file_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.file_list.currentRowChanged.connect(self._file_chosen)
        col.addWidget(self.file_list, 1)
        row = QtWidgets.QHBoxLayout()
        add_files = QtWidgets.QPushButton("Add files…")
        add_files.clicked.connect(self.choose_files)
        add_folder = QtWidgets.QPushButton("Add folder…")
        add_folder.clicked.connect(self.choose_folder)
        self.remove_btn = QtWidgets.QPushButton("Remove")
        self.remove_btn.clicked.connect(self.remove_selected)
        for button in (add_files, add_folder, self.remove_btn):
            row.addWidget(button)
        col.addLayout(row)

        box = QtWidgets.QGroupBox("Sheets")
        form = QtWidgets.QFormLayout(box)
        self.paper = QtWidgets.QComboBox()
        for key, label in (("letter", "Letter"), ("a4", "A4"), ("legal", "Legal")):
            self.paper.addItem(label, key)
        self.margin = QtWidgets.QDoubleSpinBox(minimum=0.0, maximum=2.0, singleStep=0.05,
                                               decimals=2, suffix=" in")
        self.min_text = QtWidgets.QDoubleSpinBox(minimum=4.0, maximum=24.0, singleStep=0.5,
                                                 decimals=1, suffix=" pt")
        self.min_text.setToolTip("No box is shrunk so far that its smallest text prints "
                                 "below this size.")
        self.captions = QtWidgets.QCheckBox("File name above each box")
        self.flatten = QtWidgets.QCheckBox("Store pictures only")
        self.flatten.setToolTip("Place boxes as 300 dpi pictures. Nothing outside a box is "
                                "stored in the saved PDF, but its text cannot be selected.")
        form.addRow("Paper", self.paper)
        form.addRow("Margin", self.margin)
        form.addRow("Smallest text", self.min_text)
        form.addRow(self.captions)
        form.addRow(self.flatten)
        col.addWidget(box)
        self.paper.currentIndexChanged.connect(self.schedule)
        self.margin.valueChanged.connect(self.schedule)
        self.min_text.valueChanged.connect(self.schedule)
        self.captions.toggled.connect(self.schedule)
        self.flatten.toggled.connect(self.schedule)
        return panel

    def _build_page(self):
        panel = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(panel)
        self.page_title = QtWidgets.QLabel()
        self.page_title.setTextFormat(Qt.PlainText)
        font = self.page_title.font()
        font.setBold(True)
        self.page_title.setFont(font)
        col.addWidget(self.page_title)
        self.canvas = Canvas()
        self.canvas.changed.connect(self._boxes_changed)
        col.addWidget(self.canvas, 1)
        row = QtWidgets.QHBoxLayout()
        self.prev_btn = QtWidgets.QPushButton("Previous page")
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn = QtWidgets.QPushButton("Next page")
        self.next_btn.clicked.connect(lambda: self.step(1))
        self.suggest_btn = QtWidgets.QPushButton("Suggested box")
        self.suggest_btn.clicked.connect(self.use_suggestion)
        self.clear_btn = QtWidgets.QPushButton("Clear page")
        self.clear_btn.clicked.connect(lambda: self.canvas.replace_boxes([]))
        self.delete_btn = QtWidgets.QPushButton("Delete box")
        self.delete_btn.clicked.connect(self.canvas.delete_selected)
        self.box_count = QtWidgets.QLabel()
        row.addWidget(self.prev_btn)
        row.addWidget(self.next_btn)
        row.addSpacing(16)
        row.addWidget(self.suggest_btn)
        row.addWidget(self.clear_btn)
        row.addWidget(self.delete_btn)
        row.addStretch(1)
        row.addWidget(self.box_count)
        col.addLayout(row)
        hint = QtWidgets.QLabel(
            "Drag to draw a box. Drag a box to move it, or its handles to resize it. "
            "Page Down / Page Up: next / previous page.  Delete: remove box.  "
            "R: suggested box.  C: clear page.")
        hint.setWordWrap(True)
        hint.setEnabled(False)
        col.addWidget(hint)
        for keys, slot in ((("PgDown", "Return", "Enter"), lambda: self.step(1)),
                           (("PgUp", "Backspace"), lambda: self.step(-1)),
                           (("Delete",), self.canvas.delete_selected),
                           (("R",), self.use_suggestion),
                           (("C",), lambda: self.canvas.replace_boxes([]))):
            for key in keys:
                shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), panel)
                shortcut.setContext(Qt.WidgetWithChildrenShortcut)
                shortcut.activated.connect(slot)
        return panel

    def _build_preview(self):
        panel = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(panel)
        self.summary = QtWidgets.QLabel()
        font = self.summary.font()
        font.setBold(True)
        self.summary.setFont(font)
        col.addWidget(self.summary)
        self.warning = QtWidgets.QLabel()
        self.warning.setWordWrap(True)
        self.warning.setTextFormat(Qt.PlainText)
        self.warning.setStyleSheet("color: #c92a2a;")
        self.warning.hide()
        col.addWidget(self.warning)
        self.sheet_area = QtWidgets.QScrollArea()
        self.sheet_area.setWidgetResizable(True)
        self.sheet_holder = QtWidgets.QWidget()
        self.sheet_col = QtWidgets.QVBoxLayout(self.sheet_holder)
        self.sheet_col.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.sheet_area.setWidget(self.sheet_holder)
        col.addWidget(self.sheet_area, 3)
        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels(["Box", "Sheet", "Scale", "Smallest text"])
        self.table.setRootIsDecorated(False)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        col.addWidget(self.table, 1)
        self.save_btn = QtWidgets.QPushButton("Save PDF…")
        self.save_btn.clicked.connect(self.save)
        col.addWidget(self.save_btn)
        return panel

    # ---- settings -------------------------------------------------------

    def _load_settings(self):
        defaults = job.Settings()
        widgets = (self.paper, self.margin, self.min_text, self.captions, self.flatten)
        for w in widgets:
            w.blockSignals(True)
        paper = self.prefs.value("paper", defaults.paper)
        self.paper.setCurrentIndex(max(0, self.paper.findData(paper)))
        self.margin.setValue(float(self.prefs.value("margin_in", defaults.margin_in)))
        self.min_text.setValue(float(self.prefs.value("min_text", defaults.min_text)))
        self.captions.setChecked(str(self.prefs.value("captions", "true")).lower() == "true")
        self.flatten.setChecked(str(self.prefs.value("flatten", "false")).lower() == "true")
        for w in widgets:
            w.blockSignals(False)

    def settings(self) -> job.Settings:
        return job.Settings(paper=self.paper.currentData(), margin_in=self.margin.value(),
                            min_text=self.min_text.value(),
                            captions=self.captions.isChecked(),
                            flatten=self.flatten.isChecked())

    def _save_prefs(self):
        s = self.settings()
        for key in ("paper", "margin_in", "min_text"):
            self.prefs.setValue(key, getattr(s, key))
        self.prefs.setValue("captions", "true" if s.captions else "false")
        self.prefs.setValue("flatten", "true" if s.flatten else "false")
        self.prefs.setValue("geometry", self.saveGeometry())

    # ---- files ----------------------------------------------------------

    def choose_files(self):
        start = str(self.prefs.value("open_dir", str(Path.home())))
        names, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Add files", start, FILE_FILTER)
        if names:
            self.prefs.setValue("open_dir", str(Path(names[0]).parent))
            self.add_paths(names)

    def choose_folder(self):
        start = str(self.prefs.value("open_dir", str(Path.home())))
        name = QtWidgets.QFileDialog.getExistingDirectory(self, "Add folder", start)
        if name:
            self.prefs.setValue("open_dir", name)
            self.add_paths([name])

    def add_paths(self, paths) -> list[str]:
        """Add files and folders. Returns a note for each file left out."""
        notes = []
        have = {e.source.path for e in self.entries}
        first_new = None
        for path in sources.expand(paths):
            if path in have:
                continue
            if not path.is_file():
                notes.append(f"{path.name}: not found")
                continue
            try:
                source = sources.open_source(path)
            except sources.Skip as skip:
                notes.append(f"{path.name}: {skip}")
                continue
            have.add(path)
            self.entries.append(Entry(source, self.store.get(source)))
            item = QtWidgets.QListWidgetItem()
            item.setToolTip(str(path))
            self.file_list.addItem(item)
            if first_new is None:
                first_new = len(self.entries) - 1
        if first_new is not None:
            self.show_page(first_new, 0)
        self._sync()
        self.schedule()
        if notes and self.isVisible():
            QtWidgets.QMessageBox.information(
                self, "Sheet Packer", "These files were left out:\n\n" + "\n".join(notes))
        return notes

    def remove_selected(self):
        rows = sorted({i.row() for i in self.file_list.selectedIndexes()}, reverse=True)
        if not rows:
            return
        self.file_list.blockSignals(True)
        for row in rows:
            self.file_list.takeItem(row)
            del self.entries[row]
        self.file_list.blockSignals(False)
        self.position = None
        if self.entries:
            self.show_page(min(rows[-1], len(self.entries) - 1), 0)
        else:
            self.canvas.set_page(None, None)
        self._sync()
        self.schedule()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.add_paths(paths)

    # ---- pages ----------------------------------------------------------

    def _flat(self):
        return [(i, p) for i, e in enumerate(self.entries)
                for p in range(e.source.doc.page_count)]

    def show_page(self, index: int, pno: int):
        entry = self.entries[index]
        self.position = (index, pno)
        self.canvas.set_page(entry.source.doc[pno], entry.page_boxes(pno))
        self.file_list.blockSignals(True)
        self.file_list.setCurrentRow(index)
        self.file_list.blockSignals(False)
        self._sync()

    def _file_chosen(self, row: int):
        if 0 <= row < len(self.entries) and (self.position is None or self.position[0] != row):
            self.show_page(row, 0)

    def step(self, delta: int):
        flat = self._flat()
        if self.position in flat:
            target = flat.index(self.position) + delta
            if 0 <= target < len(flat):
                self.show_page(*flat[target])

    def use_suggestion(self):
        if self.position is None:
            return
        index, pno = self.position
        suggestion = self.entries[index].suggestion(pno)
        self.canvas.replace_boxes([suggestion] if suggestion else [])

    def _boxes_changed(self):
        self._sync()
        self.schedule()

    def _sync(self):
        """Bring labels and button states in line with the current state."""
        for row, entry in enumerate(self.entries):
            n = entry.count()
            state = "left out" if n == 0 else f"{n} box{'es' if n != 1 else ''}"
            self.file_list.item(row).setText(f"{entry.source.name}\n{state}")
        has_page = self.position is not None
        flat = self._flat()
        at = flat.index(self.position) if has_page and self.position in flat else -1
        self.prev_btn.setEnabled(at > 0)
        self.next_btn.setEnabled(0 <= at < len(flat) - 1)
        for button in (self.suggest_btn, self.clear_btn, self.delete_btn):
            button.setEnabled(has_page)
        self.remove_btn.setEnabled(bool(self.entries))
        if has_page:
            index, pno = self.position
            entry = self.entries[index]
            pages = entry.source.doc.page_count
            title = entry.source.name
            if pages > 1:
                title += f" - page {pno + 1} of {pages}"
            self.page_title.setText(title)
            n = len(entry.page_boxes(pno))
            self.box_count.setText("Page left out" if n == 0
                                   else f"{n} box{'es' if n != 1 else ''}")
        else:
            self.page_title.setText("")
            self.box_count.setText("")

    # ---- preview and saving ---------------------------------------------

    def schedule(self):
        self.timer.start()

    def refresh(self):
        self.timer.stop()
        for entry in self.entries:
            self.store.put(entry.source, entry.boxes)
        if self.entries:
            try:
                self.store.save()
            except OSError:
                pass
        entries = [(e.source, e.boxes) for e in self.entries]
        self.result = job.compose(entries, self.settings())
        self._show_result()

    def _show_result(self):
        while self.sheet_col.count():
            widget = self.sheet_col.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        self.table.clear()
        result = self.result
        self.save_btn.setEnabled(result is not None)
        if result is None:
            self.summary.setText("No boxes yet" if self.entries else "")
            self.warning.hide()
            return
        layout = result.layout
        orient = "landscape" if layout.landscape else "portrait"
        self.summary.setText(f"{layout.sheets} sheet{'s' if layout.sheets != 1 else ''}"
                             f" · {self.paper.currentText()} {orient}")
        forced = [r.caption for r in result.rows if r.forced]
        if forced:
            self.warning.setText("Too big to fit a sheet at a legible size, so shrunk "
                                 "below the limit: " + ", ".join(forced))
        self.warning.setVisible(bool(forced))
        width = max(160, self.sheet_area.viewport().width() - 28)
        dpr = self.devicePixelRatioF()
        for page in result.doc:
            label = QtWidgets.QLabel()
            image = page_image(page, width / page.rect.width, dpr)
            label.setPixmap(QtGui.QPixmap.fromImage(image))
            label.setFrameShape(QtWidgets.QFrame.Box)
            self.sheet_col.addWidget(label)
        for row in result.rows:
            text = f"{row.text_pt:.1f} pt" if row.text_pt else "not measurable"
            self.table.addTopLevelItem(QtWidgets.QTreeWidgetItem(
                [row.caption, str(row.sheet + 1), f"{row.scale:.0%}", text]))
        for column in range(4):
            self.table.resizeColumnToContents(column)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.result is not None:
            self.schedule()

    def save(self):
        self.refresh()
        result = self.result
        if result is None:
            return
        start = Path(str(self.prefs.value("save_dir", str(Path.home())))) / "packed-sheets.pdf"
        name, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save sheets", str(start),
                                                        "PDF (*.pdf)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".pdf":
            path = path.with_name(path.name + ".pdf")
        path = path.resolve()
        if any(path == e.source.path for e in self.entries):
            QtWidgets.QMessageBox.warning(
                self, "Sheet Packer", "That is one of the files being packed. "
                                      "Choose a different name.")
            return
        self.prefs.setValue("save_dir", str(path.parent))
        try:
            problems = result.verify()
            output.write_private(path, result.to_bytes())
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "Sheet Packer", f"Could not save:\n{exc}")
            return
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("Sheet Packer")
        if problems:
            box.setIcon(QtWidgets.QMessageBox.Warning)
            box.setText(f"Saved to {path}, but the check found differences.")
            box.setInformativeText("\n".join(problems))
        else:
            box.setIcon(QtWidgets.QMessageBox.Information)
            box.setText(f"Saved to {path}")
            box.setInformativeText("Check passed: every box on the sheets matches its source.")
        open_btn = box.addButton("Open PDF", QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Close)
        box.exec()
        if box.clickedButton() is open_btn:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))

    def closeEvent(self, event):
        if self.timer.isActive():
            self.refresh()
        self._save_prefs()
        super().closeEvent(event)


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    # Use the desktop's own file picker where the portal provides one.
    os.environ.setdefault("QT_QPA_PLATFORMTHEME", "xdgdesktopportal")
    app = QtWidgets.QApplication(argv[:1])
    app.setApplicationName("Sheet Packer")
    app.setDesktopFileName("sheet-packer")
    icon = Path(__file__).resolve().parent.parent / "assets" / "sheet-packer.svg"
    if icon.exists():
        app.setWindowIcon(QtGui.QIcon(str(icon)))
    window = MainWindow()
    window.show()
    if argv[1:]:
        window.add_paths(argv[1:])
    return app.exec()
