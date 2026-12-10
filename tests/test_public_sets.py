"""The public test collections: taking the answers out, and counting what the tool has right."""

import io
import json
import shutil
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image

from checked_extraction import public_sets as ps
from checked_extraction.__main__ import main
from checked_extraction.export import Result
from checked_extraction.checks import Flag
from checked_extraction.schema import Adjustment, ExtractedDocument, LineItem, Tax

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_amounts_printed_the_indonesian_way_become_plain_numbers():
    cases = {"60.000": "60000", "24,000": "24000", "91000": "91000", "Rp 165000.00": "165000", "Rp.118.000": "118000",
             "48982.68": "48982.68", "@880": "880", "*46000": "46000", "5.455": "5455", "1.234.567": "1234567",
             "0.00": "0", "(0)": "0", "-60.000": "-60000", "12,5": "12.5"}
    for printed, value in cases.items():
        assert ps.rupiah(printed) == Decimal(value), printed
    assert ps.rupiah("-") is None and ps.rupiah(None) is None and ps.rupiah("12.34.5") is None


def test_quantities_dates_numbers_and_english_amounts():
    assert [ps.count_of(t) for t in ("1X", "x1", "1 x", "2", "1.00xITEMs")] == [1, 1, 1, 2, 1]
    assert ps.day_of("Invoice Date: 05-Nov-2020") == date(2020, 11, 5) and ps.day_of("Due Date : 6-Feb-2007") == date(2007, 2, 6)
    assert ps.day_of("Date: soon") is None
    assert ps.number_of("INVOICE # INV/30-14/832") == "INV/30-14/832"
    assert ps.number_of("Invoice number 8Y6M8d-606") == "8Y6M8d-606" and ps.number_of("INVOICE ID 2076-675") == "2076-675"
    assert ps.number_of("Ref 123") is None                    # an unknown label gives no answer rather than a guess
    assert ps.plain_amount("TOTAL : 1,441.14 EUR") == Decimal("1441.14")
    assert ps.plain_amount("TAX:VAT (6.86%):  19.34 EUR") == Decimal("19.34")
    assert ps.plain_amount("DISCOUNT(2.14%): (-)  9.39") == Decimal("9.39") and ps.plain_amount("TOTAL :") is None


FATURA_ANNOTATION = {
    "TABLE": [[{"bbox": [[4, 458], [534, 368]]}]],
    "DATE": {"bbox": [], "text": "Date: 03-Jan-1994"}, "DUE_DATE": {"bbox": [], "text": "Due Date : 06-Feb-2007"},
    "NUMBER": {"bbox": [], "text": "INVOICE # INV/30-14/832"}, "SELLER_NAME": {"bbox": [], "text": "Mclean-Cochran"},
    "TOTAL": {"bbox": [], "text": "BALANCE DUE : 441.14 EUR"}, "DISCOUNT": {"bbox": [], "text": "DISCOUNT(2.14%): (-)  9.39"},
    "OTHER": {"text": "everything on the page"}, "LOGO": {"bbox": []},
}


def test_fatura_answers_keep_only_what_the_collection_gives():
    assert ps.fatura_answers(FATURA_ANNOTATION) == {
        "number": "INV/30-14/832", "issue_date": "1994-01-03", "due_date": "2007-02-06", "total": "441.14",
        "supplier_name": "Mclean-Cochran", "discount": "9.39", "total_printed_as": "BALANCE DUE"}
    assert ps.fatura_answers({"TABLE": [], "OTHER": {"text": "x"}}) == {}


def test_cord_answers_take_one_line_or_many_and_skip_rows_without_a_price():
    one = {"menu": {"nm": "DONAT GULA", "unitprice": "@11000", "cnt": "1X", "price": "11,000"},
           "sub_total": {"subtotal_price": "11,000", "tax_price": "-"}, "total": {"total_price": "11,000", "cashprice": "11,000"}}
    assert ps.cord_answers(one) == {"total": "11,000", "subtotal": "11,000",
                                    "lines": [{"price": "11,000", "name": "DONAT GULA", "quantity": "1X"}]}
    many = {"menu": [{"nm": "J.STB PROMO", "price": "17500"}, {"nm": "FREE"}, {"nm": ["ES", "TEH"], "cnt": "2", "price": "Rp 8.000"}],
            "sub_total": {"subtotal_price": ["x", "25.500"]}, "total": {}}
    assert ps.cord_answers(many) == {"subtotal": "25.500", "lines": [
        {"price": "17500", "name": "J.STB PROMO"}, {"price": "Rp 8.000", "name": "ES TEH", "quantity": "2"}]}


