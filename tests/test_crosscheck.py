"""Two readers compared: differing fields are flagged, poor pictures are turned away."""

from decimal import Decimal as D

import pytest
from openpyxl import load_workbook

from checked_extraction.compare import report
from checked_extraction.crosscheck import cross_check
from checked_extraction.reader import DailyLimitReached, ReadingFailed
from checked_extraction.run import run
from checked_extraction.samples import make_set

RED = "FFC7CE"


def column(sheet, starts_with):
    titles = sheet[2 if sheet.title == "Documents" else 1]          # Documents: row 1 counts the results
    return next(c.column for c in titles if str(c.value).startswith(starts_with))


def colour(cell):
    return cell.fill.fgColor.rgb[-6:] if cell.fill.fill_type else None


class Stand_in:
    """A reader that answers from known documents; change(name, doc) may alter an answer; fail holds errors to raise."""

    def __init__(self, answers, change=None, fail=None):
        self.answers, self.change, self.fail, self.asked = answers, change, dict(fail or {}), []

    def read(self, path):
        self.asked.append(path.name)
        if path.name in self.fail:
            raise self.fail[path.name]
        doc = self.answers[path.name]
        return self.change(path.name, doc) if self.change else doc


@pytest.fixture()
def pictures(tmp_path):
    """Six sample documents, as picture files (the stand-in readers never open them) plus one PDF with text inside."""
    samples = make_set(tmp_path / "pdf", 7, 0, seed=11)
    folder = tmp_path / "pictures"
    folder.mkdir()
    answers = {}
    for s in samples[:6]:
        name = s.file_name.replace(".pdf", ".jpg")
        (folder / name).write_bytes(b"a picture")
        answers[name] = s.truth
    last = samples[6]
    (folder / last.file_name).write_bytes((tmp_path / "pdf" / last.file_name).read_bytes())
    answers[last.file_name] = last.truth
    return folder, answers


def test_two_identical_readings_agree_fully(pictures):
    _, answers = pictures
    doc = next(iter(answers.values()))
    check = cross_check(doc, doc)
    assert check.agreement == 1 and check.percent == 100 and check.flags == []


def test_one_differing_field_is_named_with_both_values(pictures):
    _, answers = pictures
    doc = next(iter(answers.values()))
    other = doc.model_copy(update={"total": doc.total + D("10")})
    check = cross_check(doc, other)
    assert [f.field for f in check.flags] == ["total"] and check.flags[0].code == "readers_differ"
    assert str(doc.total) in check.flags[0].reason and str(doc.total + D("10")) in check.flags[0].reason
    assert check.counted - check.same == 1 and check.agreement < 1


def test_empty_fields_do_not_make_a_reading_look_better(pictures):
    from checked_extraction.schema import ExtractedDocument
    a = ExtractedDocument(supplier_name="North Shop", total=D("10.00"))
    b = ExtractedDocument(supplier_name="South Shop", total=D("99.00"))
    check = cross_check(a, b)                       # everything they filled in differs; the many empty fields do not count
    assert check.agreement < D("0.6")
    assert cross_check(ExtractedDocument(), ExtractedDocument()).counted == 2   # only the two always-present fields


def test_89_point_9_percent_is_not_shown_as_90():
    from checked_extraction.crosscheck import CrossCheck
    assert CrossCheck(D("0.899"), 899, 1000).percent == 89


