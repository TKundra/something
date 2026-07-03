# Lesson 03 — The LLM Client

## Goal

Write `something/llm.py`: a client that talks to **three** different AI providers
(Ollama, Gemini, Groq) behind a **single, uniform interface**. The rest of the app will
call `chat(...)` and never know or care which provider is active.

You'll learn: **HTTP POST with `requests`**, **streaming responses** (SSE and NDJSON),
and the **dispatch-table pattern** for pluggable backends.

This is the biggest module so far. We'll build it provider by provider.

## Concepts

### The message format

Every provider takes a list of messages, each a dict with a `role` and `content`:

```python
[
    {"role": "system", "content": "You are a helpful assistant."},
    {"role": "user", "content": "What is Python?"},
    {"role": "assistant", "content": "Python is a programming language..."},
]
```

This is the "OpenAI-style" format. Groq and Ollama accept it directly. Gemini uses a
different shape, so we'll write a converter just for it.

### Streaming

Instead of waiting for the whole answer, we can ask the API to send the reply in
**chunks** as it's generated, so text appears live in the terminal. Two wire formats
show up:

- **SSE (Server-Sent Events)** — used by Gemini and Groq. Each line looks like
  `data: {json}`. We strip the `data: ` prefix and parse the JSON.
- **NDJSON (newline-delimited JSON)** — used by Ollama. Each line is a bare JSON object.

In Python, a function that `yield`s values is a **generator** — the caller loops over it,
receiving each chunk as it arrives. That's how we'll stream.

### The three functions per provider

For each provider we write three private functions:

- `_xxx_chat(messages, config) -> str` — send, get the full reply as one string
- `_xxx_stream(messages, config)` — send, *yield* chunks
- `_xxx_check(config) -> bool` — ping the provider to see if it's reachable

Then a **dispatch table** (a dict) maps the provider name to its three functions, and
four tiny public functions look up the active provider and delegate.

## Build it

Open `something/llm.py`. Start with the module docstring and imports:

```python
"""
Multi-provider LLM client. Supports Ollama (local), Gemini, and Groq.

Each provider implements 3 private functions: _xxx_chat, _xxx_stream, _xxx_check.
The public API is 4 functions: chat, chat_stream, check_provider, get_provider_name.
The rest of the app only calls the public API — swapping providers changes one config value.
"""

import json
import requests
```

### Step 1 — Ollama (the simplest)

Ollama runs locally and speaks a clean JSON API.

```python
def _ollama_chat(messages: list[dict], config: dict) -> str:
    """Send messages to Ollama and return the complete response."""
    response = requests.post(
        f"{config['ollama']['host']}/api/chat",
        json={"model": config["ollama"]["model"], "messages": messages, "stream": False},
        timeout=120,
    )
    response.raise_for_status()  # Raises HTTPError for 4xx/5xx status codes
    return response.json()["message"]["content"]
```

Key points:

- `requests.post(url, json=...)` serializes the dict to a JSON body and sets the right
  header automatically.
- `raise_for_status()` turns an HTTP error (like 404 or 500) into a Python exception, so
  a failed call doesn't silently return garbage.
- `.json()` parses the response body; we dig out `["message"]["content"]`.

Now the streaming version. Ollama sends NDJSON:

```python
def _ollama_stream(messages: list[dict], config: dict):
    """Send to Ollama and yield response chunks (newline-delimited JSON)."""
    response = requests.post(
        f"{config['ollama']['host']}/api/chat",
        json={"model": config["ollama"]["model"], "messages": messages, "stream": True},
        stream=True,       # tell requests not to buffer the whole body
        timeout=120,
    )
    response.raise_for_status()

    for line in response.iter_lines():
        if line:
            data = json.loads(line)
            # The final line has "done": true and no content — skip it
            if not data.get("done", False):
                yield data["message"]["content"]
```