def picture_bytes(kind="JPEG", size=(60, 80)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, kind)
    return out.getvalue()


def test_prepare_fatura_picks_the_same_pictures_every_time(tmp_path):
    archive = tmp_path / "FATURA2.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("invoices_dataset_final/images/", "")
        for layout in (1, 2, 10):
            for instance in range(5):
                stem = f"Template{layout}_Instance{instance}"
                z.writestr(f"invoices_dataset_final/images/{stem}.jpg", picture_bytes())
                z.writestr(f"invoices_dataset_final/colored_images/{stem}.jpg", b"not used")
                note = dict(FATURA_ANNOTATION, NUMBER={"text": f"Invoice number {layout}-{instance}"})
                z.writestr(f"invoices_dataset_final/Annotations/Original_Format/{stem}.json", json.dumps(note))
    assert ps.prepare_fatura(archive, tmp_path / "a") == 6
    assert ps.prepare_fatura(archive, tmp_path / "b") == 6
    first, again = ps.load_answers(tmp_path / "a"), ps.load_answers(tmp_path / "b")
    assert first == again and first["collection"] == "FATURA" and "CC BY 4.0" in first["credit"]
    names = sorted(first["documents"])
    assert len(names) == 6 and sorted(p.name for p in (tmp_path / "a").glob("*.jpg")) == names
    assert {n.split("_")[0] for n in names} == {"Template1", "Template2", "Template10"}
    stem = names[0][:-4]
    assert first["documents"][names[0]]["number"] == stem.replace("Template", "").replace("_Instance", "-")


def test_prepare_cord_writes_the_pictures_and_saves_large_ones_again(tmp_path, monkeypatch):
    pa = pytest.importorskip("pyarrow")
    import pyarrow.parquet as pq
    small, large = picture_bytes("PNG"), picture_bytes("PNG", size=(900, 700))
    truth = {"gt_parse": {"menu": {"nm": "TEH", "cnt": "1", "price": "5.000"}, "total": {"total_price": "5.000"}}}
    table = pa.table({"image": [{"bytes": small, "path": None}, {"bytes": large, "path": None}],
                      "ground_truth": [json.dumps(truth), json.dumps(truth)]})
    pq.write_table(table, tmp_path / "test.parquet")
    monkeypatch.setattr(ps, "BIG_PICTURE", len(small) + 10)
    assert ps.prepare_cord(tmp_path / "test.parquet", tmp_path / "cord") == 2
    answers = ps.load_answers(tmp_path / "cord")["documents"]
    assert list(answers) == ["cord_test_000.png", "cord_test_001.jpg"]
    assert (tmp_path / "cord" / "cord_test_000.png").read_bytes() == small         # untouched
    assert Image.open(tmp_path / "cord" / "cord_test_001.jpg").size == (900, 700)   # same size, other file type
    assert answers["cord_test_001.jpg"]["saved_again_as_jpeg"] is True and "saved_again_as_jpeg" not in answers["cord_test_000.png"]
    assert answers["cord_test_000.png"]["total"] == "5.000"


def fatura_doc(**changes) -> ExtractedDocument:
    doc = ExtractedDocument(supplier_name="MCLEAN-COCHRAN.", document_number="INV/30-14/ 832", issue_date=date(1994, 1, 3),
                            due_date=date(2007, 2, 6), total=Decimal("441.14"),
                            discounts=[Adjustment(label="Discount", amount=Decimal("9.39"))])
    return doc.model_copy(update=changes)


