"""Your own page on your own computer: the install and start program (own_page.py) and the two Windows files."""

import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import own_page
from checked_extraction import demo

A_KEY = "AIzaNotARealKey-0123456789"


@pytest.fixture
def opened(monkeypatch):
    """Notepad is never opened by a test: the files it would have opened are listed here."""
    files = []
    monkeypatch.setattr(own_page, "open_for_the_key", files.append)
    return files


@pytest.fixture
def folder(tmp_path, opened):
    """A folder that looks installed: the program of .venv is there (an empty file)."""
    python = own_page.venv_python(tmp_path)
    python.parent.mkdir(parents=True)
    python.write_text("")
    return tmp_path


def test_the_python_versions_that_fit():
    assert [own_page.python_ok(v) for v in ((3, 11, 9), (3, 12, 0), (3, 13, 2), (3, 14, 4), (3, 15, 0))] == \
        [False, True, True, True, False]


def test_the_env_file_is_read_as_names_and_values(tmp_path):
    env = tmp_path / ".env"
    env.write_bytes(("\ufeff# a note\r\n\r\nGEMINI_API_KEY = \"" + A_KEY + "\"\r\nPAGE_MAX_FILES=10\r\nno equals sign\r\n").encode("utf-8"))
    assert own_page.read_env(env) == {"GEMINI_API_KEY": A_KEY, "PAGE_MAX_FILES": "10"}
    assert own_page.read_env(tmp_path / "not there") == {}


def test_the_new_env_file_waits_for_a_key_and_carries_the_usual_settings(tmp_path):
    env = tmp_path / ".env"
    env.write_text(own_page.ENV_TEMPLATE, encoding="utf-8")
    values = own_page.read_env(env)
    assert own_page.key_state(values) == "not filled in" and own_page.key_state({}) == "missing"
    assert own_page.key_state({"GEMINI_API_KEY": A_KEY}) == "set"
    settings = own_page.page_settings(values)
    assert settings == {"PAGE_KIND": "own", "PAGE_MAX_FILES": "20", "PAGE_DAILY_REQUESTS": "300"}
    assert demo.settings_from(settings) == demo.Settings(own_page=True, max_files=20, daily_requests=300)
    assert own_page.page_settings({"PAGE_MAX_FILES": "8"})["PAGE_MAX_FILES"] == "8"
    assert own_page.SETTING_NAMES == demo.SETTING_NAMES


def test_the_page_is_started_for_this_computer_only():
    command = own_page.page_command(Path("python"), 8503)
    assert command[:5] == ["python", "-m", "streamlit", "run", "app.py"]
    assert command[command.index("--server.address") + 1] == "127.0.0.1"
    assert command[command.index("--server.port") + 1] == "8503"
    assert command[command.index("--server.headless") + 1] == "true"


def test_a_port_in_use_is_passed_over():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        assert port < own_page.free_port(port, 10) < port + 10
        with pytest.raises(RuntimeError):
            own_page.free_port(port, 1)


def test_the_report_says_what_a_helper_needs_and_never_the_key(tmp_path, capsys):
    (tmp_path / ".env").write_text(f"GEMINI_API_KEY={A_KEY}\nPAGE_MAX_FILES=8\n", encoding="utf-8")
    assert own_page.check(tmp_path, reach=lambda: "yes") == 0
    report = (tmp_path / own_page.REPORT).read_text(encoding="utf-8")
    assert A_KEY not in report and A_KEY not in capsys.readouterr().out
    for line in ("Google key: set", "Installed (.venv): no", "File .env: there",
                 "Settings: PAGE_KIND=own, PAGE_MAX_FILES=8, PAGE_DAILY_REQUESTS=300",
                 "Google's service can be reached from this computer: yes", "Your key is not in this report."):
        assert line in report
    assert "Python: " in report and "Computer: " in report


def test_start_says_so_when_nothing_is_installed(tmp_path, capsys):
    assert own_page.start(tmp_path, open_browser=False) == 1
    assert "not installed yet" in capsys.readouterr().out


def test_start_waits_for_the_key_and_starts_nothing(folder, opened, monkeypatch, capsys):
    monkeypatch.setattr(own_page.subprocess, "Popen", lambda *a, **kw: pytest.fail("the page was started without a key"))
    assert own_page.start(folder, open_browser=False) == 1
    assert "Your Google key is not in the file .env yet" in capsys.readouterr().out
    assert opened == [folder / ".env"]
    assert own_page.key_state(own_page.read_env(folder / ".env")) == "not filled in"      # the file was made, ready to fill in
    assert own_page.start(folder, open_browser=False) == 1
    assert "Your Google key is not in the file .env yet" in capsys.readouterr().out


