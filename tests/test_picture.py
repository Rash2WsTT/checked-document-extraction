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
    entries = make_ladder(folder / "pdf", folder / "pictures", steps=(0.10, 0.19, 0.30), seed=5)
    truth = {e["file"]: e for e in json.loads((folder / "pictures" / "truth.json").read_text(encoding="utf-8"))}
    return folder / "pictures", entries, truth, made


def test_softness_follows_the_blur_that_was_put_in(ladder):
    folder, entries, _, _ = ladder
    by_step = {}
    for e in entries:
        by_step.setdefault(e["step"], []).append(quality_of(folder / e["file"]).softness)
    clear, soft, poor = by_step[0.10], by_step[0.19], by_step[0.30]
    assert max(clear) < SOFT_LINE < min(soft) and max(soft) <= POOR_LINE + 0.02 < min(poor)
    assert all(abs(s - 0.10) < 0.03 for s in clear) and all(abs(s - 0.19) < 0.035 for s in soft)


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
    assert PictureQuality(0.171).percent == 18 and PictureQuality(0.17).percent == 17 and PictureQuality(None).percent is None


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
    # take the printed terms away from one soft picture, so that nothing proves its dates
    bare = next(e["file"] for e in entries if e["step"] == 0.19)
    answers[bare] = answers[bare].model_copy(update={"payment_terms": None})
    results, waiting = run(folder, tmp_path / "out", Stand_in(answers), second=Stand_in(answers), say=lambda s: None)
    assert not waiting
    by = {r.file_name: r for r in results}
    for e in entries:
        r = by[e["file"]]
        if e["step"] == 0.10:
            assert not r.flags and not r.turned_away and r.blur <= 17, e["file"]
        elif e["step"] == 0.30:
            assert r.turned_away and [f.code for f in r.flags] == ["better_picture"] and "too soft" in r.flags[0].reason
        elif not r.turned_away:                                     # soft: only what nothing proves is marked
            fields = [f.field for f in r.flags]
            assert {f.code for f in r.flags} == {"soft_picture"} and "document_number" in fields
            assert ("issue_date" in fields and "due_date" in fields) == (e["file"] == bare), (e["file"], fields)
            assert not any(f.field in ("total", "subtotal", "supplier_name") for f in r.flags)
    assert any(not by[e["file"]].turned_away for e in entries if e["step"] == 0.19)
    saved = json.loads((tmp_path / "out" / "picture_quality.json").read_text(encoding="utf-8"))
    assert set(saved) == set(by) and all(0 < v < 1 for v in saved.values())

    from openpyxl import load_workbook
    docs = load_workbook(tmp_path / "out" / "result.xlsx")["Documents"]
    titles = [c.value for c in docs[1]]
    blur, number, terms = (next(i for i, t in enumerate(titles) if t.startswith(s)) for s in ("Picture blur", "Invoice / receipt", "Payment terms"))
    rows = {r[0].value: r for r in docs.iter_rows(min_row=2)}
    soft_row = rows[bare]
    assert soft_row[number].fill.fgColor.rgb.endswith("FFC7CE") and isinstance(soft_row[blur].value, int)
    clear = next(e["file"] for e in entries if e["step"] == 0.10)
    assert rows[clear][terms].value == answers[clear].payment_terms and rows[clear][number].fill.fill_type is None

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
        assert by[falls_apart].turned_away and "reading this picture twice" in by[falls_apart].flags[0].reason
        assert all(not by[n].flags for n in names[2:])
        again = Stand_in(answers)
        run(folder, tmp_path / "out", again, second=Stand_in(answers), say=lambda s: None, read_twice=True)
        assert again.asked == []                                    # all three readings were kept
    finally:
        for moved in folder.parent.glob("aside_*"):
            moved.rename(folder / moved.name[len("aside_"):])


def test_soft_flags_leave_dates_alone_when_the_printed_terms_prove_them():
    from datetime import date
    from checked_extraction.schema import ExtractedDocument, LineItem
    quality = PictureQuality(0.19)
    proven = ExtractedDocument(document_number="INV-1", issue_date=date(2026, 3, 1), due_date=date(2026, 3, 31),
                               payment_terms="Net 30", line_items=[LineItem(description="Desk lamp")])
    assert [f.field for f in soft_picture_flags(proven, quality)] == ["document_number"]
    no_terms = proven.model_copy(update={"payment_terms": None, "line_items": [LineItem(description="Cable ties, pack of 100")]})
    assert [f.field for f in soft_picture_flags(no_terms, quality)] == ["document_number", "issue_date", "due_date", "line_items"]
    assert "19%" in soft_picture_flags(no_terms, quality)[0].reason and "17%" in soft_picture_flags(no_terms, quality)[0].reason
    assert [f.field for f in soft_picture_flags(ExtractedDocument(), quality)] == ["document"]
