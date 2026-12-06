import json
from decimal import Decimal as D

import pytest

pytest.importorskip("reportlab")

from helpers import Busy, FakeReader, as_printed_answer

from checked_extraction.compare import report
from checked_extraction.reader import (DailyLimitReached, Reading, ReadingFailed, load_key, to_document)
from checked_extraction.run import run
from checked_extraction.samples import make_set


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp("docs")
    made = make_set(folder, n_clean=30, n_planted=30, seed=21)
    return folder, {s.file_name: s.truth for s in made}, made


def test_a_perfect_copyist_gives_back_exactly_what_was_printed(samples):
    _, truths, _ = samples
    for name, truth in truths.items():
        again = to_document(Reading.model_validate(as_printed_answer(truth)))
        assert again == truth, name


def test_whole_run_with_a_perfect_reader(samples, tmp_path):
    folder, truths, made = samples
    reader = FakeReader(truths)
    lines = []
    results, waiting = run(folder, tmp_path / "out", reader, say=lines.append)
    assert waiting == [] and len(results) == 60 and reader.requests_made == 60
    planted = {s.file_name for s in made if s.planted}
    assert {r.file_name for r in results if r.flags} == planted         # every planted mistake, and nothing else
    assert (tmp_path / "out" / "result.xlsx").exists() and (tmp_path / "out" / "result.csv").exists()
    text = report(results, folder / "truth.json")
    assert "Documents with every field read correctly: 60 of 60" in text
    assert "marked Check or turned away: 30 of 30" in text and "(false alarms): 0 of 30" in text
    assert "Differences (0)" in text


def test_a_second_run_reads_nothing_again(samples, tmp_path):
    folder, truths, _ = samples
    run(folder, tmp_path / "out", FakeReader(truths), limit=5, say=lambda _: None)
    second = FakeReader(truths)
    results, waiting = run(folder, tmp_path / "out", second, limit=10, say=lambda _: None)
    assert second.requests_made == 10 and len(results) == 15 and len(waiting) == 45


def test_a_misread_total_is_caught_and_listed(samples, tmp_path):
    folder, truths, made = samples
    victim = next(s.file_name for s in made if not s.planted)

    def misread(name, answer):
        if name == victim:
            answer["total"] = "9,999.99"

    results, _ = run(folder, tmp_path / "out", FakeReader(truths, change=misread), say=lambda _: None)
    hit = next(r for r in results if r.file_name == victim)
    assert any(f.field == "total" for f in hit.flags)
    text = report(results, folder / "truth.json")
    assert f"{victim} | total |" in text and "(false alarms): 1 of 30" in text


def test_text_that_is_not_a_number_sends_the_document_to_a_person(samples):
    _, truths, _ = samples
    answer = as_printed_answer(next(iter(truths.values())))
    answer["total"] = "see overleaf"
    doc = to_document(Reading.model_validate(answer))
    assert doc.total is None
    assert any("see overleaf" in note for note in doc.outside_this_version)


def test_signs_are_put_right_side_up():
    answer = {
        "doc_type": "invoice", "is_credit_note": False, "supplier_name": " Oakline Electrical ", "document_number": "INV-1",
        "issue_date": "2026-09-09", "due_date": None, "payment_terms": " Net 30 ", "currency": "$",
        "line_items": [{"section": None, "description": "Cable", "quantity": "2", "unit_price": "10.00",
                        "discount": "-1.00", "tax_rate": None, "amount": "19.00"}],
        "sections": [], "subtotal": "19.00", "discounts": [{"label": "Discount", "amount": "(0.95)"}], "charges": [],
        "taxes": [{"label": "Withholding tax", "rate": "2%", "amount": "-0.36", "withheld": True}],
        "rounding": None, "total": "17.69", "tax_included": False, "amount_paid": None, "balance_due": None,
        "outside_this_version": [" stamp over the total ", " "],
    }
    doc = to_document(Reading.model_validate(answer))
    assert doc.supplier_name == "Oakline Electrical" and doc.currency == "$"
    assert doc.payment_terms == "Net 30" and doc.outside_this_version == ["stamp over the total"]
    assert doc.line_items[0].discount == D("1.00") and doc.discounts[0].amount == D("0.95")
    assert doc.taxes[0].amount == D("0.36") and doc.taxes[0].rate == D("2")


def test_the_request_asks_for_payment_terms_and_not_for_footers():
    from checked_extraction.reader import INSTRUCTIONS
    wanted = Reading.model_json_schema()
    assert "payment_terms" in wanted["required"] and "unclear" not in wanted["properties"]
    assert "payment_terms:" in INSTRUCTIONS and "unclear" not in INSTRUCTIONS
    assert "Do not list small print at the foot of the page" in INSTRUCTIONS and "a sample" in INSTRUCTIONS
    assert [line.split(".")[0] for line in INSTRUCTIONS.splitlines() if line[:1].isdigit()] == [str(n) for n in range(1, 15)]
    assert all("default" not in spec for spec in wanted["properties"].values())     # the same plain form as the fields Google accepted


