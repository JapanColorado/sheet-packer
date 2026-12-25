"""Draw the planned layout into a PDF and check it against the sources."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pymupdf

from .packing import Layout
from .sources import MARK

CAPTION_SIZE = 7.0
GRID = 6


def _fit_caption(text: str, width: float) -> str:
    if pymupdf.get_text_length(text, "helv", CAPTION_SIZE) <= width:
        return text
    while len(text) > 1 and pymupdf.get_text_length(text + "...", "helv", CAPTION_SIZE) > width:
        text = text[:-1]
    return text + "..." if len(text) > 1 else ""


def target_rect(p, caption_h: float) -> pymupdf.Rect:
    top = p.y + caption_h
    return pymupdf.Rect(p.x, top, p.x + p.item.w * p.scale, top + p.item.h * p.scale)


def build(layout: Layout, lookup, caption_h: float, flatten: bool) -> pymupdf.Document:
    """`lookup(key)` gives (source document, page number, box, caption)."""
    out = pymupdf.open()
    for _ in range(layout.sheets):
        out.new_page(width=layout.paper_w, height=layout.paper_h)
    for p in layout.placements:
        doc, pno, box, caption = lookup(p.item.key)
        page = out[p.sheet]
        rect = target_rect(p, caption_h)
        clip = pymupdf.Rect(box)
        if flatten:
            zoom = p.scale * 300 / 72
            pix = doc[pno].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
            page.insert_image(rect, pixmap=pix)
        else:
            page.show_pdf_page(rect, doc, pno, clip=clip)
        frame = pymupdf.Rect(rect.x0 - 0.75, rect.y0 - 0.75, rect.x1 + 0.75, rect.y1 + 0.75)
        page.draw_rect(frame, color=(0.6, 0.6, 0.6), width=0.4)
        if caption_h > 0:
            text = _fit_caption(caption, rect.width)
            if text:
                page.insert_text((rect.x0, rect.y0 - 3), text, fontsize=CAPTION_SIZE,
                                 fontname="helv")
    out.set_metadata({"title": "Packed sheets", "keywords": MARK, "producer": "sheet-packer"})
    return out


def _ink_grid(pix: pymupdf.Pixmap) -> list[float]:
    """Ink in each cell of a GRID x GRID division of a grey pixmap."""
    w, h, stride, data = pix.width, pix.height, pix.stride, pix.samples
    cells = [0.0] * (GRID * GRID)
    xs = [round(w * i / GRID) for i in range(GRID + 1)]
    for y in range(h):
        gy = min(GRID - 1, y * GRID // h)
        base = y * stride
        for gx in range(GRID):
            a, b = xs[gx], xs[gx + 1]
            cells[gy * GRID + gx] += (b - a) * 255 - sum(data[base + a:base + b])
    return cells


def verify(out: pymupdf.Document, layout: Layout, lookup, caption_h: float) -> list[str]:
    """Compare each placed box with its source by rendering both.

    Returns a description of every placement that does not match. Only names
    and numbers are reported, never contents.
    """
    problems = []
    res = 2.0  # pixels per point on the output sheet
    for p in layout.placements:
        doc, pno, box, caption = lookup(p.item.key)
        rect = target_rect(p, caption_h)
        got = out[p.sheet].get_pixmap(matrix=pymupdf.Matrix(res, res), clip=rect,
                                      colorspace=pymupdf.csGRAY, alpha=False)
        want = doc[pno].get_pixmap(matrix=pymupdf.Matrix(res * p.scale, res * p.scale),
                                   clip=pymupdf.Rect(box), colorspace=pymupdf.csGRAY,
                                   alpha=False)
        a, b = _ink_grid(got), _ink_grid(want)
        total = max(sum(b), 1.0)
        worst = max(abs(x - y) for x, y in zip(a, b)) / total
        drift = abs(sum(a) - sum(b)) / total
        if sum(b) > 255 * 20 and (drift > 0.04 or worst > 0.03):
            problems.append(f"{caption}: rendered box differs from its source "
                            f"(total ink off by {drift:.1%}, worst region {worst:.1%})")
    return problems


def write_private(path: Path, data: bytes) -> None:
    """Write atomically, readable only by the owner."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
