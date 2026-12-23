"""Your own page, on your own computer. On Windows, install_windows.bat and start_windows.bat run this file.

    python own_page.py install   Once. Puts what the tool needs into a folder named .venv next to this file,
                                 and makes the file .env, which holds your Google key and the page's settings.
    python own_page.py start     Opens the page in your browser. It runs on this computer only: the address
                                 does not work from any other computer.
    python own_page.py check     Writes own_page_report.txt: what a helper needs to see when something
                                 does not work. Your key is never written into it. The install and
                                 every start write it too.

Nothing here reads a document. It only prepares and starts the page (app.py).
"""

from __future__ import annotations

import datetime
import os
import platform
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLDEST, NEWEST = (3, 12), (3, 14)          # the Python versions the fixed package versions are published for
KEY_NAME = "GEMINI_API_KEY"
PLACEHOLDER = "paste your key here"
SETTING_NAMES = ("PAGE_KIND", "PAGE_MAX_FILES", "PAGE_DAILY_REQUESTS")
USUAL = {"PAGE_KIND": "own", "PAGE_MAX_FILES": "20", "PAGE_DAILY_REQUESTS": "300"}
FIRST_PORT = 8501
REPORT, LOG = "own_page_report.txt", "own_page_install_log.txt"
GOOGLE = "generativelanguage.googleapis.com"
LONG_PATH = 80                              # Windows refuses file paths over 260 characters; the packages need about 180
PACKAGES = ("streamlit", "google-genai", "pydantic", "pypdf", "openpyxl", "numpy", "pillow")

ENV_TEMPLATE = f"""# Your Google key and the settings of your page. This file stays on this computer.
# Put your key after the = sign, in place of the words, then save and close this file.
{KEY_NAME}={PLACEHOLDER}

# How many files can be uploaded in one go (1 to 50).
PAGE_MAX_FILES={USUAL["PAGE_MAX_FILES"]}
# Where the page stops for the day. A PDF with text inside takes one request, a scan or photo three.
PAGE_DAILY_REQUESTS={USUAL["PAGE_DAILY_REQUESTS"]}
"""


def python_ok(version=None) -> bool:
    return OLDEST <= tuple((version or sys.version_info)[:2]) <= NEWEST


def venv_python(here: Path = HERE) -> Path:
    if os.name == "nt":
        return here / ".venv" / "Scripts" / "python.exe"
    return here / ".venv" / "bin" / "python"


def path_note(here: Path = HERE, windows: bool = os.name == "nt") -> str:
    """A warning when the folder sits so deep that Windows may refuse some of the files to install; else nothing."""
    length = len(str(here))
    if windows and length > LONG_PATH:
        return (f"Note: this folder's path is long ({length} characters). If the install fails, move the folder "
                "close to the drive, for example to C:\\CheckedPage, and run the install there.")
    return ""


def read_env(path: Path) -> dict[str, str]:
    """The names and values in a .env file. Lines starting with # and empty lines are skipped."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, equals, value = line.partition("=")
        if equals and name.strip() and not name.strip().startswith("#"):
            values[name.strip()] = value.strip().strip('"').strip("'")
    return values


def key_state(values: dict[str, str]) -> str:
    """"set", "not filled in" or "missing". Never the key itself."""
    key = values.get(KEY_NAME, "")
    if not key:
        return "missing"
    return "not filled in" if key.lower() == PLACEHOLDER else "set"


def page_settings(values: dict[str, str]) -> dict[str, str]:
    """The three settings for the page: what .env says, and the usual value where it says nothing."""
    return {name: values.get(name) or USUAL[name] for name in SETTING_NAMES}


def free_port(first: int = FIRST_PORT, tries: int = 20) -> int:
    for port in range(first, first + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"No free port between {first} and {first + tries - 1}.")


def page_command(python: Path, port: int) -> list[str]:
    """Start the page for this computer only (127.0.0.1), without Streamlit's own questions."""
    return [str(python), "-m", "streamlit", "run", "app.py", "--server.headless", "true",
            "--server.address", "127.0.0.1", "--server.port", str(port), "--browser.gatherUsageStats", "false"]


def is_up(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=2) as answer:
            return answer.status == 200
    except Exception:
        return False


def wait_until_up(port: int, process, seconds: int = 90) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if process.poll() is not None:
            return False
        if is_up(port):
            return True
        time.sleep(0.5)
    return False


def can_reach(host: str = GOOGLE, seconds: int = 8) -> str:
    try:
        socket.create_connection((host, 443), timeout=seconds).close()
        return "yes"
    except Exception as problem:
        return f"no ({type(problem).__name__})"


def installed_versions(here: Path = HERE) -> list[str]:
    python = venv_python(here)
    if not python.exists():
        return ["  (nothing installed yet: the folder .venv is not there)"]
    done = subprocess.run([str(python), "-m", "pip", "freeze", "--disable-pip-version-check"],
                          capture_output=True, text=True, cwd=here)
    wanted = {name.lower() for name in PACKAGES}
    lines = [f"  {line}" for line in done.stdout.splitlines() if line.split("==")[0].lower() in wanted]
    return lines or ["  (none of the packages were found)"]


