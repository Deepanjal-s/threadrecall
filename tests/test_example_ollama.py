import io
import json
import runpy
import sys
from datetime import date
from pathlib import Path
from urllib.error import URLError

import pytest

from threadrecall import Memory

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "ollama_chat.py"


def test_ollama_recalls_first_turn_in_third_prompt(monkeypatch, tmp_path, capsys):
    database = tmp_path / "chat.sqlite3"
    fact = "My cat Marmalade is allergic to salmon."
    turns = iter([fact, "Calculate two plus two.", "What is Marmalade allergic to?"])
    requests = []

    def read_input(prompt):
        try:
            return next(turns)
        except StopIteration:
            raise EOFError from None

    def fake_urlopen(request, *, timeout):
        assert request.full_url == "http://localhost:11434/api/chat"
        requests.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"message": {"content": "Got it."}}).encode())

    monkeypatch.setattr(sys, "argv", [str(EXAMPLE), "--db", str(database), "--show-context"])
    monkeypatch.setattr("builtins.input", read_input)
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(EXAMPLE), run_name="__main__")

    assert exit_info.value.code == 0
    first, second, third = requests
    assert third["model"] == "qwen3:4b"
    assert third["stream"] is False
    for request in (first, second):
        assert fact not in request["messages"][0]["content"]
    system, user = third["messages"]
    assert system["role"] == "system"
    assert fact in system["content"]
    assert user == {"role": "user", "content": "What is Marmalade allergic to?"}
    assert f"user: {fact}" in capsys.readouterr().out

    memory = Memory(database)
    try:
        stored = memory.store.export()
        assert [message.role for message in stored] == ["user", "assistant"] * 3
        assert len({message.session_id for message in stored}) == 1
        date.fromisoformat(stored[0].session_id[:10])
    finally:
        memory.close()


def test_ollama_connection_refused_exits_with_instructions(monkeypatch, tmp_path, capsys):
    def unavailable(request, *, timeout):
        raise URLError(ConnectionRefusedError("Connection refused"))

    monkeypatch.setattr(sys, "argv", [str(EXAMPLE), "--db", str(tmp_path / "chat.sqlite3")])
    monkeypatch.setattr("builtins.input", lambda prompt: "Hello")
    monkeypatch.setattr("urllib.request.urlopen", unavailable)

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(EXAMPLE), run_name="__main__")

    assert exit_info.value.code == 2
    error = capsys.readouterr().err
    assert "Cannot reach Ollama" in error
    assert "ollama serve" in error
