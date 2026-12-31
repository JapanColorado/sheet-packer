import os
import tempfile

import pymupdf
import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # not setdefault: the desktop sets its own
# Keep the tests away from the real settings and remembered boxes.
_scratch = tempfile.mkdtemp(prefix="sheet-packer-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_scratch, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_scratch, "data")


def make_pdf(path, lines, size=12, width=612, height=792, border=False):
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    for n, line in enumerate(lines):
        page.insert_text((90, 120 + n * size * 1.6), line, fontsize=size, fontname="cour")
    if border:
        page.draw_rect(pymupdf.Rect(0.5, 0.5, width - 0.5, height - 0.5), color=(0, 0, 0))
    doc.save(path)
    doc.close()


@pytest.fixture
def folder(tmp_path):
    """A folder of made-up files of every supported kind."""
    make_pdf(tmp_path / "alpha.pdf", ["ALPHA-0001 ALPHA-0002", "ALPHA-0003 ALPHA-0004"])
    make_pdf(tmp_path / "bravo.pdf", ["BRAVO-1111", "BRAVO-2222", "BRAVO-3333"], size=16,
             width=595, height=842, border=True)
    (tmp_path / "charlie.txt").write_text("CHARLIE1\nCHARLIE2\n\nCHARLIE3\n")
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 600, 300), False)
    pix.clear_with(255)
    pix.set_rect(pymupdf.IRect(100, 100, 500, 200), (0, 0, 0))
    pix.save(tmp_path / "delta.png")
    (tmp_path / "notes.xyz").write_text("ignored")
    return tmp_path
