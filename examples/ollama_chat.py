"""Terminal chat with Ollama and persistent threadrecall recall."""

import argparse
import json
import sys
from contextlib import closing
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from threadrecall import Memory

OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"


def chat(model: str, messages: list[dict[str, str]]) -> str:
    request = Request(
        OLLAMA_CHAT_URL,
        data=json.dumps({
            "model": model,
            "messages": messages,
            "stream": False,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=120) as response:
        return json.load(response)["message"]["content"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen3:4b", help="Ollama model to use")
    parser.add_argument("--db", default="ollama_chat.sqlite3", help="SQLite history file")
    parser.add_argument("--k", type=int, default=5, help="Number of ranked memory hits")
    parser.add_argument("--show-context", action="store_true", help="Print recalled context")
    args = parser.parse_args()
    if args.k < 0:
        parser.error("--k must be nonnegative")

    session_date = datetime.now(timezone.utc).date().isoformat()
    session_id = f"{session_date}-{uuid4().hex}"
    with closing(Memory(args.db)) as memory:
        while True:
            try:
                user_message = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not user_message:
                continue

            context = memory.context(user_message, k=args.k)
            if args.show_context:
                print(f"Recalled context:\n{context or '(none)'}")
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a helpful assistant. Use these excerpts from past "
                        "conversations as background when relevant.\n\n" + context
                    ),
                },
                {"role": "user", "content": user_message},
            ]
            memory.remember(session_id, "user", user_message)
            try:
                reply = chat(args.model, messages)
            except HTTPError as error:
                print(
                    f"Ollama returned HTTP {error.code} for model {args.model}. "
                    f"Check that the model is installed with `ollama pull {args.model}`.",
                    file=sys.stderr,
                )
                return 1
            except URLError as error:
                print(
                    f"Cannot reach Ollama at {OLLAMA_CHAT_URL} ({error.reason}). "
                    "Start Ollama with `ollama serve` and try again.",
                    file=sys.stderr,
                )
                return 2
            except (TimeoutError, ValueError, KeyError, TypeError) as error:
                print(f"Could not read the Ollama reply ({error}).", file=sys.stderr)
                return 1
            except KeyboardInterrupt:
                print()
                return 0
            memory.remember(session_id, "assistant", reply)
            print(f"Assistant: {reply}")


if __name__ == "__main__":
    raise SystemExit(main())
