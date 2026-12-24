"""Read the chat exports of ChatGPT and Claude."""
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CHATS_FILE = re.compile(r"(?:^|/)conversations(?:-\d+)?\.json$", re.I)
# Bold marks and the hidden signs of web sources are decoration.
_DECORATION = re.compile("\ue200[^\ue201]*\ue201|【[^】\n]*†[^】\n]*】|\\*\\*")


@dataclass(frozen=True)
class Turn:
    role: str
    text: str
    created_at: str | None


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    created_at: str | None
    turns: tuple[Turn, ...]


def _time(value: Any) -> str | None:
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="milliseconds")
        except (ValueError, OverflowError, OSError):
            return None
    return value if isinstance(value, str) and value else None


def _text(parts: Any) -> str:
    texts = (part if isinstance(part, str) else part.get("text") if isinstance(part, dict) else "" for part in parts or ())
    return _DECORATION.sub("", "\n".join(text if isinstance(text, str) else "" for text in texts)).strip()


def _chatgpt_path(chat: dict) -> list[dict]:
    """ChatGPT keeps every edited or repeated version. Follow only the one that was seen last."""
    nodes, seen = chat["mapping"], set()
    current = chat.get("current_node")
    if current not in nodes:
        current = next((key for key, node in nodes.items() if node.get("parent") not in nodes), None)
        while current is not None:
            seen.add(current)
            following = [key for key in nodes[current].get("children") or () if key in nodes and key not in seen]
            if not following:
                break
            current = following[-1]
        seen.clear()
    path = []
    while current in nodes and current not in seen:
        seen.add(current)
        path.append(nodes[current].get("message"))
        current = nodes[current].get("parent")
    return [message for message in reversed(path) if message]


def _chatgpt(chat: dict) -> Chat:
    turns = []
    for message in _chatgpt_path(chat):
        role, content = (message.get("author") or {}).get("role"), message.get("content") or {}
        hidden = (message.get("metadata") or {}).get("is_visually_hidden_from_conversation")
        if role in ("user", "assistant") and not hidden and message.get("recipient") in (None, "", "all") \
                and content.get("content_type") in (None, "text", "multimodal_text"):
            turns.append(Turn(role, _text(content.get("parts")), _time(message.get("create_time"))))
    return Chat(str(chat.get("conversation_id") or chat.get("id")), chat.get("title") or "No title",
                _time(chat.get("create_time")), tuple(turns))


def _claude(chat: dict) -> Chat:
    turns = []
    for message in chat["chat_messages"]:
        parts = [part.get("text") for part in message.get("content") or () if part.get("type") == "text"]
        turns.append(Turn("user" if message.get("sender") == "human" else "assistant",
                          _text(parts) or _text([message.get("text")]), _time(message.get("created_at"))))
    return Chat(str(chat.get("uuid")), chat.get("name") or "No title", _time(chat.get("created_at")), tuple(turns))


def _join_replies(chat: Chat) -> Chat:
    """One reply can come in several parts, with hidden steps between them."""
    turns: list[Turn] = []
    for turn in chat.turns:
        if not turn.text:
            continue
        if turns and turn.role == turns[-1].role == "assistant":
            turns[-1] = Turn("assistant", f"{turns[-1].text}\n{turn.text}", turns[-1].created_at)
        else:
            turns.append(turn)
    return Chat(chat.id, chat.title, chat.created_at, tuple(turns))


def _load(text: str | bytes) -> list:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError("this file is not an export: choose the ZIP file or the conversations.json inside it") from exc
    if isinstance(data, dict):
        data = data.get("conversations", [data])
    return data if isinstance(data, list) else []


def read_export(path: str | Path) -> list[Chat]:
    """Read the ZIP file, or the conversations.json inside it, and return the chats from old to new."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = sorted(name for name in archive.namelist() if _CHATS_FILE.search(name))
            if not names:
                raise ValueError("there is no conversations.json in this ZIP file")
            raw = [chat for name in names for chat in _load(archive.read(name))]
    else:
        raw = _load(Path(path).read_bytes())
    chats = []
    for chat in raw:
        if isinstance(chat, dict) and isinstance(chat.get("mapping"), dict):
            chats.append(_join_replies(_chatgpt(chat)))
        elif isinstance(chat, dict) and isinstance(chat.get("chat_messages"), list):
            chats.append(_join_replies(_claude(chat)))
    chats = sorted((chat for chat in chats if chat.turns), key=lambda chat: chat.created_at or "")
    if not chats:
        raise ValueError("no chats found: is this an export of ChatGPT or Claude?")
    return chats
