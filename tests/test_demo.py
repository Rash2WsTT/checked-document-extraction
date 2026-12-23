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
    assert not by["1_invoice_correct.pdf"].flags and by["1_invoice_correct.pdf"].agreement is None
    wrong_line = by["2_invoice_line_mistake.pdf"]      # a mistake on the document itself, said in one line
    assert not wrong_line.turned_away
    assert wrong_line.flags[0].reason == "Line 1: 12 x 31.90 is 382.80 but the line says 482.80."
    assert not by["3_receipt_photo.jpg"].flags and by["3_receipt_photo.jpg"].agreement == 100
    assert by["3_receipt_photo.jpg"].blur < 20 and by["1_invoice_correct.pdf"].blur is None
    credit_note = by["4_credit_note_scan.jpg"]         # a wrong tax on a scan, caught by the sums
    assert credit_note.flags[0].reason == "GST at 5% of -481.45 would be -24.07 but the document says -14.07."
    soft = by["5_receipt_soft_photo.jpg"]              # both readers gave R-78351; the picture says R-76351
    assert soft.agreement == 100 and 20 < soft.blur <= 22 and not soft.turned_away
    assert soft.document.document_number == "R-78351"
    assert [(f.field, f.reason) for f in soft.flags] == [
        ("document_number", "Soft picture (blur 22%): compare the receipt number with the picture.")]
    nobody = by["6_invoice_unreadable_photo.jpg"]      # two causes, still one sentence
    assert nobody.turned_away
    assert [f.reason for f in nobody.flags] == ["Picture not clear enough to rely on (blur 36%, limit 22%; two readers agree "
                                                "on only 4% of it, limit 90%): please send a sharper scan or photo."]
    assert (out / "result.xlsx").exists() and (out / "result.csv").exists()
    assert demo.summary(results) == "6 documents: 2 OK, 3 to check, 1 needs a better picture."
    titles, rows = demo.table(results)
    assert titles[1] == "Status" and [row[1] for row in rows] == ["OK", "Check", "OK", "Check", "Check"]   # only documents with values
    away = demo.away_table(results)
    assert away == [{"File": "6_invoice_unreadable_photo.jpg", "Picture blur %": "36",
                     "What to do": "Picture not clear enough to rely on (blur 36%, limit 22%; two readers agree on only "
                                   "4% of it, limit 90%): please send a sharper scan or photo."}]
    assert not (EXAMPLES / "reading" / "result.xlsx").exists()        # the examples folder itself is never written to
    screen = demo.screen_table(results)
    assert screen[0]["Reading agreement % (two readers; scans and photos only)"] == "not needed: PDF with text"
    assert screen[2]["Due date"] == "none found" and len(screen) == 5
    assert screen[0]["Total (final amount of the document)"] == "612.39" and screen[0]["Reasons"] == ""
    assert all(isinstance(v, str) for row in screen for v in row.values())


def test_the_count_line_says_needs_for_one_picture_and_need_for_more(tmp_path):
    results, _ = demo.example_results(EXAMPLES, tmp_path)
    assert demo.summary(results).endswith("1 needs a better picture.")
    assert demo.summary(results[:5]).endswith("0 need a better picture.")
    assert demo.summary(results + [results[5]]).endswith("2 need a better picture.")
    assert demo.summary(results[:1]) == "1 document: 1 OK, 0 to check, 0 need a better picture."


def test_the_page_limits_name_the_daily_allowance():
    assert len(demo.PAGE_LIMITS) == 4 and all(heading.endswith(".") and text for heading, text in demo.PAGE_LIMITS)
    assert "60 requests: about 20 pictures, or 60 PDFs" in demo.PAGE_LIMITS[3][1]
    assert demo.PAGE_LIMITS == demo.page_limits(demo.Settings())


def test_the_first_limit_says_what_the_tool_was_tested_on():
    heading, text = demo.PAGE_LIMITS[0]
    assert heading == "The tests are not your documents."
    assert "120 invented invoices and receipts, 154 invented scans and photos" in text
    assert "100 public invoice pictures and 100 public receipt photos" in text
    assert not any("Tested only on invented documents" in h for h, _ in demo.PAGE_LIMITS)


