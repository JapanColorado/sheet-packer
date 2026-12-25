import random

from sheet_packer.packing import Item, plan

LETTER = (612.0, 792.0)
MARGIN, GAP, CAP = 36.0, 10.0, 10.0


def check_layout(layout, items):
    assert len(layout.placements) == len(items)
    assert {p.item.key for p in layout.placements} == {it.key for it in items}
    rects = []
    for p in layout.placements:
        assert 0 <= p.sheet < layout.sheets
        w, h = p.item.w * p.scale, p.item.h * p.scale + CAP
        assert p.x >= MARGIN - 1e-3 and p.y >= MARGIN - 1e-3
        assert p.x + w <= layout.paper_w - MARGIN + 1e-3
        assert p.y + h <= layout.paper_h - MARGIN + 1e-3
        assert p.scale <= p.item.max_scale + 1e-9
        if p.item.key not in layout.forced:
            assert p.scale >= p.item.min_scale - 1e-9
        rects.append((p.sheet, p.x, p.y, p.x + w, p.y + h))
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            if a[0] != b[0]:
                continue
            apart = (a[3] + GAP <= b[1] + 1e-3 or b[3] + GAP <= a[1] + 1e-3
                     or a[4] + GAP <= b[2] + 1e-3 or b[4] + GAP <= a[2] + 1e-3)
            assert apart, (a, b)


def test_single_item_keeps_full_size():
    items = [Item("a", 300, 200, 0.5)]
    layout = plan(items, *LETTER, MARGIN, GAP, CAP)
    check_layout(layout, items)
    assert layout.sheets == 1
    assert layout.placements[0].scale == 1.0


def test_five_pages_fit_one_sheet_when_shrinking_is_allowed():
    items = [Item(i, 540, 700, 0.3) for i in range(5)]
    layout = plan(items, *LETTER, MARGIN, GAP, CAP)
    check_layout(layout, items)
    assert layout.sheets == 1
    assert layout.landscape


def test_no_shrinking_means_more_sheets():
    items = [Item(i, 500, 600, 1.0) for i in range(3)]
    layout = plan(items, *LETTER, MARGIN, GAP, CAP)
    check_layout(layout, items)
    assert layout.sheets == 3
    assert all(p.scale == 1.0 for p in layout.placements)


def test_scale_grows_to_use_spare_room():
    items = [Item(i, 400, 300, 0.25) for i in range(2)]
    layout = plan(items, *LETTER, MARGIN, GAP, CAP)
    check_layout(layout, items)
    assert layout.sheets == 1
    assert min(p.scale for p in layout.placements) > 0.8


def test_oversize_item_is_forced_to_fit():
    items = [Item("big", 2000, 1000, 1.0)]
    layout = plan(items, *LETTER, MARGIN, GAP, CAP)
    check_layout(layout, items)
    assert layout.forced == {"big"}
    assert layout.landscape


def test_random_sets_are_valid():
    rng = random.Random(7)
    for _ in range(40):
        items = [Item(i, rng.uniform(40, 560), rng.uniform(30, 700), rng.uniform(0.3, 1.0))
                 for i in range(rng.randint(1, 14))]
        check_layout(plan(items, *LETTER, MARGIN, GAP, CAP), items)


def test_empty():
    assert plan([], *LETTER).sheets == 0


def test_legibility_beats_sheet_count():
    # Tall item only fits at full size on portrait paper; the rest would fit
    # beside a shrunken copy on one landscape sheet.
    items = [Item("tall", 330, 640, 1.0), Item("a", 300, 400, 1.0), Item("b", 300, 400, 1.0)]
    layout = plan(items, *LETTER, MARGIN, GAP, CAP)
    check_layout(layout, items)
    assert not layout.forced
    assert all(p.scale == 1.0 for p in layout.placements)