def test_busy_for_a_minute_then_fine(samples):
    folder, truths, made = samples
    reader = FakeReader(truths, fail=[Busy("slow down"), Busy("slow down"), None])
    doc = reader.read(folder / made[0].file_name)
    assert doc == made[0].truth and reader.slept.count(65) == 2 and reader.requests_made == 3


def test_daily_limit_stops_the_run_and_keeps_what_was_read(samples, tmp_path):
    folder, truths, _ = samples
    reader = FakeReader(truths, fail=[None, None, Busy("quota"), Busy("quota"), Busy("quota")])
    lines = []
    results, waiting = run(folder, tmp_path / "out", reader, say=lines.append)
    assert len(results) == 2 and len(waiting) == 58
    assert any("stopped" in line for line in lines)
    with pytest.raises(DailyLimitReached):
        FakeReader(truths, fail=[Busy("q")] * 3).read(folder / sorted(truths)[0])


def test_requests_are_spaced_out(samples):
    folder, truths, made = samples
    reader = FakeReader(truths)
    reader.read(folder / made[0].file_name)
    reader.now += 1.0                                   # one second later
    reader.read(folder / made[1].file_name)
    assert reader.slept == [3.5]                        # waits out the rest of the 4.5 seconds


def test_a_document_that_cannot_be_read_is_marked_not_dropped(samples, tmp_path):
    folder, truths, _ = samples
    broken = FakeReader(truths, change=lambda name, answer: answer.pop("total"))    # an answer missing a field
    results, _ = run(folder, tmp_path / "out", broken, limit=1, say=lambda _: None)
    assert results[0].flags[0].code == "not_read"
    with pytest.raises(ReadingFailed):
        FakeReader(truths).read(folder / "notes.docx")


def test_the_key_is_found_in_env_file_or_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ReadingFailed):
        load_key(tmp_path)
    (tmp_path / ".env").write_text('GEMINI_API_KEY="abc-123"\n', encoding="utf-8")
    assert load_key(tmp_path) == "abc-123"
    monkeypatch.setenv("GEMINI_API_KEY", "from-environment")
    assert load_key(tmp_path) == "from-environment"


def test_the_key_never_appears_in_an_error_message(samples):
    folder, truths, made = samples

    class Leaky(Exception):
        status_code = 400

    reader = FakeReader(truths, fail=[Leaky("bad request for key not-a-real-key")])
    with pytest.raises(ReadingFailed) as caught:
        reader.read(folder / made[0].file_name)
    assert "not-a-real-key" not in str(caught.value) and "[key hidden]" in str(caught.value)


def test_command_line_without_a_key_explains_what_to_do(tmp_path, monkeypatch, capsys):
    from checked_extraction.__main__ import main
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "docs").mkdir()
    assert main(["read", "docs"]) == 2
    assert "GEMINI_API_KEY=your key" in capsys.readouterr().out


def test_command_line_reads_a_folder_and_finds_truth_by_itself(samples, tmp_path, monkeypatch, capsys):
    import checked_extraction.__main__ as cli
    folder, truths, _ = samples
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(cli, "GeminiReader", lambda api_key, model: FakeReader(truths))
    assert cli.main(["read", str(folder), "--out", str(tmp_path / "out"), "--limit", "4"]) == 0
    shown = capsys.readouterr().out
    assert "Done: 4 documents" in shown and "Still waiting to be read: 56" in shown
    assert "READING REPORT" in shown and (tmp_path / "out" / "report.txt").exists()
    assert "not-a-real-key" not in shown


def test_report_counts_documents_marked_ok_although_a_value_is_wrong(tmp_path):
    from checked_extraction.checks import review
    from checked_extraction.compare import report
    from checked_extraction.export import Result
    from checked_extraction.samples import make_set

    samples = make_set(tmp_path, 4, 0, seed=3)
    results = [Result(s.file_name, s.truth, review(s.truth)) for s in samples]
    assert "(silent mistakes): 0 of 4 marked OK" in report(results, tmp_path / "truth.json")
    wrong = samples[0].truth.model_copy(update={"supplier_name": "Somebody Else Ltd"})   # no sum can catch a wrong name
    results[0] = Result(samples[0].file_name, wrong, review(wrong))
    text = report(results, tmp_path / "truth.json")
    assert "(silent mistakes): 1 of 4 marked OK" in text
    assert "Marked OK although a value was read wrongly (1):\n  " + samples[0].file_name in text
