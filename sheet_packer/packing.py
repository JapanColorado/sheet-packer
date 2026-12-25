"""Fit rectangles onto as few sheets as possible, then enlarge them as far as
that sheet count allows.

Each item has a natural size and a smallest allowed scale (the legibility
limit). Sheets needed are found with every item at its smallest scale; the
items are then scaled up together until one more step would need another sheet.
"""
from __future__ import annotations

from dataclasses import dataclass, field

EPS = 1e-6


@dataclass(frozen=True)
class Item:
    key: object
    w: float
    h: float
    min_scale: float
    max_scale: float = 1.0


@dataclass(frozen=True)
class Placement:
    item: Item
    sheet: int
    x: float  # left edge of the item on the paper
    y: float  # top edge of the item's caption strip on the paper
    scale: float


@dataclass
class Layout:
    paper_w: float
    paper_h: float
    sheets: int
    placements: list[Placement]
    forced: set = field(default_factory=set)  # keys shrunk below min_scale to fit

    @property
    def landscape(self) -> bool:
        return self.paper_w > self.paper_h


def _scales(items, k, area_w, area_h, caption_h):
    scales, forced = [], set()
    for it in items:
        s = min(it.max_scale, it.min_scale * k)
        fit = min(area_w / it.w, (area_h - caption_h) / it.h)
        if s > fit:
            s = fit
            if fit < it.min_scale - EPS:
                forced.add(it.key)
        scales.append(s)
    return scales, forced


def _shelf(sizes, W, H, order):
    """First-fit shelves: rows of items, each row as tall as its first item."""
    sheets: list[list[list[float]]] = []  # per sheet: shelves of [y, height, x_used]
    pos = [None] * len(sizes)
    for i in order:
        w, h = sizes[i]
        spot = None
        for b, shelves in enumerate(sheets):
            for sh in shelves:
                if h <= sh[1] + EPS and sh[2] + w <= W + EPS:
                    spot = (b, sh)
                    break
            if spot is None:
                used = shelves[-1][0] + shelves[-1][1]
                if used + h <= H + EPS:
                    sh = [used, h, 0.0]
                    shelves.append(sh)
                    spot = (b, sh)
            if spot:
                break
        if spot is None:
            sh = [0.0, h, 0.0]
            sheets.append([sh])
            spot = (len(sheets) - 1, sh)
        b, sh = spot
        pos[i] = (b, sh[2], sh[0])
        sh[2] += w
    return pos


def _maxrects(sizes, W, H, order, bottom_left):
    """MaxRects packing; picks the free slot by bottom-left or best short side."""
    sheets: list[list[tuple[float, float, float, float]]] = []
    pos = [None] * len(sizes)
    for i in order:
        w, h = sizes[i]
        target = None
        for b, free in enumerate(sheets):
            best = None
            for fx, fy, fw, fh in free:
                if w <= fw + EPS and h <= fh + EPS:
                    score = (fy, fx) if bottom_left else (min(fw - w, fh - h), max(fw - w, fh - h))
                    if best is None or score < best[0]:
                        best = (score, fx, fy)
            if best:
                target = (b, best[1], best[2])
                break
        if target is None:
            sheets.append([(0.0, 0.0, W, H)])
            target = (len(sheets) - 1, 0.0, 0.0)
        b, x, y = target
        pos[i] = target
        split = []
        for fx, fy, fw, fh in sheets[b]:
            if x >= fx + fw - EPS or x + w <= fx + EPS or y >= fy + fh - EPS or y + h <= fy + EPS:
                split.append((fx, fy, fw, fh))
                continue
            if x > fx + EPS:
                split.append((fx, fy, x - fx, fh))
            if x + w < fx + fw - EPS:
                split.append((x + w, fy, fx + fw - (x + w), fh))
            if y > fy + EPS:
                split.append((fx, fy, fw, y - fy))
            if y + h < fy + fh - EPS:
                split.append((fx, y + h, fw, fy + fh - (y + h)))
        split = list(dict.fromkeys(split))
        sheets[b] = [
            a for a in split
            if not any(
                o != a and o[0] <= a[0] + EPS and o[1] <= a[1] + EPS
                and o[0] + o[2] >= a[0] + a[2] - EPS and o[1] + o[3] >= a[1] + a[3] - EPS
                for o in split
            )
        ]
    return pos