def test_with_nothing_set_the_page_is_the_public_demo():
    assert demo.settings_from({}) == demo.Settings(own_page=False, max_files=5, daily_requests=60) == demo.DEMO
    assert demo.settings_from({"PAGE_KIND": " Demo ", "PAGE_MAX_FILES": "", "OTHER": "x"}) == demo.DEMO
    notice = demo.upload_notice()
    assert notice.startswith("Demo only. Do not upload real or confidential documents, or anything with a real "
                             "person's details. This demo uses Google's free service")
    assert notice.endswith("The live demo is not offered to visitors in the United Kingdom, the European Economic "
                           "Area or Switzerland; the video and the published results show the same.")
    assert demo.allowance_line(42) == ("Up to 5 files, 5 MB each (PDF, JPG, PNG). "
                                       "Requests left for all visitors today: 42. A scan or photo takes three.")
    assert "for this demo" in demo.no_key() and "free limit" in demo.waiting_line(2)


def test_three_settings_make_it_someones_own_page():
    own = demo.settings_from({"PAGE_KIND": "own", "PAGE_MAX_FILES": "20", "PAGE_DAILY_REQUESTS": 300})
    assert own == demo.Settings(own_page=True, max_files=20, daily_requests=300)
    assert demo.settings_from({"PAGE_KIND": "OWN"}) == demo.Settings(own_page=True, max_files=5, daily_requests=60)
    notice = demo.upload_notice(own)
    assert "your own Google key" in notice
    for word in ("Demo", "demo", "free", "United Kingdom"):
        assert word not in notice
    assert demo.allowance_line(120, own) == ("Up to 20 files, 5 MB each (PDF, JPG, PNG). "
                                             "Requests left today: 120 of 300. A scan or photo takes three.")
    limits = demo.page_limits(own)
    assert len(limits) == 4 and limits[:3] == demo.PAGE_LIMITS[:3]
    assert limits[3][0] == "This page runs on your own Google key."
    assert "stops at 300 requests a day: about 100 pictures, or 300 PDFs" in limits[3][1]
    said = " ".join(h + " " + t for h, t in limits[3:]) + demo.no_key(own) + demo.waiting_line(3, own)
    assert "demo" not in said.lower() and "free" not in said.lower()
    assert "GEMINI_API_KEY" in demo.no_key(own) and demo.waiting_line(3, own).startswith("3 document(s)")


def test_a_setting_written_wrongly_is_named_in_plain_words():
    for values, said in (({"PAGE_KIND": "private"}, 'PAGE_KIND is set to "private". It must be "demo" or "own".'),
                         ({"PAGE_MAX_FILES": "0"}, 'PAGE_MAX_FILES is set to "0". It must be a whole number from 1 to 50.'),
                         ({"PAGE_MAX_FILES": 51}, 'PAGE_MAX_FILES is set to "51". It must be a whole number from 1 to 50.'),
                         ({"PAGE_MAX_FILES": "ten"}, 'PAGE_MAX_FILES is set to "ten". It must be a whole number from 1 to 50.'),
                         ({"PAGE_MAX_FILES": True}, 'PAGE_MAX_FILES is set to "True". It must be a whole number from 1 to 50.'),
                         ({"PAGE_DAILY_REQUESTS": "2"}, 'PAGE_DAILY_REQUESTS is set to "2". It must be a whole number, 3 or more.'),
                         ({"PAGE_DAILY_REQUESTS": "-60"}, 'PAGE_DAILY_REQUESTS is set to "-60". It must be a whole number, 3 or more.'),
                         ({"PAGE_DAILY_REQUESTS": 2.5}, 'PAGE_DAILY_REQUESTS is set to "2.5". It must be a whole number, 3 or more.')):
        with pytest.raises(demo.SettingsProblem) as problem:
            demo.settings_from(values)
        assert str(problem.value) == said


def test_uploads_are_limited():
    ok = [("a.pdf", 1000), ("b.jpg", 2000)]
    assert demo.refusal(ok, left=60) is None
    assert "at least one" in demo.refusal([], left=60)
    assert "at most 5" in demo.refusal([("a.pdf", 1)] * 6, left=60)
    assert "only PDF, JPG and PNG" in demo.refusal([("notes.docx", 10)], left=60)
    assert "larger than 5 MB" in demo.refusal([("big.pdf", 6 * 1024 * 1024)], left=60)
    assert "used up" in demo.refusal(ok, left=5)                        # two files may need six requests


def test_on_an_own_page_the_upload_limits_follow_its_settings():
    own = demo.Settings(own_page=True, max_files=20, daily_requests=300)
    assert demo.refusal([("a.pdf", 1)] * 20, left=300, settings=own) is None
    assert "at most 20" in demo.refusal([("a.pdf", 1)] * 21, left=300, settings=own)
    assert "larger than 5 MB" in demo.refusal([("big.pdf", 6 * 1024 * 1024)], left=300, settings=own)
    said = demo.refusal([("a.jpg", 1), ("b.jpg", 1)], left=5, settings=own)
    assert said == ("Today's limit of 300 requests for this page is used up or too few for these files. "
                    "It starts again tomorrow.")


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


