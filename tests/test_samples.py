import json

import pytest

pytest.importorskip("reportlab")
from pypdf import PdfReader

from checked_extraction.checks import review
from checked_extraction.samples import make_set

EXPECTED = {
    "wrong_total": {"total_mismatch"},
    "wrong_tax": {"total_mismatch", "tax_rate_mismatch"},
    "wrong_line": {"line_mismatch"},
    "wrong_subtotal": {"subtotal_mismatch"},
    "wrong_section": {"section_mismatch"},
    "wrong_balance": {"balance_mismatch"},
}


@pytest.fixture(scope="module")
def sample_set(tmp_path_factory):
    folder = tmp_path_factory.mktemp("samples")
    return folder, make_set(folder, n_clean=120, n_planted=120, seed=7)


def page_text(path):
    return "\n".join(page.extract_text() for page in PdfReader(str(path)).pages)


def test_every_correct_sample_passes_every_check(sample_set):
    folder, samples = sample_set
    clean = [s for s in samples if s.planted is None]
    assert len(clean) == 120
    for s in clean:
        flags = review(s.truth, text=page_text(folder / s.file_name))
        assert flags == [], (s.file_name, flags)


def test_every_planted_error_is_caught(sample_set):
    folder, samples = sample_set
    planted = [s for s in samples if s.planted]
    assert len(planted) == 120
    assert {s.planted for s in planted} == set(EXPECTED)          # every kind of mistake appears
    for s in planted:
        found = {f.code for f in review(s.truth, text=page_text(folder / s.file_name))}
        assert found & EXPECTED[s.planted], (s.file_name, s.planted, found)


def test_the_samples_vary_the_way_real_documents_do(sample_set):
    _, samples = sample_set
    docs = [s.truth for s in samples]
    invoices = [d for d in docs if d.doc_type == "invoice"]
    assert {d.doc_type for d in docs} == {"invoice", "receipt"}
    assert {s.layout for s in samples if s.truth.doc_type == "invoice"} == {"A", "B"}
    assert any(len(d.taxes) == 2 for d in invoices), "two taxes on one invoice"
    assert any(not d.taxes for d in invoices), "an invoice with no tax"
    assert any(d.sections for d in invoices), "lines grouped in sections"
    assert any(d.discounts for d in invoices), "a discount on the whole document"
    assert any(l.discount for d in invoices for l in d.line_items), "a discount on one line"
    assert any(d.charges for d in invoices), "a delivery charge"
    assert any(d.amount_paid is not None for d in invoices), "a deposit already paid"
    assert any(d.charges for d in docs if d.doc_type == "receipt"), "a service charge on a receipt"
    assert any(l.tax_rate is not None for d in invoices for l in d.line_items), "tax rates per line"
    assert any(d.is_credit_note for d in invoices), "a credit note"
    assert any(len(d.line_items) > 20 for d in invoices), "a long invoice"


def test_a_long_invoice_runs_over_two_pages_and_still_passes(sample_set):
    folder, samples = sample_set
    long_clean = [s for s in samples if len(s.truth.line_items) > 20 and s.planted is None]
    assert long_clean
    for s in long_clean:
        reader = PdfReader(str(folder / s.file_name))
        assert len(reader.pages) == 2
        text = "\n".join(page.extract_text() for page in reader.pages)
        assert "Carried forward" in text and "Brought forward" in text
        assert review(s.truth, text=text) == []


def test_the_same_seed_gives_the_same_documents(tmp_path):
    make_set(tmp_path / "one", 3, 3, seed=11)
    make_set(tmp_path / "two", 3, 3, seed=11)
    assert json.loads((tmp_path / "one" / "truth.json").read_text()) == json.loads((tmp_path / "two" / "truth.json").read_text())


def test_scans_are_pictures_with_no_text_inside_and_the_same_answers(tmp_path):
    pytest.importorskip("pypdfium2")
    from PIL import Image

    from checked_extraction.samples import make_scans

    source = tmp_path / "clean"
    made = make_set(source, 40, 0, seed=5)
    names = make_scans(source, tmp_path / "scans", seed=5)
    assert len(names) == 40
    assert {n.rsplit("_", 1)[1] for n in names} >= {"scan.jpg", "photo.jpg", "scan.pdf"} or \
           {n.rsplit("_", 1)[1] for n in names} >= {"scan.jpg", "photo.jpg", "photo.pdf"}
    before = json.loads((source / "truth.json").read_text())
    after = json.loads((tmp_path / "scans" / "truth.json").read_text())
    assert [e["document"] for e in before] == [e["document"] for e in after]
    assert [e["file"] for e in after] == names
    for name, sample in zip(names, made):
        path = tmp_path / "scans" / name
        if name.endswith(".jpg"):
            with Image.open(path) as picture:
                assert picture.width > 300 and picture.height > 300
        else:
            reader = PdfReader(str(path))
            assert len(reader.pages) == 2 and len(sample.truth.line_items) > 20
            assert "".join(page.extract_text() or "" for page in reader.pages).strip() == ""


def test_harder_levels_give_smaller_rougher_pictures_and_the_same_answers(tmp_path):
    pytest.importorskip("pypdfium2")
    from PIL import Image

    from checked_extraction.samples import make_scans

    source = tmp_path / "clean"
    make_set(source, 6, 0, seed=9)
    widths = []
    for level in (1, 2, 3):
        names = make_scans(source, tmp_path / f"level{level}", seed=9, level=level)
        truth = json.loads((tmp_path / f"level{level}" / "truth.json").read_text())
        assert [e["document"] for e in truth] == [e["document"] for e in json.loads((source / "truth.json").read_text())]
        first = next(n for n in names if n.endswith(".jpg"))
        with Image.open(tmp_path / f"level{level}" / first) as picture:
            widths.append(picture.width)
    assert widths[0] > widths[1] > widths[2]
    with pytest.raises(ValueError):
        make_scans(source, tmp_path / "level4", seed=9, level=4)