def test_pictures_get_two_readers_and_text_pdfs_one(pictures, tmp_path):
    folder, answers = pictures
    names = sorted(n for n in answers if n.endswith(".jpg"))
    slip, garbage = names[0], names[1]

    def second_view(name, doc):
        if name == slip:                                      # one misread digit in a place no sum covers
            return doc.model_copy(update={"document_number": (doc.document_number or "X") + "7"})
        if name == garbage:                                   # a different document altogether: an invention
            return answers[names[2]].model_copy(update={"supplier_name": "Somebody Else Ltd", "document_number": "ZZ-1"})
        return doc

    first, second = Stand_in(answers), Stand_in(answers, change=second_view)
    out = tmp_path / "out"
    results, waiting = run(folder, out, first, second=second, say=lambda s: None, measure_pictures=False)
    assert not waiting and len(results) == 7
    assert sorted(second.asked) == names                      # the PDF with text inside was not read twice
    by = {r.file_name: r for r in results}
    assert by[slip].agreement < 100 and not by[slip].turned_away
    assert [f.field for f in by[slip].flags] == ["document_number"]
    assert by[garbage].turned_away and by[garbage].agreement < 90
    assert [f.code for f in by[garbage].flags] == ["better_picture"]
    assert all(by[n].agreement == 100 and not by[n].flags for n in names[2:])
    assert by[[n for n in answers if n.endswith(".pdf")][0]].agreement is None

    book = load_workbook(out / "result.xlsx")
    docs, lines = book["Documents"], book["Lines"]
    rows = {r[0].value: r[0].row for r in docs.iter_rows(min_row=3)}
    state, share, number, total = (column(docs, t) for t in ("Status", "Reading agreement", "Invoice / receipt", "Total ("))
    assert docs.cell(rows[slip], state).value == "Check" and colour(docs.cell(rows[slip], number)) == RED
    assert "Two readers disagree on the invoice / receipt number" in docs.cell(rows[slip], column(docs, "Reasons")).value
    assert garbage not in rows                                 # a turned-away picture has no row among the documents
    assert docs.cell(1, 1).value == ("6 documents: 5 OK, 1 to check. 1 more picture needs a sharper scan or photo: "
                                     "see the sheet \"Better picture needed\".")
    away = book["Better picture needed"]
    assert [c.value for c in away[1]] == ["File", "Picture blur %", "What to do"] and away.max_row == 2
    assert away.cell(2, 1).value == garbage and "please send a sharper scan or photo" in away.cell(2, 3).value
    assert away.cell(2, 3).value.startswith("Picture not clear enough to rely on (two readers agree on only")
    assert len(away.cell(2, 3).value.split()) < 30
    assert garbage not in {r[0].value for r in lines.iter_rows(min_row=2)}      # no values given for it anywhere
    pdf_row = rows[[n for n in answers if n.endswith(".pdf")][0]]
    assert docs.cell(pdf_row, share).value == "not needed: PDF with text" and docs.cell(pdf_row, share).font.italic
    csv_text = (out / "result.csv").read_text(encoding="utf-8-sig")
    assert "left out" not in csv_text and "none found" not in csv_text       # the CSV keeps empty cells empty
    csv_rows = [line.split(",") for line in csv_text.splitlines()[1:]]
    assert len(csv_rows) == 7 and csv_rows[-1][:2] == [garbage, "Better picture needed"]   # every file has its row, turned-away last
    assert docs.cell(rows[names[2]], share).value == 100 and docs.cell(rows[names[2]], state).value == "OK"

    again_first, again_second = Stand_in(answers), Stand_in(answers)
    run(folder, out, again_first, second=again_second, say=lambda s: None, measure_pictures=False)
    assert again_first.asked == [] and again_second.asked == []               # nothing is read twice


def test_report_counts_pictures_turned_away(pictures, tmp_path):
    import json
    folder, answers = pictures
    names = sorted(n for n in answers if n.endswith(".jpg"))
    other = lambda name, doc: answers[names[1]].model_copy(update={"supplier_name": "Q", "document_number": "Q"}) if name == names[0] else doc
    results, _ = run(folder, tmp_path / "out", Stand_in(answers), second=Stand_in(answers, change=other), say=lambda s: None, measure_pictures=False)
    (folder / "truth.json").write_text(json.dumps([{"file": n, "document": json.loads(d.model_dump_json()), "planted": None}
                                                   for n, d in answers.items()]), encoding="utf-8")
    text = report(results, folder / "truth.json")
    assert "(Better picture needed): 1 of 7" in text and "(silent mistakes): 0 of 6 marked OK" in text


def test_when_the_second_reader_hits_the_daily_limit_the_document_waits(pictures, tmp_path):
    folder, answers = pictures
    names = sorted(n for n in answers if n.endswith(".jpg"))
    second = Stand_in(answers, fail={names[2]: DailyLimitReached("limit")})
    results, waiting = run(folder, tmp_path / "out", Stand_in(answers), second=second, say=lambda s: None, measure_pictures=False)
    assert [p.name for p in waiting] == names[2:]             # that one and the pictures after it wait
    assert sorted(r.file_name for r in results if r.file_name.endswith(".jpg")) == names[:2]
    later, later_second = Stand_in(answers), Stand_in(answers)
    results, waiting = run(folder, tmp_path / "out", later, second=later_second, say=lambda s: None, measure_pictures=False)
    assert not waiting and later.asked == [] and sorted(later_second.asked) == names[2:]   # first readings were kept


def test_when_the_second_reader_fails_the_document_is_marked_not_passed(pictures, tmp_path):
    folder, answers = pictures
    names = sorted(n for n in answers if n.endswith(".jpg"))
    second = Stand_in(answers, fail={names[0]: ReadingFailed("no answer")})
    results, _ = run(folder, tmp_path / "out", Stand_in(answers), second=second, say=lambda s: None, measure_pictures=False)
    r = next(r for r in results if r.file_name == names[0])
    assert [f.code for f in r.flags] == ["not_cross_checked"] and r.agreement is None and not r.turned_away