def test_twenty_uploads_in_one_go_are_all_read(tmp_path):
    results, _ = demo.example_results(EXAMPLES, tmp_path / "examples")
    names = [f"doc_{n:02d}.jpg" for n in range(1, 21)]
    answers = {name: results[0].document for name in names}
    reader, second = Stand_in(answers), Stand_in(answers)
    own = demo.Settings(own_page=True, max_files=20, daily_requests=300)
    assert demo.refusal([(name, 9) for name in names], left=300, settings=own) is None
    results, out, waiting = demo.read_uploads([(name, b"a picture") for name in names], tmp_path / "work", reader, second)
    assert waiting == 0 and [r.file_name for r in results] == names
    assert len(reader.asked) == 40 and len(second.asked) == 20             # three requests a picture
    assert (out / "result.xlsx").exists() and len(demo.screen_table(results)) == 20


def test_the_screen_opens_and_shows_the_examples():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    screen = AppTest.from_file(str(EXAMPLES.parent / "app.py"), default_timeout=60).run()
    assert not screen.exception
    assert "None" not in screen.dataframe[0].value.to_string()
    statuses = list(screen.dataframe[0].value["Status"])
    assert statuses == ["OK", "Check", "OK", "Check", "Check"]
    assert list(screen.dataframe[1].value["Picture blur %"]) == ["36"]                  # the turned-away picture, apart
    headings = [s.value for s in screen.subheader]
    assert demo.ONE_LINE in headings and "6 documents: 2 OK, 3 to check, 1 needs a better picture." in headings
    assert any("R-76351" in m.value for m in screen.markdown)                           # the soft photo is explained
    assert any("The tests are not your documents." in m.value for m in screen.markdown)
    assert not any("Tested only on invented documents." in m.value for m in screen.markdown)
    assert any("Do not upload real or confidential documents" in w.value for w in screen.warning)
    assert any("not offered to visitors in the United Kingdom" in w.value for w in screen.warning)
    assert any("no such value on the document" in c.value for c in screen.caption)
    assert any("Up to 5 files" in c.value and "for all visitors today: 60" in c.value for c in screen.caption)
    assert [t.label for t in screen.tabs] == ["Examples", "Your own documents"]


def _own_screen(set_it):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    screen = AppTest.from_file(str(EXAMPLES.parent / "app.py"), default_timeout=60)
    set_it(screen)
    return screen.run()


def _is_an_own_page(screen):
    assert not screen.exception
    assert [t.label for t in screen.tabs] == ["Your own documents", "Examples"]
    assert not screen.warning and any("your own Google key" in i.value for i in screen.info)
    assert any("Up to 20 files" in c.value and "Requests left today: 300 of 300" in c.value for c in screen.caption)
    words = " ".join(m.value for m in screen.markdown) + " ".join(i.value for i in screen.info)
    assert "This page runs on your own Google key." in words and "The tests are not your documents." in words
    for word in ("Demo only", "free service", "all visitors", "United Kingdom"):
        assert word not in words
    assert list(screen.dataframe[0].value["Status"]) == ["OK", "Check", "OK", "Check", "Check"]   # the examples stay


def test_the_screen_becomes_an_own_page_from_its_secrets():
    def set_it(screen):
        screen.secrets["PAGE_KIND"] = "own"
        screen.secrets["PAGE_MAX_FILES"] = 20
        screen.secrets["PAGE_DAILY_REQUESTS"] = 300

    _is_an_own_page(_own_screen(set_it))


def test_the_screen_becomes_an_own_page_from_the_environment(monkeypatch):
    monkeypatch.setenv("PAGE_KIND", "own")
    monkeypatch.setenv("PAGE_MAX_FILES", "20")
    monkeypatch.setenv("PAGE_DAILY_REQUESTS", "300")
    _is_an_own_page(_own_screen(lambda screen: None))


def test_a_wrong_setting_is_said_on_the_screen_and_nothing_else_is_shown():
    screen = _own_screen(lambda screen: screen.secrets.__setitem__("PAGE_MAX_FILES", "many"))
    assert not screen.exception
    assert [e.value for e in screen.error] == ["This page's settings need a correction. PAGE_MAX_FILES is set to "
                                               '"many". It must be a whole number from 1 to 50.']
    assert not screen.tabs and not screen.dataframe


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
