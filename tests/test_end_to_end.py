"""Pack made-up files without the window."""
import stat

import pymupdf
import pytest
from conftest import make_pdf

from sheet_packer import job, output, sources
from sheet_packer.store import Store


def entries_for(paths):
    out = []
    for path in sources.expand(paths):
        src = sources.open_source(path)
        out.append((src, {p: [sources.suggest_box(src.doc[p])]
                          for p in range(src.doc.page_count)}))
    return out


def test_folder_expands_to_supported_files(folder):
    names = [p.name for p in sources.expand([folder])]
    assert names == ["alpha.pdf", "bravo.pdf", "charlie.txt", "delta.png"]
    with pytest.raises(sources.Skip, match="unsupported"):
        sources.open_source(folder / "notes.xyz")


def test_suggested_box_trims_margins_and_page_border(folder):
    page = sources.open_source(folder / "bravo.pdf").doc[0]
    box = sources.suggest_box(page)
    assert box[0] > 60 and box[1] > 60 and box[2] < 300 and box[3] < 300
    assert sources.smallest_text(page, box) == 16
    picture = sources.open_source(folder / "delta.png").doc[0]
    assert sources.smallest_text(picture, (0, 0, 600, 300)) is None


def test_one_checked_sheet(folder):
    result = job.compose(entries_for([folder]), job.Settings())
    assert result.layout.sheets == 1 and len(result.rows) == 4
    assert result.verify() == []
    out = folder / "out.pdf"
    output.write_private(out, result.to_bytes())
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    with pymupdf.open(out) as doc:
        text = doc[0].get_text()
    for word in ("ALPHA-0001", "ALPHA-0004", "BRAVO-3333", "CHARLIE1", "CHARLIE3", "alpha.pdf"):
        assert word in text
    # Our own output is never taken as a source, whatever it is called.
    with pytest.raises(sources.Skip, match="earlier Sheet Packer output"):
        sources.open_source(out)


def test_files_from_different_folders(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    make_pdf(tmp_path / "a" / "one.pdf", ["ONE-1111"])
    make_pdf(tmp_path / "b" / "two.pdf", ["TWO-2222"])
    result = job.compose(entries_for([tmp_path / "a" / "one.pdf", tmp_path / "b" / "two.pdf"]),
                         job.Settings())
    assert [r.caption for r in result.rows] == ["one.pdf", "two.pdf"]
    assert result.verify() == []


def test_text_is_never_printed_below_the_minimum(tmp_path):
    for n in range(8):
        make_pdf(tmp_path / f"f{n}.pdf", [f"CODE-{n}-{i:04d} " * 4 for i in range(30)], size=10)
    result = job.compose(entries_for([tmp_path]), job.Settings(min_text=9))
    assert len(result.rows) == 8
    assert min(r.text_pt for r in result.rows) >= 9 - 0.05
    assert not any(r.forced for r in result.rows)


def test_flatten_keeps_hidden_text_out_of_the_file(tmp_path):
    make_pdf(tmp_path / "one.pdf", ["KEEP-THIS", "", "", "", "", "", "", "", "DROP-THIS"])
    src = sources.open_source(tmp_path / "one.pdf")
    words = {w[4]: w[:4] for w in src.doc[0].get_text("words")}
    x0, y0, x1, y1 = words["KEEP-THIS"]
    chosen = {0: [(x0 - 5, y0 - 5, x1 + 5, y1 + 5)]}
    kept = job.compose([(src, chosen)], job.Settings()).doc[0].get_text()
    assert "KEEP-THIS" in kept
    flat = job.compose([(src, chosen)], job.Settings(flatten=True))
    assert flat.verify() == []
    with pymupdf.open("pdf", flat.to_bytes()) as doc:
        text = doc[0].get_text()
    assert "DROP-THIS" not in text and "KEEP-THIS" not in text  # picture only


def test_verify_notices_a_wrong_box(folder):
    result = job.compose(entries_for([folder]), job.Settings())
    p = result.layout.placements[0]
    result.doc[p.sheet].draw_rect(output.target_rect(p, result.caption_h),
                                  color=(1, 1, 1), fill=(1, 1, 1))
    assert len(result.verify()) == 1


def test_store_remembers_boxes_until_the_file_changes(folder, tmp_path):
    src = sources.open_source(folder / "alpha.pdf")
    path = tmp_path / "state" / "boxes.json"
    store = Store(path)
    assert store.get(src) is None
    store.put(src, {0: [(10.0, 20.0, 110.0, 220.0)], 3: []})
    store.save()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert Store(path).get(src) == {0: [(10.0, 20.0, 110.0, 220.0)]}
    make_pdf(folder / "alpha.pdf", ["CHANGED", "CHANGED AGAIN"])
    assert Store(path).get(sources.open_source(folder / "alpha.pdf")) is None
