# Lesson 12 — Run & Extend

## Goal

Consolidate what you built, learn to debug it, and then *extend* it — adding a fourth LLM
provider to prove the abstractions you built actually pay off.

## Part 1 — What you built

Take a moment. Starting from an empty folder, you built an 11-module application:

```
my-assistant/
├── main.py              # orchestrates startup (Lesson 11)
├── config.yaml          # your settings (auto-created)
├── requirements.txt
├── something/
│   ├── __init__.py
│   ├── config.py        # defaults + deep-merge (Lesson 01)
│   ├── colors.py        # ANSI codes (Lesson 02)
│   ├── llm.py           # multi-provider client, dispatch table (Lesson 03)
│   ├── notifier.py      # desktop notifications, DI (Lesson 04)
│   ├── timer.py         # anti-drift daemon thread (Lesson 05)
│   ├── quotes.py        # reused thread pattern + LLM (Lesson 06)
│   ├── prompts.py       # dynamic system prompt (Lesson 07)
│   ├── memory.py        # 3-tier memory (Lesson 08)
│   ├── coach.py         # thin feature over prompts+llm (Lesson 09)
│   └── cli.py           # the REPL, wires it all (Lesson 10)
└── data/                # created at runtime
    ├── user_profile.json
    └── sessions.json
```

The transferable ideas you practiced:

- **Defaults + deep merge** so config never crashes on a missing key.
- **Dispatch table** to make backends pluggable (`llm.py`).
- **Dependency injection** (`notify_fn`, `llm_fn`) for swappable, testable code.
- **Daemon threads + anti-drift scheduling** for reliable background work.
- **Data-driven behavior** — the prompt grows from data, not code changes.
- **Tiered memory + context compression** — real LLM-app engineering.
- **Separation of concerns** — features like the coach stay tiny.
- **Graceful degradation** — fallbacks everywhere so a failure never crashes the app.

## Part 2 — Debugging tips

- **`ModuleNotFoundError: something`** — run from the project root (where `main.py` is),
  with the venv active. `main.py`'s `sys.path.insert` handles the rest.
- **Connection check fails** — the message tells you which: bad API key (edit `config.yaml`
  or delete `provider:` to re-pick) or Ollama not running (`ollama serve`).
- **No colors, just `\033[...` gibberish** — your terminal lacks ANSI support; use a modern
  terminal or WSL.
- **Notifications don't pop up** — you'll see the `[notification]` fallback in the terminal
  instead; install `notify-send` (Linux: `libnotify-bin`) for real popups.
- **Inspect memory** — just open `data/user_profile.json` and `data/sessions.json`; they're
  plain JSON. Use `/memory` and `/profile` in-app to see live state.
- **Test a single module** — every module was designed to be imported and poked at, exactly
  like the per-lesson checkpoints. Reach for `python3 -c "..."` before adding print
  statements.

## Part 3 — Extend it: add an OpenAI provider

This is the real test of the dispatch-table design from Lesson 03. Adding a whole new
provider should touch only **two files** and change **zero** existing logic.

### Step 1 — Three functions in `llm.py`

OpenAI's API is the same shape as Groq's (Groq is OpenAI-compatible), so this is almost a
copy of the Groq functions with a different URL:

```python
def _openai_chat(messages: list[dict], config: dict) -> str:
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config['openai']['api_key']}"},
        json={"model": config["openai"]["model"], "messages": messages, "stream": False},
        timeout=120,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def _openai_stream(messages: list[dict], config: dict):
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {config['openai']['api_key']}"},
        json={"model": config["openai"]["model"], "messages": messages, "stream": True},
        stream=True,
        timeout=120,
    )
    response.raise_for_status()
    for line in response.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            payload = line[6:]
            if payload.strip() == "[DONE]":
                break
            try:
                data = json.loads(payload)
                delta = data["choices"][0].get("delta", {})
                if "content" in delta:
                    yield delta["content"]
            except (json.JSONDecodeError, IndexError, KeyError):
                continue


def _openai_check(config: dict) -> bool:
    try:
        r = requests.get(
            "https://api.openai.com/v1/models",
            headers={"Authorization": f"Bearer {config['openai']['api_key']}"},
            timeout=10,
        )
        return r.status_code == 200
    except requests.ConnectionError:
        return False
```

Then add one line to the dispatch table:

```python
_PROVIDERS = {
    "ollama": {...},
    "gemini": {...},
    "groq":   {...},
    "openai": {"chat": _openai_chat, "stream": _openai_stream, "check": _openai_check},
}
```

### Step 2 — A config section in `config.py`

Add to `DEFAULT_CONFIG`:

```python
    "openai": {
        "api_key": "",
        "model": "gpt-4o-mini",
    },
```

### Step 3 (optional) — Menu entry in `main.py`

Add one tuple to `PROVIDER_OPTIONS`:

```python
    ("openai", "OpenAI", "OpenAI API (GPT models)"),
```

That's it. `chat`, `chat_stream`, `check_provider`, the CLI, memory, coach — **none of them
changed**. That's the dispatch-table + public-API design proving its worth. If adding a
provider had forced you to edit `cli.py` or `memory.py`, the abstraction would have leaked.

## Part 4 — More ideas to make it yours

- **New slash command** — add an `elif` branch in `handle_command` (e.g. `/export` to dump
  the conversation to a file). One branch, no other changes.
- **Configurable break message** — read the notification text from `config.yaml` instead of
  hardcoding it in `timer.py`.
- **Different notifier** — write a `slack_notify(title, body, urgency, expire_ms)` and pass
  it to `WorkTimer`/`QuoteService` in `main.py` instead of `notify`. Dependency injection
  means nothing else changes.
- **Smarter name detection** — the current logic only checks the first exchange with a few
  prefixes. Improve it.
- **Tests** — because you used dependency injection everywhere, you can pass fake `notify`
  and `llm_fn` functions and unit-test `timer.py`, `memory.py`, and `cli.py` without any
  network or desktop.

## Part 5 — Security & hygiene checklist

- **Never commit API keys.** Add a `.gitignore` with at least:
  ```
  .venv/
  __pycache__/
  config.yaml
  data/
  ```
  Keys live in `config.yaml`; keeping it out of git prevents leaks. If a key is ever
  committed or shared, **rotate it** (regenerate) at the provider's console — treat it as
  compromised.
- **`data/` is personal.** Profile and session summaries describe you; don't share them.

## You're done

You built a complete, real-world Python application from scratch — with genuine software-
engineering patterns you'll reuse in every project. Go back to any lesson's checkpoint
whenever you want to prove a piece still works, and start extending.

Nice work. Now go be productive — your assistant will remind you to take a break. 🚀
