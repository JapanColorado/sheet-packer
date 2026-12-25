"""Open PDFs, images and text files as in-memory PDF documents."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

MARK = "made-by-sheet-packer"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
TEXT_TYPES = {".txt", ".text", ".md", ".csv", ".asc", ".key"}
MONO_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
]
TEXT_SIZE = 11.0
TEXT_LEAD = TEXT_SIZE * 1.25
TEXT_PAD = 8.0
TEXT_COLS = 100
TEXT_ROWS = 60
# A raster image has no physical size. Its natural size is taken to be the
# size at which it prints at this many pixels per inch.
IMAGE_PPI = 150.0


@dataclass
class Source:
    path: Path
    doc: pymupdf.Document
    kind: str  # "pdf", "image" or "text"

    @property
    def name(self) -> str:
        return self.path.name

    def stamp(self) -> dict:
        st = self.path.stat()
        return {"size": st.st_size, "mtime_ns": st.st_mtime_ns}


def _text_to_pdf(path: Path) -> pymupdf.Document | None:
    raw = path.read_bytes()
    if b"\x00" in raw:
        return None
    lines = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.expandtabs(4).rstrip()
        while len(line) > TEXT_COLS:
            lines.append(line[:TEXT_COLS])
            line = line[TEXT_COLS:]
        lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    if not lines:
        return None
    font = next((f for f in MONO_FONTS if Path(f).exists()), None)
    if font is None and any(ord(ch) > 255 for ln in lines for ch in ln):
        raise ValueError("has characters the built-in font cannot draw (install DejaVu Sans Mono)")
    doc = pymupdf.open()
    for start in range(0, len(lines), TEXT_ROWS):
        chunk = lines[start:start + TEXT_ROWS]
        cols = max(len(ln) for ln in chunk)
        page = doc.new_page(width=max(cols, 1) * TEXT_SIZE * 0.61 + 2 * TEXT_PAD,
                            height=len(chunk) * TEXT_LEAD + 2 * TEXT_PAD)
        for n, ln in enumerate(chunk):
            if not ln:
                continue
            point = (TEXT_PAD, TEXT_PAD + TEXT_SIZE + n * TEXT_LEAD)
            if font:
                page.insert_text(point, ln, fontsize=TEXT_SIZE, fontname="mono", fontfile=font)
            else:
                page.insert_text(point, ln, fontsize=TEXT_SIZE, fontname="cour")
    return doc


SUPPORTED = {".pdf"} | IMAGE_TYPES | TEXT_TYPES


class Skip(Exception):
    """A file that cannot be used; the message says why."""


def open_source(path: Path) -> Source:
    """Open one file as an in-memory PDF, or raise Skip with the reason."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            doc = pymupdf.open(path)
            if doc.needs_pass:
                raise Skip("password-protected")
            if MARK in (doc.metadata.get("keywords") or ""):
                raise Skip("an earlier Sheet Packer output")
            for page in doc:
                if page.rotation:
                    page.remove_rotation()
            kind = "pdf"
        elif ext in IMAGE_TYPES:
            with pymupdf.open(path) as img:
                doc = pymupdf.open("pdf", img.convert_to_pdf())
            kind = "image"
        elif ext in TEXT_TYPES:
            doc = _text_to_pdf(path)
            if doc is None:
                raise Skip("empty or not text")
            kind = "text"
        else:
            raise Skip("unsupported file type")
    except Skip:
        raise
    except Exception as exc:  # a broken file must not stop the others
        raise Skip(f"could not be opened ({type(exc).__name__})") from exc
    if doc.page_count == 0:
        raise Skip("no pages")
    return Source(path, doc, kind)


def expand(paths) -> list[Path]:
    """Files as given; folders replaced by the supported files directly in them."""
    out = []
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            out += [p for p in sorted(path.iterdir(), key=lambda p: p.name.lower())
                    if p.is_file() and not p.name.startswith(".")
                    and p.suffix.lower() in SUPPORTED]
        else:
            out.append(path)
    return [p.resolve() for p in out]


def suggest_box(page: pymupdf.Page, pad: float = 4.0, edge: int = 3):
    """Box around everything on the page: drawn ink plus every word of text.

    Ink within `edge` pixels of the paper edge is ignored so that a border
    line around the whole page does not defeat the trimming.
    """
    pix = page.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
    w, h, stride, data = pix.width, pix.height, pix.stride, pix.samples
    table = bytes(1 if v < 252 else 0 for v in range(256))
    x0 = y0 = x1 = y1 = None
    for y in range(edge, h - edge):
        row = data[y * stride + edge:y * stride + w - edge].translate(table)
        lead = len(row) - len(row.lstrip(b"\0"))
        if lead == len(row):
            continue
        trail = len(row.rstrip(b"\0"))
        a, b = lead + edge, trail + edge
        x0 = a if x0 is None else min(x0, a)
        x1 = b if x1 is None else max(x1, b)
        y0 = y if y0 is None else y0
        y1 = y + 1
    sx, sy = page.rect.width / w, page.rect.height / h
    box = None if x0 is None else [x0 * sx, y0 * sy, x1 * sx, y1 * sy]
    for word in page.get_text("words"):
        wx0, wy0, wx1, wy1 = word[:4]
        box = [wx0, wy0, wx1, wy1] if box is None else [
            min(box[0], wx0), min(box[1], wy0), max(box[2], wx1), max(box[3], wy1)]
    if box is None:
        return None
    r = page.rect
    out = (max(r.x0, box[0] - pad), max(r.y0, box[1] - pad),
           min(r.x1, box[2] + pad), min(r.y1, box[3] + pad))
    if out[2] - out[0] < 2 or out[3] - out[1] < 2:
        return None
    return out


def smallest_text(page: pymupdf.Page, box) -> float | None:
    """Smallest font size, in points, of text whose middle lies in the box."""
    clip = pymupdf.Rect(box)
    smallest = None
    for block in page.get_text("dict", clip=clip).get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if not span.get("text", "").strip():
                    continue
                bx0, by0, bx1, by1 = span["bbox"]
                if not clip.contains(pymupdf.Point((bx0 + bx1) / 2, (by0 + by1) / 2)):
                    # A long span can start outside the box and still cross it.
                    if not clip.intersects(pymupdf.Rect(span["bbox"])):
                        continue
                size = float(span["size"])
                if size > 0 and (smallest is None or size < smallest):
                    smallest = size
    return smallest
