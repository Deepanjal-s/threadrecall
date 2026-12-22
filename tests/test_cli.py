import sqlite3
import subprocess
import sys

import pytest

from threadrecall import cli


def test_cli_persists_and_recalls(tmp_path):
    base = [sys.executable, "-m", "threadrecall.cli", "--db", str(tmp_path / "history.sqlite3")]
    added = subprocess.run(
        [*base, "add", "s1", "user", "I play badminton.", "--created-at", "2025-01-01"],
        check=True, capture_output=True, text=True,
    )
    assert added.stdout.strip() == "1"
    recalled = subprocess.run(
        [*base, "recall", "badminton"], check=True, capture_output=True, text=True,
    )
    assert recalled.stdout.splitlines() == ["[2025-01-01 | s1] user: I play badminton."]


def test_cli_recalls_from_legacy_default_database(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    cli.main(["--db", "leanmem.sqlite3", "add", "s1", "user", "I play badminton."])
    capsys.readouterr()

    assert cli.main(["recall", "badminton"]) == 0
    assert "I play badminton." in capsys.readouterr().out
    assert not (tmp_path / "threadrecall.sqlite3").exists()


def test_cli_recall_margin(tmp_path, monkeypatch, capsys):
    class Reranker:
        logit_scale = True

        def score(self, query, documents, keyword_scores):
            return [5.0 if "herbs" in document else 0.0 for document in documents]

    monkeypatch.setattr(cli, "make_reranker", lambda backend: Reranker())
    base = ["--db", str(tmp_path / "history.sqlite3")]
    cli.main([*base, "add", "s1", "user", "pantry herbs"])
    cli.main([*base, "add", "s2", "user", "pantry spices"])
    capsys.readouterr()

    assert cli.main([*base, "--rerank", "recall", "pantry"]) == 0
    assert "pantry spices" in capsys.readouterr().out
    assert cli.main([*base, "--rerank", "recall", "pantry", "--margin", "0.5"]) == 0
    output = capsys.readouterr().out
    assert "pantry herbs" in output
    assert "pantry spices" not in output



def test_cli_rejects_nonpositive_k(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["recall", "query", "-k", "0"])
    assert exc.value.code == 2
    assert "k must be >= 1" in capsys.readouterr().err


def test_cli_reports_sqlite_operational_errors(monkeypatch, capsys):
    def locked(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(cli, "Memory", locked)
    with pytest.raises(SystemExit) as exc:
        cli.main(["recall", "query"])
    assert exc.value.code == 1
    assert capsys.readouterr().err == "threadrecall: database is locked\n"


def test_cli_reports_missing_model_files(tmp_path, monkeypatch, capsys):
    class MissingModel:
        logit_scale = True

        def score(self, *args):
            raise FileNotFoundError("model.onnx")

    db = str(tmp_path / "history.sqlite3")
    monkeypatch.setattr(cli, "make_reranker", lambda name: MissingModel())
    cli.main(["--db", db, "add", "s1", "user", "I play badminton."])
    with pytest.raises(SystemExit) as error:
        cli.main(["--db", db, "--rerank", "recall", "badminton"])
    assert error.value.code == 1
    assert "threadrecall: model.onnx" in capsys.readouterr().err