`stream=True` + `response.iter_lines()` lets us process the body line-by-line as it
arrives. Each line is one JSON object; we `yield` its content chunk.

And the reachability check:

```python
def _ollama_check(config: dict) -> bool:
    """Check if Ollama is running by hitting /api/tags."""
    try:
        r = requests.get(f"{config['ollama']['host']}/api/tags", timeout=5)
        return r.status_code == 200
    except requests.ConnectionError:
        return False
```

### Step 2 — Gemini (needs format conversion)

Gemini differs in three ways: the system prompt goes in a separate `systemInstruction`
field, the assistant role is called `"model"`, and content is wrapped in `parts` arrays.
So we write a converter first:

```python
def _gemini_convert_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """Convert our OpenAI-style messages to Gemini's format.

    Returns (system_text, contents).
    """
    system_text = ""
    contents = []
    for msg in messages:
        if msg["role"] == "system":
            system_text += msg["content"] + "\n"
        elif msg["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": msg["content"]}]})
        elif msg["role"] == "assistant":
            contents.append({"role": "model", "parts": [{"text": msg["content"]}]})
    return system_text.strip(), contents
```

Now the chat call:

```python
def _gemini_chat(messages: list[dict], config: dict) -> str:
    """Send messages to Gemini and return the complete response."""
    api_key = config["gemini"]["api_key"]
    model = config["gemini"]["model"]
    system_text, contents = _gemini_convert_messages(messages)

    body = {"contents": contents}
    if system_text:
        body["systemInstruction"] = {"parts": [{"text": system_text}]}

    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        params={"key": api_key},   # API key is a query parameter for Gemini
        json=body,
        timeout=120,
    )
    response.raise_for_status()
    data = response.json()
    return data["candidates"][0]["content"]["parts"][0]["text"]
```

Note `params={"key": ...}` — Gemini authenticates via a URL query parameter, not a
header. The response is deeply nested; we drill down to the text.

Streaming uses a different endpoint (`streamGenerateContent`) and SSE:

```python
def _gemini_stream(messages: list[dict], config: dict):
    """Send to Gemini and yield chunks via Server-Sent Events."""
    api_key = config["gemini"]["api_key"]
    model = config["gemini"]["model"]
    system_text, contents = _gemini_convert_messages(messages)

    body = {"contents": contents}
    if system_text:
        body["systemInstruction"] = {"parts": [{"text": system_text}]}

    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent",
        params={"key": api_key, "alt": "sse"},  # alt=sse enables SSE streaming
        json=body,
        stream=True,
        timeout=120,
    )
    response.raise_for_status()

    for line in response.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            try:
                data = json.loads(line[6:])  # skip the "data: " prefix (6 chars)
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                for part in parts:
                    if "text" in part:
                        yield part["text"]
            except (json.JSONDecodeError, IndexError, KeyError):
                continue  # malformed chunk — skip it, keep streaming
```

Notice the defensive `.get(..., default)` chain and the `try/except` that *skips* a bad
chunk instead of crashing. Streams are messy; individual chunks can be malformed.

```python
def _gemini_check(config: dict) -> bool:
    """Verify the Gemini API key works by listing models."""
    try:
        r = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": config["gemini"]["api_key"]},
            timeout=10,
        )
        return r.status_code == 200
    except requests.ConnectionError:
        return False
```

### Step 3 — Groq (OpenAI-compatible)

Groq speaks the OpenAI API format, so our message format works with **no conversion**.

