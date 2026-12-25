"""Drive the window off-screen with made-up files."""
import pytest
from conftest import make_pdf
from PySide6 import QtWidgets
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from sheet_packer import app as app_module
from sheet_packer.store import Store


@pytest.fixture
def window(tmp_path, monkeypatch):
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    # A real dialog would wait for a click that never comes.
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information",
                        lambda parent, title, text: shown.append(text))
    win = app_module.MainWindow(Store(tmp_path / "state" / "boxes.json"))
    win.resize(1360, 860)
    win.show()
    qapp.processEvents()
    win.shown = shown
    yield win
    win.timer.stop()
    win.close()


def drag(canvas, a, b):
    start, end = canvas.to_screen(*a).toPoint(), canvas.to_screen(*b).toPoint()
    QTest.mousePress(canvas, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(canvas, (start + end) / 2)
    QTest.mouseMove(canvas, end)
    QTest.mouseRelease(canvas, Qt.LeftButton, Qt.NoModifier, end)


def test_add_draw_and_preview(window, folder, tmp_path):
    notes = window.add_paths([folder, folder / "notes.xyz"])
    assert notes == ["notes.xyz: unsupported file type"]
    assert len(window.shown) == 1 and "notes.xyz" in window.shown[0]
    assert [e.source.name for e in window.entries] == [
        "alpha.pdf", "bravo.pdf", "charlie.txt", "delta.png"]
    assert window.position == (0, 0)
    assert all(e.count() == 1 for e in window.entries)  # suggested boxes
    window.add_paths([folder / "alpha.pdf"])  # adding twice changes nothing
    assert len(window.entries) == 4

    canvas = window.canvas
    canvas.replace_boxes([])
    assert "left out" in window.file_list.item(0).text()
    drag(canvas, (80, 100), (400, 160))
    drag(canvas, (80, 300), (300, 400))
    assert len(canvas.boxes) == 2 and canvas.selected == 1
    x0, y0, x1, y1 = canvas.boxes[0]
    assert abs(x0 - 80) < 2 and abs(y0 - 100) < 2 and abs(x1 - 400) < 2 and abs(y1 - 160) < 2
    drag(canvas, (100, 120), (120, 150))  # move the first box
    assert canvas.selected == 0
    assert abs(canvas.boxes[0][0] - 100) < 3 and abs(canvas.boxes[0][1] - 130) < 3
    drag(canvas, (500, 600), (501, 601))  # too small to keep
    assert len(canvas.boxes) == 2
    canvas.selected = 1
    canvas.delete_selected()
    assert len(canvas.boxes) == 1
    assert "1 box" in window.file_list.item(0).text()

    window.step(1)
    assert window.position == (1, 0)
    window.step(-1)
    assert window.position == (0, 0)
    assert len(window.canvas.boxes) == 1  # the page kept its box

    window.refresh()
    assert window.result.layout.sheets == 1
    assert window.table.topLevelItemCount() == 4
    assert window.sheet_col.count() == 1
    assert window.result.verify() == []

    # The boxes are remembered for the next session.
    again = app_module.MainWindow(Store(tmp_path / "state" / "boxes.json"))
    again.add_paths([folder / "alpha.pdf"])
    assert again.entries[0].boxes[0] == [tuple(round(v, 2) for v in canvas.boxes[0])]
    again.timer.stop()


def test_remove_and_empty_state(window, folder):
    window.add_paths([folder])
    window.file_list.selectAll()
    window.remove_selected()
    assert window.entries == [] and window.position is None
    window.refresh()
    assert window.result is None and not window.save_btn.isEnabled()


def test_long_documents_start_left_out(window, tmp_path):
    import pymupdf
    doc = pymupdf.open()
    for n in range(app_module.AUTO_PAGES + 1):
        doc.new_page().insert_text((72, 100), f"PAGE {n}", fontsize=12)
    doc.save(tmp_path / "long.pdf")
    window.add_paths([tmp_path / "long.pdf"])
    assert window.entries[0].count() == 0
    window.use_suggestion()
    assert window.entries[0].count() == 1
