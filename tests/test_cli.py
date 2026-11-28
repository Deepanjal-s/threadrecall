import subprocess
import sys


def test_cli_persists_and_recalls(tmp_path):
    base = [sys.executable, "-m", "leanmem.cli", "--db", str(tmp_path / "history.sqlite3")]
    added = subprocess.run(
        [*base, "add", "s1", "user", "I play badminton.", "--created-at", "2025-01-01"],
        check=True, capture_output=True, text=True,
    )
    assert added.stdout.strip() == "1"
    recalled = subprocess.run(
        [*base, "recall", "badminton"], check=True, capture_output=True, text=True,
    )
    assert recalled.stdout.splitlines() == ["[2025-01-01 | s1]", "user: I play badminton."]

