"""Read the chat exports of ChatGPT and Claude."""
import json
import re
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CHATS_FILE = re.compile(r"(?:^|/)conversations(?:-\d+)?\.json$", re.I)
# Bold marks and the hidden signs of web sources are decoration.
_DECORATION = re.compile("\ue200[^\ue201]*\ue201|【[^】\n]*†[^】\n]*】|\\*\\*")
_HALF_LETTER = re.compile("[\ud800-\udfff]")  # half an emoji cannot be saved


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

    @property
    def updated_at(self) -> str | None:
        """When the last message was written. It tells which of two versions is the newer one."""
        return max((turn.created_at for turn in self.turns if turn.created_at), default=self.created_at)


def _time(value: Any) -> str | None:
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="milliseconds")
        except (ValueError, OverflowError, OSError):
            return None
    return value if isinstance(value, str) and value else None


def _text(parts: Any) -> str:
    texts = (part if isinstance(part, str) else part.get("text") if isinstance(part, dict) else "" for part in parts or ())
    text = "\n".join(text if isinstance(text, str) else "" for text in texts)
    return _DECORATION.sub("", _HALF_LETTER.sub("\ufffd", text)).strip()


def _id(value: Any) -> str:
    return _HALF_LETTER.sub("\ufffd", str(value))


def _names(files: Any) -> str:
    """A photo or a file without a word keeps its place, otherwise the replies around it would look like one."""
    names = [file.get("name") or file.get("file_name") for file in files or () if isinstance(file, dict)]
    return " ".join(f"[{_text([name])}]" for name in names if name)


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
        kind, metadata = content.get("content_type"), message.get("metadata") or {}
        if role in ("user", "assistant") and not metadata.get("is_visually_hidden_from_conversation") \
                and message.get("recipient") in (None, "", "all") and kind in (None, "text", "multimodal_text"):
            text = _text(content.get("parts"))
            if not text and role == "user":
                text = _names(metadata.get("attachments")) or ("[image]" if kind == "multimodal_text" else "")
            turns.append(Turn(role, text, _time(message.get("create_time"))))
    return Chat(_id(chat.get("conversation_id") or chat.get("id")), _text([chat.get("title")]) or "No title",
                _time(chat.get("create_time")), tuple(turns))


def _claude(chat: dict) -> Chat:
    turns = []
    for message in chat["chat_messages"]:
        role = "user" if message.get("sender") == "human" else "assistant"
        parts = [part.get("text") for part in message.get("content") or () if part.get("type") == "text"]
        attached = [file for file in message.get("attachments") or () if isinstance(file, dict)]
        # Claude turns a long text that was pasted into an attachment.
        pasted = [file["extracted_content"] for file in attached if file.get("extracted_content")]
        text = _text([_text(parts) or _text([message.get("text")]), *pasted])
        if not text and role == "user":
            text = _names([*attached, *(message.get("files") or ())])
        turns.append(Turn(role, text, _time(message.get("created_at"))))
    return Chat(_id(chat.get("uuid")), _text([chat.get("name")]) or "No title", _time(chat.get("created_at")), tuple(turns))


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
    with open(path, "rb") as file:
        zipped = file.read(2) == b"PK"
    if zipped:
        try:
            with zipfile.ZipFile(path) as archive:
                names = sorted(name for name in archive.namelist() if _CHATS_FILE.search(name))
                if not names:
                    raise ValueError("there is no conversations.json in this ZIP file")
                raw = [chat for name in names for chat in _load(archive.read(name))]
        except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
            raise ValueError("this ZIP file is damaged or not complete: please download it again") from exc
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
