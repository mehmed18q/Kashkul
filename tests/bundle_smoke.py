"""Start a frozen bundle for real: daemon, main window, command line, quick picker, quit.

    python tests/bundle_smoke.py build/onedir/Kashkul/Kashkul

Runs under a display (Xvfb in the release build) with a throwaway profile and
without touching the desktop (no shortcut, no autostart).
"""

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def wait_for(condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.25)
    return False


def logged(path: Path, text: str) -> bool:
    return path.exists() and text in path.read_text(errors="replace")


def main():
    executable = Path(sys.argv[1]).resolve()
    version = subprocess.check_output([str(executable), "--version"], text=True).strip()
    assert version.startswith("Kashkul "), version
    with tempfile.TemporaryDirectory() as home:
        profile = Path(home) / "profile"
        env = {**os.environ, "HOME": home, "XDG_CONFIG_HOME": home, "XDG_DATA_HOME": home}
        run = [str(executable), "--home", str(profile), "--no-integration"]
        daemon = subprocess.Popen(run, env=env)
        logs = profile / "logs"
        try:
            assert wait_for(lambda: logged(logs / "window.log", "Main window shown")), "no main window"
            started = time.monotonic()
            added = subprocess.run(
                [*run, "--add", "smoke test", "--title", "Smoke"], env=env, timeout=30, check=False
            )
            command_seconds = time.monotonic() - started
            assert added.returncode == 0, "--add failed"
            subprocess.run([*run, "--popup"], env=env, timeout=30, check=True)
            assert wait_for(lambda: logged(logs / "picker.log", "Quick picker shown")), "no quick picker"
            database = sqlite3.connect(f"file:{profile / 'kashkul.db'}?mode=ro", uri=True)
            titles = [row[0] for row in database.execute("SELECT title FROM entries")]
            database.close()
            assert "Smoke" in titles, titles
            subprocess.run([*run, "--quit"], env=env, timeout=30, check=True)
            code = daemon.wait(30)
        finally:
            if daemon.poll() is None:
                daemon.kill()
            for name in ("kashkul.log", "window.log", "picker.log"):
                path = logs / name
                print(f"--- {name}\n{path.read_text(errors='replace') if path.exists() else '(none)'}")
        assert code == 0, f"exit code {code}"
    print(f"Bundle OK: {version} (a command reaches the daemon in {command_seconds:.2f}s)")


if __name__ == "__main__":
    main()
