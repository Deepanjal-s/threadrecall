# Terminal chat with Ollama

Install Ollama and start it. If the server is not already running, use
`ollama serve` in a separate terminal. From the threadrecall checkout, run:

```sh
ollama pull qwen3:4b
python -m pip install -e .
python examples/ollama_chat.py --db ollama_chat.sqlite3 --show-context
```

The example uses threadrecall and Python's standard library. It sends each message
to the local Ollama API and stores user messages and assistant replies in
SQLite under a new dated session ID per run. Reuse the database to recall
earlier sessions. The example puts the context from `Memory.context()` in
the system message. Use `--show-context` to see what it retrieved, or
`--model` to choose another installed Ollama model. Press Ctrl+C to exit.

The default `--k 5` comes from a LongMemEval experiment with one 4B reader,
Qwen3-4B-Instruct-2507. Five is a starting point for this example. Retrieval
quality depends on the reader, ranking pipeline, and conversation data.
Use `mrb tune` from `memory-recall-bench` to measure retrieval caps for
your own setup, then pass the chosen cap with `--k`.

Note: the example sends only the recalled excerpts and the current message, not the last few turns, so a
follow-up like "yes, do that" may lack context. A real chat app should keep a short recent window too.
