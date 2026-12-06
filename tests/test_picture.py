"""The picture-quality measure: how soft a scan or photo is, and what the run does with it."""

import json
from decimal import Decimal as D

import pytest

pytest.importorskip("reportlab")
pytest.importorskip("pypdfium2")
pytest.importorskip("numpy")
from PIL import Image

from checked_extraction import samples
from checked_extraction.picture import POOR_LINE, SOFT_LINE, PictureQuality, measure, pictures_in, quality_of
from checked_extraction.run import run, soft_picture_flags
from checked_extraction.samples import make_ladder, make_scans, make_set


class Stand_in:
    """A reader that answers from known documents. `later` holds what it answers the second time it is asked."""

    def __init__(self, answers, later=None):
        self.answers, self.later, self.asked = answers, later or {}, []

    def read(self, path):
        again = path.name in self.asked
        self.asked.append(path.name)
        return self.later[path.name] if again and path.name in self.later else self.answers[path.name]


@pytest.fixture(scope="module")
def ladder(tmp_path_factory):
    """Four documents with printed payment terms, each as pictures at three softness steps."""
    folder = tmp_path_factory.mktemp("ladder")
    made = make_set(folder / "pdf", 4, 0, seed=5, receipt_share=0.0, print_terms=True)
    entries = make_ladder(folder / "pdf", folder / "pictures", steps=(0.10, 0.21, 0.30), seed=5)
    truth = {e["file"]: e for e in json.loads((folder / "pictures" / "truth.json").read_text(encoding="utf-8"))}
    return folder / "pictures", entries, truth, made


def test_softness_follows_the_blur_that_was_put_in(ladder):
    folder, entries, _, _ = ladder
    by_step = {}
    for e in entries:
        by_step.setdefault(e["step"], []).append(quality_of(folder / e["file"]).softness)
    clear, soft, poor = by_step[0.10], by_step[0.21], by_step[0.30]
    assert max(clear) < SOFT_LINE < min(soft) and max(soft) <= POOR_LINE + 0.02 < min(poor)
    assert all(abs(s - 0.10) < 0.03 for s in clear) and all(abs(s - 0.21) < 0.035 for s in soft)


def test_the_tilt_is_found_and_a_page_on_its_side_is_still_measured(ladder):
    folder, entries, _, _ = ladder
    name = next(e["file"] for e in entries if e["step"] == 0.10 and e["file"].endswith(".jpg"))
    with Image.open(folder / name) as picture:
        upright = measure(picture)
        turned = measure(picture.rotate(90, expand=True))
        level = measure(picture.rotate(upright.tilt, expand=True, fillcolor="white"))
    assert abs(level.tilt) <= 0.4                                   # turned back by what was found, it is level
    assert turned.softness < SOFT_LINE and abs(turned.softness - upright.softness) < 0.05


def test_a_picture_with_no_text_is_not_measured_and_nothing_breaks(tmp_path):
    assert measure(Image.new("RGB", (800, 1000), "white")).softness is None
    assert measure(Image.new("L", (20, 20), 128)).softness is None
    assert measure(Image.effect_noise((600, 800), 30)).softness is None
    (tmp_path / "broken.jpg").write_bytes(b"not a picture")
    assert quality_of(tmp_path / "broken.jpg") == PictureQuality(None)
    assert PictureQuality(0.201).percent == 21 and PictureQuality(0.20).percent == 20 and PictureQuality(None).percent is None


def test_a_scanned_pdf_counts_by_its_softest_page(tmp_path):
    source = tmp_path / "pdf"
    made = None
    for seed in range(1, 40):                                       # a set that holds a two-page invoice
        made = make_set(source, 4, 0, seed=seed, receipt_share=0.0)
        if any(len(s.truth.line_items) > 30 for s in made):
            break
    names = make_scans(source, tmp_path / "scans", level=1)
    long_scan = next(n for n in names if n.endswith(".pdf"))
    pages = pictures_in(tmp_path / "scans" / long_scan)
    assert len(pages) == 2
    assert quality_of(tmp_path / "scans" / long_scan).softness == max(measure(p).softness for p in pages)