def test_start_names_a_setting_written_wrongly(folder, monkeypatch, capsys):
    monkeypatch.setattr(own_page.subprocess, "Popen", lambda *a, **kw: pytest.fail("the page was started with a wrong setting"))
    (folder / ".env").write_text(f"GEMINI_API_KEY={A_KEY}\nPAGE_MAX_FILES=many\n", encoding="utf-8")
    assert own_page.start(folder, open_browser=False) == 1
    said = capsys.readouterr().out
    assert 'PAGE_MAX_FILES is set to "many". It must be a whole number from 1 to 50.' in said and A_KEY not in said


def test_every_start_writes_the_report_again_so_it_says_the_key_is_in(folder, monkeypatch, capsys):
    class Page:
        def poll(self):
            return 1                                    # the stand-in page ends at once

        def terminate(self):
            pass

    monkeypatch.setattr(own_page.subprocess, "Popen", lambda *a, **kw: Page())
    monkeypatch.setattr(own_page, "can_reach", lambda: "yes")
    monkeypatch.setattr(own_page, "installed_versions", lambda here: ["  (not looked at in this test)"])
    (folder / own_page.REPORT).write_text("Google key: not filled in\n", encoding="utf-8")     # as the install left it
    (folder / ".env").write_text(f"GEMINI_API_KEY={A_KEY}\n", encoding="utf-8")
    assert own_page.start(folder, open_browser=False) == 1 and "The page did not start." in capsys.readouterr().out
    report = (folder / own_page.REPORT).read_text(encoding="utf-8")
    assert "Google key: set" in report and "not filled in" not in report and A_KEY not in report


def test_install_refuses_a_python_that_does_not_fit(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(own_page, "python_ok", lambda version=None: False)
    assert own_page.install(tmp_path) == 1
    assert "python.org" in capsys.readouterr().out and not (tmp_path / ".venv").exists()


def test_an_existing_env_file_is_never_written_over(folder, opened, monkeypatch):
    class Done:
        stdout = iter(["Successfully installed\n"])

        def wait(self):
            return 0

    monkeypatch.setattr(own_page.subprocess, "Popen", lambda *a, **kw: Done())
    monkeypatch.setattr(own_page, "installed_versions", lambda here: ["  (not looked at in this test)"])
    monkeypatch.setattr(own_page, "can_reach", lambda: "yes")
    (folder / "requirements.txt").write_text("")
    (folder / ".env").write_text(f"GEMINI_API_KEY={A_KEY}\n", encoding="utf-8")
    assert own_page.install(folder) == 0
    assert (folder / ".env").read_text(encoding="utf-8") == f"GEMINI_API_KEY={A_KEY}\n" and opened == []
    report = (folder / own_page.REPORT).read_text(encoding="utf-8")                      # written at the end of every install
    assert "Google key: set" in report and A_KEY not in report
    (folder / ".env").unlink()
    assert own_page.install(folder) == 0
    assert (folder / ".env").read_text(encoding="utf-8") == own_page.ENV_TEMPLATE and opened == [folder / ".env"]


def test_a_folder_that_sits_too_deep_is_said_before_the_install_on_windows():
    deep = Path("C:/Users/A Name/Downloads/checked-document-extraction-main/checked-document-extraction-main/more")
    assert "path is long" in own_page.path_note(deep, windows=True) and "CheckedPage" in own_page.path_note(deep, windows=True)
    assert own_page.path_note(Path("D:/checked-document-extraction-main"), windows=True) == ""
    assert own_page.path_note(deep, windows=False) == ""


def test_the_two_windows_files_only_find_python_and_hand_over():
    install = (ROOT / "install_windows.bat").read_bytes()
    start = (ROOT / "start_windows.bat").read_bytes()
    for text in (install, start):
        assert b"\r\n" in text and b"\n" not in text.replace(b"\r\n", b"")       # Windows line endings throughout
        assert b"goto" not in text.lower() and b'cd /d "%~dp0"' in text
    assert b"own_page.py install" in install and b"own_page.py start" in start
    assert b"-text" in (ROOT / ".gitattributes").read_bytes()
