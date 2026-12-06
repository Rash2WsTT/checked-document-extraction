"""The demo: examples from saved readings, limits on uploads, the daily allowance."""

import datetime
from pathlib import Path

import pytest

from checked_extraction import demo

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class Stand_in:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def read(self, path):
        self.asked.append(path.name)
        return self.answers[path.name]


def test_examples_show_every_kind_of_result_without_asking_a_model(tmp_path):
    results, out = demo.example_results(EXAMPLES, tmp_path)
    by = {r.file_name: r for r in results}
    assert len(by) == 6
    assert not by["1_invoice_clean.pdf"].flags and by["1_invoice_clean.pdf"].agreement is None
    assert by["2_invoice_wrong_total.pdf"].flags and not by["2_invoice_wrong_total.pdf"].turned_away
    assert not by["3_credit_note_scan.jpg"].flags and by["3_credit_note_scan.jpg"].agreement == 100
    assert by["3_credit_note_scan.jpg"].blur < 20 and by["1_invoice_clean.pdf"].blur is None
    poor = by["4_invoice_poor_photo.jpg"]              # two readers agreed on 97% of it, yet it is too soft to trust
    assert poor.turned_away and 90 <= poor.agreement < 100 and poor.blur > 22
    assert [f.reason for f in poor.flags] == ["Picture too soft (blur 25%, limit 22%): please send a sharper scan or photo."]
    worse = by["5_receipt_poor_photo.jpg"]             # two causes, still one sentence
    assert [f.reason for f in worse.flags] == ["Picture not clear enough to rely on (blur 32%, limit 22%; two readers agree "
                                               "on only 66% of it, limit 90%): please send a sharper scan or photo."]
    assert by["5_receipt_poor_photo.jpg"].turned_away and by["6_invoice_unreadable_photo.jpg"].turned_away
    assert (out / "result.xlsx").exists() and (out / "result.csv").exists()
    assert demo.summary(results) == "6 documents: 2 OK, 1 to check, 3 need a better picture."
    titles, rows = demo.table(results)
    assert titles[1] == "Status" and [row[1] for row in rows] == ["OK", "Check", "OK"]      # only documents with values
    away = demo.away_table(results)
    assert [row["File"] for row in away] == ["4_invoice_poor_photo.jpg", "5_receipt_poor_photo.jpg", "6_invoice_unreadable_photo.jpg"]
    assert away[0] == {"File": "4_invoice_poor_photo.jpg", "Picture blur %": "25",
                       "What to do": "Picture too soft (blur 25%, limit 22%): please send a sharper scan or photo."}
    assert not (EXAMPLES / "reading" / "result.xlsx").exists()        # the examples folder itself is never written to
    screen = demo.screen_table(results)
    assert screen[0]["Reading agreement % (two readers; scans and photos only)"] == "not needed: PDF with text"
    assert screen[2]["Due date"] == "none found" and len(screen) == 3
    assert screen[0]["Total (final amount of the document)"] == "612.39" and screen[0]["Reasons"] == ""
    assert all(isinstance(v, str) for row in screen for v in row.values())


def test_uploads_are_limited():
    ok = [("a.pdf", 1000), ("b.jpg", 2000)]
    assert demo.refusal(ok, left=60) is None
    assert "at least one" in demo.refusal([], left=60)
    assert "at most 5" in demo.refusal([("a.pdf", 1)] * 6, left=60)
    assert "only PDF, JPG and PNG" in demo.refusal([("notes.docx", 10)], left=60)
    assert "larger than 5 MB" in demo.refusal([("big.pdf", 6 * 1024 * 1024)], left=60)
    assert "used up" in demo.refusal(ok, left=5)                        # two files may need six requests


def test_the_daily_allowance_runs_down_and_starts_again_next_day():
    today, tomorrow = datetime.date(2026, 12, 5), datetime.date(2026, 12, 6)
    allowance = demo.Allowance(limit=10)
    assert allowance.left(today) == 10
    allowance.spend(8, today)
    assert allowance.left(today) == 2
    allowance.spend(5, today)
    assert allowance.left(today) == 0
    assert allowance.left(tomorrow) == 10


def test_uploads_are_read_checked_and_kept_inside_the_work_folder(tmp_path):
    results, _ = demo.example_results(EXAMPLES, tmp_path / "examples")
    answer = results[0].document
    reader, second = Stand_in({"mine.jpg": answer}), Stand_in({"mine.jpg": answer})
    lines = []
    results, out, waiting = demo.read_uploads([("../../mine.jpg", b"a picture")], tmp_path / "work", reader, second, say=lines.append)
    assert waiting == 0 and [r.file_name for r in results] == ["mine.jpg"] and results[0].agreement == 100
    assert (tmp_path / "work" / "uploads" / "mine.jpg").exists() and not (tmp_path / "mine.jpg").exists()
    assert reader.asked == ["mine.jpg", "mine.jpg"] and second.asked == ["mine.jpg"]      # the usual reader reads twice
    assert "two readers agree 100%" in lines[0]
    assert [f.code for f in results[0].flags] == ["picture_not_measured"]                 # "a picture" is not a picture


def test_the_screen_opens_and_shows_the_examples():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    screen = AppTest.from_file(str(EXAMPLES.parent / "app.py"), default_timeout=60).run()
    assert not screen.exception
    assert "None" not in screen.dataframe[0].value.to_string()
    statuses = list(screen.dataframe[0].value["Status"])
    assert statuses == ["OK", "Check", "OK"]
    assert list(screen.dataframe[1].value["Picture blur %"]) == ["25", "32", "36"]      # the turned-away pictures, apart
    assert "6 documents: 2 OK, 1 to check, 3 need a better picture." in [s.value for s in screen.subheader]
    assert any("Do not upload real or confidential documents" in w.value for w in screen.warning)
    assert any("no such value on the document" in c.value for c in screen.caption)


def test_reading_again_goes_to_its_own_folder(tmp_path, monkeypatch, capsys):
    import checked_extraction.__main__ as command

    class Quiet:
        def __init__(self, api_key, model):
            self.requests_made, self.usage_log = 0, []

    (tmp_path / "docs").mkdir()
    (tmp_path / ".env").write_text("GEMINI_API_KEY=not-a-real-key")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(command, "GeminiReader", Quiet)
    command.main(["read", "docs", "--run", "3"])
    assert (tmp_path / "docs" / "reading3" / "result.xlsx").exists() and not (tmp_path / "docs" / "reading").exists()


def test_the_command_reads_pictures_twice_unless_told_not_to(tmp_path, monkeypatch, capsys):
    import checked_extraction.__main__ as command

    class Quiet:
        def __init__(self, api_key, model):
            self.requests_made, self.usage_log = 0, []

    asked = []
    monkeypatch.setattr(command, "run", lambda *a, **kw: asked.append(kw) or ([], []))
    (tmp_path / "docs").mkdir()
    (tmp_path / ".env").write_text("GEMINI_API_KEY=not-a-real-key")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(command, "GeminiReader", Quiet)
    command.main(["read", "docs"])
    command.main(["read", "docs", "--read-once"])
    command.main(["read", "docs", "--one-reader"])
    assert [kw["read_twice"] for kw in asked] == [True, False, False]
    assert asked[0]["second"] is not None and asked[2]["second"] is None
    assert "reads each scan and photo twice" in capsys.readouterr().out
