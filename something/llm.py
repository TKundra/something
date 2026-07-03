"""
Multi-provider LLM client.

Supports 3 backends:
  - Ollama  (local, runs on your machine)
  - Gemini  (Google's cloud API)
  - Groq    (fast cloud inference)

Each provider implements 3 private functions:
  _xxx_chat()   → send messages, get full response as a string
  _xxx_stream() → send messages, yield response chunks as they arrive
  _xxx_check()  → ping the provider to verify it's reachable

The public API is just 4 functions:
  chat(messages, config)          → str
  chat_stream(messages, config)   → generator of str chunks
  check_provider(config)          → bool
  get_provider_name(config)       → str (e.g. "Gemini (gemini-2.0-flash)")

The rest of the codebase only calls the public API. It never knows
which provider is active — swapping providers changes one config value.
"""

import json
import requests

# ═══════════════════════════════════════════════════════════════════════════
#  OLLAMA
# ═══════════════════════════════════════════════════════════════════════════

def _ollama_chat(messages: list[dict], config: dict) -> str:
    """Send messages to Ollama and return the complete response.

        Uses /api/chat with stream=False to get a single JSON response.
        The response format: {"message": {"role": "assistant", "content": "..."}}
        """
    response = requests.post(
        f"{config['ollama']['host']}/api/chat",
        json={"model": config["ollama"]["model"], "messages": messages, "stream": False},
        timeout=120,
    )
    response.raise_for_status()  # Raises HTTPError for 4xx/5xx status codes
    return response.json()["message"]["content"]

def _ollama_stream(messages: list[dict], config: dict):
    """Send messages to Ollama and yield response chunks as they arrive.

        With stream=True, Ollama returns newline-delimited JSON (NDJSON).
        Each line is a JSON object: {"message": {"content": "chunk"}, "done": false}
        The last line has "done": true — we skip that one.
        """
    response = requests.post(
        f"{config['ollama']['host']}/api/chat",
        json={"model": config["ollama"]["model"], "messages": messages, "stream": True},
        stream=True,  # Tell requests to stream the response body
        timeout=120,
    )
    response.raise_for_status()

    for line in response.iter_lines():
        if line:
            data = json.loads(line)
            # Skip the final "done" message — it has no content
            if not data.get("done", False):
                yield data["message"]["content"]

def _ollama_check(config: dict) -> bool:
    """Check if Ollama is running by hitting /api/tags (lists available models)."""
    try:
        r = requests.get(f"{config['ollama']['host']}/api/tags", timeout=5)
        return r.status_code == 200
    except requests.ConnectionError:
        return False

# ═══════════════════════════════════════════════════════════════════════════
#  GEMINI
#  Key difference from OpenAI-style APIs:
#    - System prompt goes in "systemInstruction", not as a message
#    - Role "assistant" is called "model" in Gemini
#    - Message format uses "parts" arrays instead of plain "content"
# ═══════════════════════════════════════════════════════════════════════════

def _gemini_convert_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """Convert our standard message format to Gemini's format.

    Our format (OpenAI-style):
        [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}]

    Gemini format:
        systemInstruction: {"parts": [{"text": "..."}]}
        contents: [{"role": "user", "parts": [{"text": "..."}]}]

    Returns (system_text, contents) so the caller can build the request body.
    """
    system_text = ""
    contents = []
    for msg in messages:
        if msg["role"] == "system":
            # Gemini handles system messages separately — concatenate them
            system_text += msg["content"] + "\n"
        elif msg["role"] == "user":
            contents.append({"role": "user", "parts": [{"text": msg["content"]}]})
        elif msg["role"] == "assistant":
            # Gemini calls the assistant role "model"
            contents.append({"role": "model", "parts": [{"text": msg["content"]}]})
    return system_text.strip(), contents

def _gemini_chat(messages: list[dict], config: dict) -> str:
    """Send messages to Gemini and return the complete response."""
    api_key = config["gemini"]["api_key"]
    model = config["gemini"]["model"]
    system_text, contents = _gemini_convert_messages(messages)

    body = {"contents": contents}
    if system_text:
        # System instruction is a separate top-level field, not part of contents
        body["systemInstruction"] = { "parts": [{"text": system_text}] }

    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        params={"key": api_key},  # API key goes as a query parameter
        json=body,
        timeout=120,
    )
    response.raise_for_status()
    data = response.json()
    # Response is nested: candidates[0].content.parts[0].text
    return data["candidates"][0]["content"]["parts"][0]["text"]