def report_lines(here: Path = HERE, reach=None) -> list[str]:
    values = read_env(here / ".env")
    settings = page_settings(values)
    try:
        port_free = "yes" if free_port(FIRST_PORT, 1) == FIRST_PORT else "no"
    except RuntimeError:
        port_free = "no (in use: is the page already open?)"
    return [
        "Checked document extraction: report of your own page",
        f"Written: {datetime.datetime.now():%Y-%m-%d %H:%M}",
        f"Computer: {platform.platform()}",
        f"Python: {platform.python_version()} at {sys.executable}",
        f"Python version fits ({OLDEST[0]}.{OLDEST[1]} to {NEWEST[0]}.{NEWEST[1]}): {'yes' if python_ok() else 'no'}",
        f"Folder: {here} ({len(str(here))} characters)",
        f"Installed (.venv): {'yes' if venv_python(here).exists() else 'no'}",
        "Packages:", *installed_versions(here),
        f"File .env: {'there' if (here / '.env').exists() else 'not there'}",
        f"Google key: {key_state(values)}",
        "Settings: " + ", ".join(f"{name}={settings[name]}" for name in SETTING_NAMES),
        f"Port {FIRST_PORT} free: {port_free}",
        f"Google's service can be reached from this computer: {(reach or can_reach)()}",
        "Your key is not in this report.",
    ]


def check(here: Path = HERE, reach=None) -> int:
    lines = report_lines(here, reach)
    (here / REPORT).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nSaved as {here / REPORT}")
    return 0


def open_for_the_key(env_file: Path) -> None:
    if os.name == "nt":
        subprocess.Popen(["notepad.exe", str(env_file)])
        print("Notepad has opened the file .env. Put your Google key after GEMINI_API_KEY= in place of the")
        print(f'words "{PLACEHOLDER}", save (Ctrl+S) and close Notepad. Then double-click start_windows.bat.')
    else:
        print(f"Open {env_file} in a text editor, put your Google key after {KEY_NAME}=, and save.")


def install(here: Path = HERE) -> int:
    if not python_ok():
        print(f"This is Python {platform.python_version()}. The tool needs Python {OLDEST[0]}.{OLDEST[1]} to "
              f"{NEWEST[0]}.{NEWEST[1]}. Install Python {NEWEST[0]}.{NEWEST[1]} from https://www.python.org/downloads/ "
              "and run the install again.")
        return 1
    if path_note(here):
        print(path_note(here))
    python = venv_python(here)
    if not python.exists():
        print("Step 1 of 3: making the folder .venv (about a minute) ...")
        import venv
        venv.EnvBuilder(with_pip=True).create(here / ".venv")
    else:
        print("Step 1 of 3: the folder .venv is already there.")
    print("Step 2 of 3: downloading and installing what the tool needs. This takes a few minutes and needs")
    print("the internet. Lines of text will run past; that is normal.")
    with open(here / LOG, "w", encoding="utf-8") as log:
        pip = subprocess.Popen([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-r", "requirements.txt"],
                               cwd=here, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        for line in pip.stdout:
            log.write(line)
            print("  " + line.rstrip())
        code = pip.wait()
    if code != 0:
        print("\nThe install did not finish. Nothing is broken; it can be run again.")
        print(f"What it printed is saved in {LOG}.")
        check(here)
        print(f"Please send the two files {REPORT} and {LOG} to the person who set this up for you.")
        return 1
    env_file = here / ".env"
    print("Step 3 of 3: the file .env for your key and settings.")
    if not env_file.exists():
        env_file.write_text(ENV_TEMPLATE, encoding="utf-8")
    state = key_state(read_env(env_file))
    (here / REPORT).write_text("\n".join(report_lines(here)) + "\n", encoding="utf-8")
    print(f"\nInstalled. A report of this computer is in {REPORT} (your key is never in it).")
    if state == "set":
        print("A Google key is already in .env. Double-click start_windows.bat to open your page.")
    else:
        open_for_the_key(env_file)
    return 0


def start(here: Path = HERE, open_browser: bool = True) -> int:
    python = venv_python(here)
    if not python.exists():
        print("The tool is not installed yet. Run the install first (on Windows: double-click install_windows.bat).")
        return 1
    env_file = here / ".env"
    values = read_env(env_file)
    state = key_state(values)
    if state != "set":
        if not env_file.exists():
            env_file.write_text(ENV_TEMPLATE, encoding="utf-8")
        print("Your Google key is not in the file .env yet, so the page cannot read documents.")
        open_for_the_key(env_file)
        return 1
    settings = page_settings(values)
    sys.path.insert(0, str(here / "src"))
    try:
        from checked_extraction.demo import SettingsProblem, settings_from
        try:
            settings_from(settings)
        except SettingsProblem as problem:
            print(f"A setting in the file .env needs a correction. {problem}")
            return 1
    except ImportError:
        pass                                # started with a Python that lacks the packages: the page itself checks
    port = free_port()
    (here / REPORT).write_text("\n".join(report_lines(here)) + "\n", encoding="utf-8")     # kept current: the key is in by now
    environment = {**os.environ, **settings}
    page = subprocess.Popen(page_command(python, port), cwd=here, env=environment)
    address = f"http://127.0.0.1:{port}"
    try:
        if not wait_until_up(port, page):
            print("\nThe page did not start.")
            if page.poll() is None:
                page.terminate()
            check(here)
            print(f"Please send the file {REPORT} to the person who set this up for you.")
            return 1
        print(f"\nYour page is open at {address}")
        print("It runs on this computer only. Keep this window open while you use the page.")
        print("To stop the page, close this window.")
        if open_browser:
            webbrowser.open(address)
        return page.wait()
    except KeyboardInterrupt:
        page.terminate()
        return 0


def main(arguments: list[str]) -> int:
    command = arguments[0] if arguments else ""
    if command == "install":
        return install()
    if command == "start":
        return start(open_browser=not os.environ.get("OWN_PAGE_NO_BROWSER"))
    if command == "check":
        return check()
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