def _candidates(sizes, W, H):
    n = range(len(sizes))
    by_height = sorted(n, key=lambda i: (-sizes[i][1], -sizes[i][0]))
    by_area = sorted(n, key=lambda i: -sizes[i][0] * sizes[i][1])
    by_side = sorted(n, key=lambda i: -max(sizes[i]))
    yield _shelf(sizes, W, H, by_height)
    for order in (by_height, by_area, by_side):
        yield _maxrects(sizes, W, H, order, bottom_left=True)
        yield _maxrects(sizes, W, H, order, bottom_left=False)


def _best(items, k, papers, margin, gap, caption_h):
    """Best layout at scale factor k. Earlier candidates win ties."""
    best = None
    for pw, ph in papers:
        area_w, area_h = pw - 2 * margin, ph - 2 * margin
        scales, forced = _scales(items, k, area_w, area_h, caption_h)
        # The gap is added to every footprint and to the sheet, so neighbours
        # end up at least one gap apart.
        sizes = [(it.w * s + gap, it.h * s + caption_h + gap) for it, s in zip(items, scales)]
        # How far the worst-off item sits above (or below) its legibility limit.
        quality = min(s / it.min_scale for it, s in zip(items, scales))
        for pos in _candidates(sizes, area_w + gap, area_h + gap):
            sheets = max(p[0] for p in pos) + 1
            # Staying legible comes first, then fewer sheets, then larger print.
            rank = (-min(quality, 1.0), sheets, -quality)
            if best is None or rank < best[7]:
                best = (sheets, pw, ph, pos, scales, forced, quality, rank)
    return best


def _grow(items, pos, scales, area_w, area_h, gap, caption_h):
    """Enlarge items one at a time into free space beside and below them.

    Each item keeps its top-left corner. The least enlarged items go first.
    """
    def rect(i, s):
        return (pos[i][1], pos[i][2], pos[i][1] + items[i].w * s,
                pos[i][2] + items[i].h * s + caption_h)

    def fits(i, s):
        x0, y0, x1, y1 = rect(i, s)
        if x1 > area_w + EPS or y1 > area_h + EPS:
            return False
        for j in range(len(items)):
            if j == i or pos[j][0] != pos[i][0]:
                continue
            a0, b0, a1, b1 = rect(j, scales[j])
            if x0 < a1 + gap - EPS and a0 < x1 + gap - EPS \
                    and y0 < b1 + gap - EPS and b0 < y1 + gap - EPS:
                return False
        return True

    for _ in range(2):
        order = sorted(range(len(items)), key=lambda i: scales[i] / items[i].min_scale)
        for i in order:
            lo, hi = scales[i], items[i].max_scale
            if hi <= lo + EPS:
                continue
            if fits(i, hi):
                scales[i] = hi
                continue
            for _ in range(30):
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if fits(i, mid) else (lo, mid)
            scales[i] = lo
    return scales


def plan(items, paper_w, paper_h, margin=36.0, gap=10.0, caption_h=10.0) -> Layout:
    """Lay the items out on sheets of the given paper, in either orientation."""
    items = list(items)
    if not items:
        return Layout(paper_w, paper_h, 0, [])
    short, long = sorted((paper_w, paper_h))
    papers = [(short, long), (long, short)]

    base = _best(items, 1.0, papers, margin, gap, caption_h)
    k_max = max(max(1.0, it.max_scale / it.min_scale) for it in items)
    steps = 120 if k_max > 1.0 else 0
    chosen = base
    for j in range(steps, 0, -1):
        k = 1.0 + (k_max - 1.0) * j / steps
        cand = _best(items, k, papers, margin, gap, caption_h)
        if cand[0] <= base[0] and min(cand[6], 1.0) >= min(base[6], 1.0) - EPS:
            chosen = cand
            break
    sheets, pw, ph, pos, scales, forced = chosen[:6]
    scales = _grow(items, pos, list(scales), pw - 2 * margin, ph - 2 * margin, gap, caption_h)

    # Centre each sheet's block of items on the paper.
    placements = []
    for b in range(sheets):
        idx = [i for i, p in enumerate(pos) if p[0] == b]
        right = max(pos[i][1] + items[i].w * scales[i] for i in idx)
        bottom = max(pos[i][2] + items[i].h * scales[i] + caption_h for i in idx)
        dx = margin + (pw - 2 * margin - right) / 2
        dy = margin + (ph - 2 * margin - bottom) / 2
        for i in idx:
            placements.append(Placement(items[i], b, pos[i][1] + dx, pos[i][2] + dy, scales[i]))
    return Layout(pw, ph, sheets, placements, forced)