```python
def _groq_chat(messages: list[dict], config: dict) -> str:
    """Send messages to Groq and return the complete response."""
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config['groq']['api_key']}"},
        json={"model": config["groq"]["model"], "messages": messages, "stream": False},
        timeout=120,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def _groq_stream(messages: list[dict], config: dict):
    """Send to Groq and yield chunks (OpenAI SSE format)."""
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config['groq']['api_key']}"},
        json={"model": config["groq"]["model"], "messages": messages, "stream": True},
        stream=True,
        timeout=120,
    )
    response.raise_for_status()

    for line in response.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            payload = line[6:]
            if payload.strip() == "[DONE]":
                break  # OpenAI-style streams end with a literal "data: [DONE]"
            try:
                data = json.loads(payload)
                delta = data["choices"][0].get("delta", {})
                if "content" in delta:
                    yield delta["content"]
            except (json.JSONDecodeError, IndexError, KeyError):
                continue


def _groq_check(config: dict) -> bool:
    """Verify the Groq API key works by listing models."""
    try:
        r = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {config['groq']['api_key']}"},
            timeout=10,
        )
        return r.status_code == 200
    except requests.ConnectionError:
        return False
```

Two differences from Gemini: Groq authenticates with an `Authorization: Bearer` **header**,
and its streaming chunks carry only the *new* text in a `delta` object (not the full
message so far). The stream ends with a sentinel line `data: [DONE]`.

### Step 4 — The dispatch table

Here's the payoff. A dict maps each provider name to its three functions:

```python
_PROVIDERS = {
    "ollama": {"chat": _ollama_chat, "stream": _ollama_stream, "check": _ollama_check},
    "gemini": {"chat": _gemini_chat, "stream": _gemini_stream, "check": _gemini_check},
    "groq":   {"chat": _groq_chat,   "stream": _groq_stream,   "check": _groq_check},
}
```

### Step 5 — The public API

Four small functions. Each reads `config["provider"]`, looks up the table, and delegates:

```python
def chat(messages: list[dict], config: dict) -> str:
    """Send messages to the active LLM and return the full response."""
    return _PROVIDERS[config["provider"]]["chat"](messages, config)


def chat_stream(messages: list[dict], config: dict):
    """Send messages to the active LLM and yield response chunks."""
    yield from _PROVIDERS[config["provider"]]["stream"](messages, config)


def check_provider(config: dict) -> bool:
    """Check if the active LLM provider is reachable."""
    return _PROVIDERS[config["provider"]]["check"](config)


def get_provider_name(config: dict) -> str:
    """Human-readable provider name, e.g. 'Gemini (gemini-2.0-flash)'."""
    provider = config["provider"]
    model = config[provider]["model"]
    return f"{provider.capitalize()} ({model})"
```

`yield from` in `chat_stream` re-yields every chunk from the provider's generator — it
passes the stream straight through.

**This is the dispatch-table pattern.** To add OpenAI later you'd write three
`_openai_*` functions, add one line to `_PROVIDERS`, add a config section — and *zero*
other files change. The abstraction is the point: everything downstream calls `chat` and
stays ignorant of providers.

## Checkpoint

You need a working provider to fully test. Pick one:

**If you have a Groq or Gemini key:** put it in `config.yaml` under the matching provider
and set `provider: groq` (or `gemini`) at the top. Then:

```bash
python3 -c "
from something.config import load_config
from something.llm import check_provider, chat
cfg = load_config('config.yaml')
print('reachable:', check_provider(cfg))
print(chat([{'role':'user','content':'Say hi in 3 words'}], cfg))
"
```

**If you have Ollama:** run `ollama serve` in another terminal, set `provider: ollama`,
and run the same snippet.

You should see `reachable: True` and a short reply. If `reachable` is `False`, check your
API key or that Ollama is running.

> **Security note:** treat API keys like passwords. Don't commit `config.yaml` to git —
> add it to `.gitignore`. If a key ever lands in a shared repo, rotate (regenerate) it.

## Recap & Next

You built a provider-agnostic LLM client using the dispatch-table pattern, handled two
streaming wire formats, and wrote defensive parsing for messy stream chunks. Every other
module that needs the AI will just import `chat` or `chat_stream`.

Next: **[Lesson 04 — Notifications](04-notifier.md)**, where we send desktop popups and
meet *dependency injection*.