def test_the_run_marks_soft_pictures_and_turns_poor_ones_away(ladder, tmp_path):
    folder, entries, truth, _ = ladder
    from checked_extraction.schema import ExtractedDocument
    answers = {name: ExtractedDocument.model_validate(e["document"]) for name, e in truth.items()}
    results, waiting = run(folder, tmp_path / "out", Stand_in(answers), second=Stand_in(answers), say=lambda s: None)
    assert not waiting
    by = {r.file_name: r for r in results}
    saved = json.loads((tmp_path / "out" / "picture_quality.json").read_text(encoding="utf-8"))
    assert set(saved) == set(by) and all(0 < v < 1 for v in saved.values())
    clear = [n for n, v in saved.items() if v <= SOFT_LINE]
    soft = [n for n, v in saved.items() if SOFT_LINE < v <= POOR_LINE]
    poor = [n for n, v in saved.items() if v > POOR_LINE]
    assert clear and soft and poor                                  # the ladder holds every kind
    for name in clear:
        assert not by[name].flags and not by[name].turned_away and by[name].blur <= 20, name
    for name in poor:
        r = by[name]
        assert r.turned_away and [f.code for f in r.flags] == ["better_picture"]
        assert r.flags[0].reason == f"Picture too soft (blur {r.blur}%, limit 22%): please send a sharper scan or photo."
    for name in soft:                                               # soft: the number is marked, in one sentence, nothing else
        r = by[name]
        assert [(f.field, f.code) for f in r.flags] == [("document_number", "soft_picture")] and not r.turned_away
        assert r.flags[0].reason == f"Soft picture (blur {r.blur}%): compare the invoice number with the picture."

    from openpyxl import load_workbook
    book = load_workbook(tmp_path / "out" / "result.xlsx")
    docs, away = book["Documents"], book["Better picture needed"]
    assert docs.cell(1, 1).value.startswith(f"{len(clear) + len(soft)} documents: {len(clear)} OK, {len(soft)} to check. {len(poor)} more pictures need")
    titles = [c.value for c in docs[2]]
    blur, number, terms, due = (next(i for i, t in enumerate(titles) if t.startswith(s))
                                for s in ("Picture blur", "Invoice / receipt", "Payment terms", "Due date"))
    rows = {r[0].value: r for r in docs.iter_rows(min_row=3)}
    assert set(rows) == set(clear) | set(soft)                      # turned-away pictures have no row here
    soft_row = rows[soft[0]]
    assert soft_row[number].fill.fgColor.rgb.endswith("FFC7CE") and isinstance(soft_row[blur].value, int)
    assert soft_row[due].fill.fill_type is None                     # dates are not marked on a soft picture
    assert rows[clear[0]][terms].value == answers[clear[0]].payment_terms and rows[clear[0]][number].fill.fill_type is None
    listed = {r[0].value: r for r in away.iter_rows(min_row=2)}
    assert set(listed) == set(poor) and all(r[1].value > 22 and "Picture too soft" in r[2].value for r in listed.values())

    lines_off, _ = run(folder, tmp_path / "off", Stand_in(answers), second=Stand_in(answers), say=lambda s: None,
                       soft_line=None, poor_line=None)
    assert all(not r.flags and r.blur is not None for r in lines_off)        # measured and shown, but not acted on


def test_reading_twice_flags_a_reading_that_changes(ladder, tmp_path):
    folder, entries, truth, _ = ladder
    from checked_extraction.schema import ExtractedDocument
    names = [e["file"] for e in entries if e["step"] == 0.10]
    for extra in set(truth) - set(names):
        (folder / extra).rename(folder.parent / ("aside_" + extra)) if (folder / extra).exists() else None
    try:
        answers = {n: ExtractedDocument.model_validate(truth[n]["document"]) for n in names}
        wavers, falls_apart = names[0], names[1]
        later = {wavers: answers[wavers].model_copy(update={"document_number": "INV-0000"}),
                 falls_apart: ExtractedDocument(supplier_name="Other", document_number="X", total=D("1.00"))}
        first = Stand_in(answers, later=later)
        results, waiting = run(folder, tmp_path / "out", first, second=Stand_in(answers), say=lambda s: None, read_twice=True)
        by = {r.file_name: r for r in results}
        assert not waiting and first.asked.count(wavers) == 2
        assert [(f.field, f.code) for f in by[wavers].flags] == [("document_number", "reading_wavers")]
        assert "reading twice, gave two answers" in by[wavers].flags[0].reason and "INV-0000" in by[wavers].flags[0].reason
        assert by[falls_apart].turned_away and len(by[falls_apart].flags) == 1
        assert "read twice, the usual reader gave the same value for only" in by[falls_apart].flags[0].reason
        assert by[falls_apart].flags[0].reason.endswith(": please send a sharper scan or photo.")
        assert all(not by[n].flags for n in names[2:])
        again = Stand_in(answers)
        run(folder, tmp_path / "out", again, second=Stand_in(answers), say=lambda s: None, read_twice=True)
        assert again.asked == []                                    # all three readings were kept
    finally:
        for moved in folder.parent.glob("aside_*"):
            moved.rename(folder / moved.name[len("aside_"):])


def test_a_difference_both_checks_see_is_written_once(ladder, tmp_path):
    folder, entries, truth, _ = ladder
    from checked_extraction.schema import ExtractedDocument
    name = next(e["file"] for e in entries if e["step"] == 0.10)
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / name).write_bytes((folder / name).read_bytes())
    right = ExtractedDocument.model_validate(truth[name]["document"])
    odd = right.model_copy(update={"supplier_name": right.supplier_name + " Ltd"})
    first = Stand_in({name: odd}, later={name: right})              # the usual reader: odd first, right the second time
    results, _ = run(tmp_path / "in", tmp_path / "out", first, second=Stand_in({name: right}), say=lambda s: None, read_twice=True)
    assert [(f.field, f.code) for f in results[0].flags] == [("supplier_name", "readers_differ")]


def test_on_a_soft_picture_only_the_number_is_marked():
    from datetime import date
    from checked_extraction.schema import ExtractedDocument, LineItem
    quality = PictureQuality(0.205)
    invoice = ExtractedDocument(document_number="INV-1", issue_date=date(2026, 3, 1), due_date=date(2026, 3, 31),
                                line_items=[LineItem(description="Cable ties, pack of 100")])
    flags = soft_picture_flags(invoice, quality)
    assert [(f.field, f.code) for f in flags] == [("document_number", "soft_picture")]
    assert flags[0].reason == "Soft picture (blur 21%): compare the invoice number with the picture."
    receipt = invoice.model_copy(update={"doc_type": "receipt"})
    assert soft_picture_flags(receipt, quality)[0].reason == "Soft picture (blur 21%): compare the receipt number with the picture."
    assert soft_picture_flags(ExtractedDocument(), quality) == []       # no number was read: nothing to compare
