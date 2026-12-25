"""Turn chosen boxes and settings into finished sheets."""
from __future__ import annotations

from dataclasses import dataclass

import pymupdf

from . import output, packing, sources

PAPERS = {"letter": (612.0, 792.0), "a4": (595.276, 841.89), "legal": (612.0, 1008.0)}
GAP = 10.0
CAPTION_H = 10.0


@dataclass
class Settings:
    paper: str = "letter"
    margin_in: float = 0.5
    min_text: float = 8.0  # smallest printed text size, points
    no_text_scale: float = 0.5  # smallest scale for boxes without measurable text
    max_scale: float = 1.0
    captions: bool = True
    flatten: bool = False


@dataclass
class Row:
    sheet: int
    caption: str
    scale: float
    text_pt: float | None  # printed size of the smallest text, if measurable
    forced: bool  # shrunk below the legibility limit to fit on a sheet


@dataclass
class Result:
    doc: pymupdf.Document
    layout: packing.Layout
    info: dict
    caption_h: float
    rows: list[Row]

    def lookup(self, key):
        return self.info[key][:4]

    def verify(self) -> list[str]:
        return output.verify(self.doc, self.layout, self.lookup, self.caption_h)

    def to_bytes(self) -> bytes:
        return self.doc.tobytes(garbage=3, deflate=True)


def make_items(entries, settings: Settings):
    """`entries` is a list of (Source, {page number: [boxes]})."""
    items, info = [], {}
    for index, (src, chosen) in enumerate(entries):
        for pno, boxes in sorted(chosen.items()):
            if pno >= src.doc.page_count:
                continue
            page = src.doc[pno]
            for n, box in enumerate(boxes):
                w, h = box[2] - box[0], box[3] - box[1]
                if w < 1 or h < 1:
                    continue
                unit = 72.0 / sources.IMAGE_PPI if src.kind == "image" else 1.0
                text = sources.smallest_text(page, box)
                lo = min(1.0, settings.min_text / text) if text else settings.no_text_scale
                lo *= unit
                hi = max(lo, settings.max_scale * unit)
                caption = src.name
                if src.doc.page_count > 1:
                    caption += f" p.{pno + 1}"
                if len(boxes) > 1:
                    caption += f" #{n + 1}"
                key = (index, pno, n)
                items.append(packing.Item(key, w, h, lo, hi))
                info[key] = (src.doc, pno, box, caption, text)
    return items, info


def compose(entries, settings: Settings) -> Result | None:
    """Pack every box and draw the sheets. None when there are no boxes."""
    items, info = make_items(entries, settings)
    if not items:
        return None
    caption_h = CAPTION_H if settings.captions else 0.0
    pw, ph = PAPERS[settings.paper]
    layout = packing.plan(items, pw, ph, margin=settings.margin_in * 72, gap=GAP,
                          caption_h=caption_h)
    doc = output.build(layout, lambda key: info[key][:4], caption_h, settings.flatten)
    rows = [Row(p.sheet, info[p.item.key][3], p.scale,
                info[p.item.key][4] * p.scale if info[p.item.key][4] else None,
                p.item.key in layout.forced)
            for p in sorted(layout.placements, key=lambda p: (p.sheet, p.y, p.x))]
    return Result(doc, layout, info, caption_h, rows)