def test_fatura_scoring_counts_each_field_once_and_only_where_there_is_an_answer():
    answers = ps.fatura_answers(FATURA_ANNOTATION)
    tally = ps.Tally()
    ps.score_fatura("a.jpg", answers, fatura_doc(), tally)
    assert tally.total(ps.MAIN["FATURA"]) == (5, 5) and tally.total(ps.OTHER["FATURA"]) == (1, 1)
    assert "subtotal" not in tally.compared and not tally.misses              # no answer given: not counted
    ps.score_fatura("b.jpg", answers, fatura_doc(document_number="INV/30-14/882", total=None,
                                                 balance_due=Decimal("441.14"), due_date=date(2001, 2, 6)), tally)
    assert tally.total(ps.MAIN["FATURA"]) == (7, 10)
    assert [(m.file, m.field, m.answer, m.read) for m in tally.misses] == [
        ("b.jpg", "number", "INV/30-14/832", "INV/30-14/882"), ("b.jpg", "due_date", "2007-02-06", "2001-02-06"),
        ("b.jpg", "total", "441.14", "nothing")]                            # a total read as balance due is not a total


def cord_doc() -> ExtractedDocument:
    return ExtractedDocument(
        doc_type="receipt", total=Decimal("174.600"), subtotal=Decimal("194000"),
        taxes=[Tax(label="PB1", amount=Decimal("5.455"))],
        line_items=[LineItem(description="Avocado coffee", quantity=Decimal("1"), amount=Decimal("61.000")),
                    LineItem(description="ICE BLACKCOFFE", quantity=Decimal("3"), amount=Decimal("82.000")),
                    LineItem(description="Something else", quantity=Decimal("1"), amount=Decimal("61.000"))])


CORD_ANSWERS = {"total": "174,600", "subtotal": "194,000", "tax": "5.455", "lines": [
    {"price": "82,000", "name": "ICE BLACKCOFFE", "quantity": "2"},
    {"price": "61,000", "name": "AVOCADO COFFEE", "quantity": "1X"},
    {"price": "51,000", "name": "CHIKEN KATSU FF", "quantity": "1"}]}


def test_cord_scoring_matches_lines_by_price_and_tells_digits_from_size():
    tally = ps.Tally()
    ps.score_cord("r.png", CORD_ANSWERS, cord_doc(), tally)
    assert tally.right == {"total": 1, "subtotal": 1, "tax": 1, "line price": 2, "line quantity": 1, "line name": 2}
    assert tally.compared == {"total": 1, "subtotal": 1, "tax": 1, "line price": 3, "line quantity": 3, "line name": 3}
    # 174.600 has the right digits and the wrong size; 194000 has both; 5.455 means 5,455 and is shown as 5.455
    assert tally.shown == {"total": 0, "subtotal": 1, "tax": 0, "line price": 0}
    assert ("r.png", "line price", "CHIKEN KATSU FF: 51,000", "nothing") in [(m.file, m.field, m.answer, m.read) for m in tally.misses]
    assert ("r.png", "line quantity", "ICE BLACKCOFFE: 2", "3") in [(m.file, m.field, m.answer, m.read) for m in tally.misses]


def test_shares_are_cut_off_never_rounded_up_and_the_bar_is_exact():
    assert ps._share(899, 1000) == "899 of 1000 (89.9%)" and ps._share(8999, 10000) == "8999 of 10000 (89.9%)"
    assert ps._share(2, 3) == "2 of 3 (66.6%)" and ps._share(0, 0) == "no answers given"
    assert ps._bar(9, 10) == "MET." and ps._bar(899, 1000) == "MISSED." and ps._bar(0, 0) == "Nothing to compare."