def _gemini_stream(messages: list[dict], config: dict):
    """Send messages to Gemini and yield response chunks via Server-Sent Events (SSE).

        Gemini's streaming endpoint returns SSE format:
            data: {"candidates": [{"content": {"parts": [{"text": "chunk"}]}}]}
            data: {"candidates": [{"content": {"parts": [{"text": "more"}]}}]}

        Each line starts with "data: " followed by JSON.
        """
    api_key = config["gemini"]["api_key"]
    model = config["gemini"]["model"]
    system_text, contents = _gemini_convert_messages(messages)

    body = {"contents": contents}
    if system_text:
        body["systemInstruction"] = { "parts": [{"text": system_text}] }

    response = requests.post(
        # Note: streamGenerateContent (not generateContent)
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent",
        params={"key": api_key, "alt": "sse"},  # alt=sse enables Server-Sent Events
        json=body,
        stream=True,
        timeout=120,
    )
    response.raise_for_status()

    for line in response.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            try:
                data = json.loads(line[6:])  # Skip the "data: " prefix
                # Navigate the nested response structure
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                for part in parts:
                    if "text" in part:
                        yield part["text"]
            except (json.JSONDecodeError, IndexError, KeyError):
                # Malformed chunk — skip it and continue with the next one
                continue

def _gemini_check(config: dict) -> bool:
    """Verify Gemini API key works by listing available models."""
    try:
        r = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            params={"key": config["gemini"]["api_key"]},
            timeout=10,
        )
        return r.status_code == 200
    except requests.ConnectionError:
        return False

# ═══════════════════════════════════════════════════════════════════════════
#  GROQ
#  Groq uses the OpenAI-compatible API format, so our standard message
#  format works directly — no conversion needed (unlike Gemini).
# ═══════════════════════════════════════════════════════════════════════════

def _groq_chat(messages: list[dict], config: dict) -> str:
    """Send messages to Groq and return the complete response.

    Groq's API is OpenAI-compatible:
        POST /openai/v1/chat/completions
        Body: {"model": "...", "messages": [...], "stream": false}
        Response: {"choices": [{"message": {"content": "..."}}]}
    """
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config['groq']['api_key']}"},
        json={
            "model": config["groq"]["model"],
            "messages": messages,
            "stream": False
        },
        timeout=120,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]

def _groq_stream(messages: list[dict], config: dict):
    """Send messages to Groq and yield response chunks.

    Groq streaming follows the OpenAI SSE format:
        data: {"choices": [{"delta": {"content": "chunk"}}]}
        data: {"choices": [{"delta": {"content": "more"}}]}
        data: [DONE]

    Each line starts with "data: ". The final line is "data: [DONE]".
    The "delta" object contains only the new content for each chunk
    (unlike the non-streaming "message" which has the full response).
    """
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config['groq']['api_key']}"},
        json={
            "model": config["groq"]["model"],
            "messages": messages,
            "stream": True
        },
        stream=True,
        timeout=120,
    )
    response.raise_for_status()

    for line in response.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            payload = line[6:]  # Strip "data: " prefix
            if payload.strip() == "[DONE]":
                break  # Stream finished
            try:
                data = json.loads(payload)
                delta = data["choices"][0].get("delta", {})
                if "content" in delta:
                    yield delta["content"]
            except (json.JSONDecodeError, IndexError, KeyError):
                continue

def _groq_check(config: dict) -> bool:
    """Verify Groq API key works by listing available models."""
    try:
        r = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {config['groq']['api_key']}"},
            timeout=10,
        )
        return r.status_code == 200
    except requests.ConnectionError:
        return False

# ═══════════════════════════════════════════════════════════════════════════
#  DISPATCH TABLE — Maps provider names to their implementations
#
#  This is the core of the provider abstraction. The public functions
#  below just look up the active provider and call the right function.
#  To add a new provider (e.g. OpenAI), you'd:
#    1. Write _openai_chat, _openai_stream, _openai_check
#    2. Add "openai": {"chat": ..., "stream": ..., "check": ...} here
#    3. Add "openai" config section in config.py
#  That's it — the rest of the codebase works automatically.
# ═══════════════════════════════════════════════════════════════════════════

_PROVIDERS = {
    "ollama": {
        "chat": _ollama_chat,
        "stream": _ollama_stream,
        "check": _ollama_check
    },
    "gemini": {
        "chat": _gemini_chat,
        "stream": _gemini_stream,
        "check": _gemini_check
    },
    "groq": {
        "chat": _groq_chat,
        "stream": _groq_stream,
        "check": _groq_check
    },
}

# ── Public API (these are what the rest of the app calls) ────────────────
def chat(messages: list[dict], config: dict) -> str:
    """Send messages to the active LLM and return the full response."""
    provider = config["provider"]
    return _PROVIDERS[provider]["chat"](messages, config)

def chat_stream(messages: list[dict], config: dict):
    """Send messages to the active LLM and yield response chunks for streaming output."""
    provider = config["provider"]
    yield from _PROVIDERS[provider]["stream"](messages, config)

def check_provider(config: dict) -> bool:
    """Check if the active LLM provider is reachable. Used at startup."""
    provider = config["provider"]
    return _PROVIDERS[provider]["check"](config)

def get_provider_name(config: dict) -> str:
    """Human-readable provider name for display, e.g. 'Gemini (gemini-2.0-flash)'."""
    provider = config["provider"]
    model = config[provider]["model"]
    return f"{provider.capitalize()} ({model})"
