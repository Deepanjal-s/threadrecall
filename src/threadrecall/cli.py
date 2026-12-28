"""Command-line access to threadrecall."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from .memory import Memory
from .rerank import NoopReranker, make_reranker
from .store import ROLES


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="threadrecall")
    parser.add_argument(
        "--db", help="SQLite database path (default: threadrecall.sqlite3, with legacy fallback)"
    )
    parser.add_argument("--rerank", action="store_true", help="use the MiniLM cross-encoder (ONNX if installed, else sentence-transformers)")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="store a message")
    add.add_argument("session_id")
    add.add_argument("role", choices=ROLES)
    add.add_argument("content")
    add.add_argument("--created-at", help="ISO 8601 date or timestamp")
    recall = commands.add_parser("recall", help="render relevant exchanges")
    recall.add_argument("query")
    recall.add_argument("-k", type=int, help="max hits (default: 20 with a score margin, else 5)")
    recall.add_argument("--margin", type=float, help="score window below the best hit")
    recall.add_argument("--tokens", type=int, help="fill this much space with the best exchanges, for example 1000")
    chats = commands.add_parser("import", help="store the chats of a ChatGPT or Claude export")
    chats.add_argument("file", help="the ZIP file, or the conversations.json inside it")
    chats.add_argument("--everything", action="store_true",
                       help="store all text (default: your messages in full, long replies only as an outline)")
    commands.add_parser("serve", help="start an MCP server over stdio")
    args = parser.parse_args(argv)

    if args.command == "recall" and args.k is not None and args.k < 1:
        recall.error("k must be >= 1")
    if args.command == "recall" and args.tokens is not None and args.tokens < 1:
        recall.error("tokens must be >= 1")

    reranker = make_reranker("auto") if args.rerank else None
    if isinstance(reranker, NoopReranker):
        parser.error("--rerank needs threadrecall[onnx] or threadrecall[rerank]")
    try:
        if args.db is None:
            current = Path("threadrecall.sqlite3")
            legacy = Path("leanmem.sqlite3")
            args.db = str(legacy if not current.exists() and legacy.is_file() else current)
        if args.command == "serve":
            from .mcp_server import serve

            serve(args.db, reranker)
            return 0
        with closing(Memory(args.db, reranker)) as memory:
            if args.command == "add":
                print(memory.remember(args.session_id, args.role, args.content, args.created_at))
            elif args.command == "import":
                done = memory.import_chats(args.file, args.everything)
                print(f"{done.chats:,} chats with {done.messages:,} messages, {done.new_chats:,} of the chats are new or changed.")
                print(f"Stored {done.stored_letters / max(1, done.letters):.0%} of the text: "
                      f"{done.messages - done.shortened - done.skipped:,} messages in full, "
                      f"{done.shortened:,} shortened, {done.skipped:,} skipped.")
            else:
                print(memory.context(args.query, k=args.k, margin=args.margin, max_tokens=args.tokens))
    except (ValueError, RuntimeError, OSError, sqlite3.OperationalError) as exc:
        parser.exit(1, f"threadrecall: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