def test_the_report_counts_only_pictures_that_were_given_values():
    answers = {"collection": "FATURA", "credit": ps.CREDIT["FATURA"], "picked": "three pictures",
               "documents": {name: ps.fatura_answers(FATURA_ANNOTATION) for name in ("a.jpg", "b.jpg", "c.jpg", "d.jpg")}}
    away = Flag(field="document", code="better_picture", reason="Picture too soft (blur 30%, limit 22%): please send a sharper scan or photo.")
    results = [Result("a.jpg", fatura_doc(), [], agreement=100, has_text=False, blur=12),
               Result("b.jpg", fatura_doc(total=Decimal("441.74")), [Flag(field="total", code="sum", reason="does not add up")], has_text=False, blur=12),
               Result("c.jpg", fatura_doc(document_number="X"), [away], turned_away=True, has_text=False, blur=30)]
    text = ps.report(results, answers, waiting=1)
    assert "NOT FINISHED: 1 pictures are still waiting" in text and "Pictures read: 3 of 4" in text
    assert "given values: 2 (1 marked OK, 1 marked Check; 0 of them carry the soft-picture mark)" in text
    assert "turned away (Better picture needed): 1" in text
    assert "Total: 1 of 2 (50.0%)" in text and "ALL MAIN FIELDS: 9 of 10 (90.0%)" in text and "Bar: at least 90%. MET." in text
    assert "Main fields the usual reader had right on them: 4 of 5 (80.0%)" in text
    assert "b.jpg | Total | 441.14 | 441.74" in text and "c.jpg | Invoice number" not in text   # turned away: not in the count
    assert "on 2 of these invoices the collection's total is printed under the label BALANCE DUE" in text


def test_counting_again_from_saved_readings_sends_nothing(tmp_path, capsys):
    source, out = tmp_path / "set", tmp_path / "results"
    source.mkdir()
    shutil.copy(EXAMPLES / "3_receipt_photo.jpg", source / "cord_test_000.jpg")
    shutil.copy(EXAMPLES / "5_receipt_soft_photo.jpg", source / "cord_test_001.jpg")
    for folder in ("readings", "second_readings", "repeat_readings"):
        (out / folder).mkdir(parents=True)
    for n, example in enumerate(("3_receipt_photo.jpg", "5_receipt_soft_photo.jpg")):
        first = EXAMPLES / "reading" / "readings" / f"{example}.json"
        shutil.copy(first, out / "readings" / f"cord_test_00{n}.jpg.json")
        shutil.copy(EXAMPLES / "reading" / "second_readings" / f"{example}.json", out / "second_readings" / f"cord_test_00{n}.jpg.json")
        if n == 0:
            shutil.copy(first, out / "repeat_readings" / f"cord_test_00{n}.jpg.json")
    read = ExtractedDocument.model_validate_json((out / "readings" / "cord_test_000.jpg.json").read_text(encoding="utf-8"))
    documents = {"cord_test_000.jpg": {"total": f"{read.total:,.2f}", "lines": [{"price": str(read.line_items[0].amount)}]},
                 "cord_test_001.jpg": {"total": "1"}}
    (source / ps.ANSWERS).write_text(json.dumps({"collection": "CORD", "credit": ps.CREDIT["CORD"], "picked": "two",
                                                 "documents": documents}), encoding="utf-8")
    assert main(["score", str(source), "--out", str(out)]) == 0
    text = (out / "public_report.txt").read_text(encoding="utf-8")
    assert "NOT FINISHED: 1 pictures are still waiting" in text          # the second picture has no repeat reading yet
    assert "Pictures read: 1 of 2" in text and "ALL MAIN FIELDS: 2 of 2 (100.0%)" in text
    assert "ALL MAIN FIELDS, right size too: 2 of 2 (100.0%). MET." in text
    assert "Report:" in capsys.readouterr().out
    assert main(["score", str(tmp_path), "--out", str(out)]) == 2        # no answers.json there


def test_prepare_refuses_to_run_twice_and_says_when_the_file_is_missing(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["prepare", "fatura"]) == 2 and "Not found" in capsys.readouterr().out
    (tmp_path / "there").mkdir()
    (tmp_path / "there" / ps.ANSWERS).write_text("{}", encoding="utf-8")
    (tmp_path / "f.zip").write_bytes(b"")
    assert main(["prepare", "fatura", "--from", str(tmp_path / "f.zip"), "--to", str(tmp_path / "there")]) == 0
    assert "Already prepared" in capsys.readouterr().out
