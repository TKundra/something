# Lesson 08 — The Memory System

## Goal

Write `something/memory.py`: a **3-tier memory system** that lets the assistant remember
you — within a session, across sessions, and permanently.

You'll learn: **JSON persistence**, using the **LLM to extract structured data**, and a
real **context-management** technique (rolling compression) that keeps long chats from
overflowing the model's context window.

This is the largest module. We'll build it one tier at a time. Take it slowly.

## Concepts

### Why three tiers?

LLMs have a limited **context window** — you can't just feed in every message you've ever
exchanged. And re-sending thousands of tokens every turn is slow and expensive. So we
split memory by *how long it lasts* and *how much it costs*:

| Tier | Name | Lives in | Holds | Cost |
|------|------|----------|-------|------|
| 1 | Long-term (Profile) | `data/user_profile.json` | Facts about you (traits, goals…) | Tiny — injected into the system prompt |
| 2 | Mid-term (Sessions) | `data/sessions.json` | 2–3 sentence summaries of past sessions | Low — last 5 loaded at startup |
| 3 | Short-term (Window) | In memory only | Current session's messages | Bounded — old messages get compressed |

Each solves a different problem. Tier 1: *who you are*. Tier 2: *what we discussed
recently*. Tier 3: *don't overflow the context mid-session*.

### JSON persistence

We save Python dicts/lists to disk as JSON (`json.dump`) and load them back
(`json.load`). Simple, human-readable, built into Python.

## Build it

Create `something/memory.py`. Start with imports:

```python
"""
3-Tier Memory System.
  Tier 1: Long-term profile   (data/user_profile.json) — facts extracted every 5 exchanges
  Tier 2: Mid-term summaries  (data/sessions.json)      — one summary per session, last 5 loaded
  Tier 3: Short-term window   (in memory)               — old messages compressed on the fly
"""

import json
import os
from datetime import datetime
```

---

## Tier 1 — The user profile

### Step 1 — The empty template and the extraction prompt

```python
# A brand new user — all fields empty
EMPTY_PROFILE = {
    "name": "",
    "traits": [],        # e.g. ["curious", "prefers concise answers"]
    "preferences": {},   # e.g. {"communication_style": "direct"}
    "habits": [],        # e.g. ["works in long blocks"]
    "interests": [],     # e.g. ["Python", "system design"]
    "goals": [],         # e.g. ["learn Rust"]
    "notes": [],         # anything else notable
    "updated_at": "",    # ISO timestamp of last update
}

# Sent to the LLM to pull NEW facts out of a conversation. It sees the current
# profile too, so it only returns genuinely new info. The {{}} is an escaped {}
# (an f-string/format literal) telling the model to return empty JSON if nothing's new.
EXTRACT_PROMPT = """Analyze the following conversation and the user's existing profile.
Extract any NEW information about the user that is not already in their profile.

Current profile:
{profile}

Recent conversation:
{conversation}

Return a JSON object with ONLY the new information found. Use these keys:
- "traits": list of personality traits or characteristics
- "preferences": dict of preference key-value pairs
- "habits": list of habits or routines
- "interests": list of interests or topics they care about
- "goals": list of goals or aspirations
- "notes": list of any other notable information

Only include keys where you found new information. If nothing new was learned, return {{}}.
Return ONLY valid JSON, no other text."""
```

### Step 2 — Load and save

```python
def load_profile(path: str) -> dict:
    """Load the profile from disk, or return a blank template if missing."""
    if not os.path.exists(path):
        return EMPTY_PROFILE.copy()
    with open(path, "r") as f:
        return json.load(f)


def save_profile(profile: dict, path: str) -> None:
    """Save the profile with an updated timestamp. Creates data/ if needed."""
    profile["updated_at"] = datetime.now().isoformat()
    os.makedirs(os.path.dirname(path), exist_ok=True)  # create data/ on first run
    with open(path, "w") as f:
        json.dump(profile, f, indent=2)
```

`os.makedirs(..., exist_ok=True)` creates the `data/` folder if it's missing and does
nothing if it exists — so the first save never crashes.

### Step 3 — Merging new facts (no duplicates)

When the LLM returns new facts, we merge them into the profile without creating
duplicates:

```python
def merge_extracted(profile: dict, extracted: dict) -> dict:
    """Merge newly extracted facts into the profile, skipping duplicates."""
    # List fields: add new items only
    for key in ["traits", "habits", "interests", "goals", "notes"]:
        if key in extracted and isinstance(extracted[key], list):
            existing = set(profile.get(key, []))  # set → O(1) membership checks
            for item in extracted[key]:
                if item not in existing:
                    profile.setdefault(key, []).append(item)

    # Preferences is a dict — update() adds/overwrites keys
    if "preferences" in extracted and isinstance(extracted["preferences"], dict):
        profile.setdefault("preferences", {}).update(extracted["preferences"])

    return profile
```

Two idioms:

- Building a `set` from the existing list makes "is this already here?" an instant O(1)
  check instead of scanning the list every time.
- `.setdefault(key, [])` guarantees the list exists before we `.append` to it — safe even
  if the profile is missing that key entirely.

### Step 4 — Extract traits with the LLM

This is Tier 1's brain: hand recent messages to the LLM and ask for structured JSON.

```python
def extract_traits(recent_messages: list[dict], profile: dict, llm_fn, config: dict) -> dict:
    """Ask the LLM to extract new user facts from recent conversation.

    Runs in a background thread every 5 exchanges (see cli.py). On any error
    (bad JSON, network), returns the profile unchanged — no corruption, no crash.
    """
    # Flatten the conversation to text (skip system messages)
    conversation_text = "\n".join(
        f"{m['role'].upper()}: {m['content']}"
        for m in recent_messages if m["role"] != "system"
    )

    prompt = EXTRACT_PROMPT.format(
        profile=json.dumps(profile, indent=2),
        conversation=conversation_text,
    )

    try:
        response = llm_fn(
            [
                {"role": "system", "content": "You extract structured information about users from conversations. Return only valid JSON."},
                {"role": "user", "content": prompt},
            ],
            config,
        )
        response = response.strip()

        # Some models wrap JSON in a ```json ... ``` code fence — strip it
        if response.startswith("```"):
            response = response.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        extracted = json.loads(response)
        return merge_extracted(profile, extracted)
    except (json.JSONDecodeError, Exception):
        # Bad JSON or any network/API error → leave the profile untouched
        return profile
```

Notice `llm_fn` is passed *in* — same dependency-injection idea as `notify_fn`. We'll pass
`chat` from `llm.py`, but tests could pass a fake. The broad `except` is deliberate here:
learning is *best-effort background work*, so a failure should never surface to the user or
corrupt saved data.

---

## Tier 2 — Session summaries

When you quit, the LLM writes a 2–3 sentence summary of the session. Next launch, the last
few summaries are injected so the assistant "remembers yesterday."

### Step 5 — Constants, load, and save

```python
SESSIONS_FILE = "data/sessions.json"

SESSION_SUMMARY_PROMPT = """Summarize this conversation session in 2-3 concise sentences.
Focus on: what topics were discussed, what the user wanted, any decisions made, and any important context for future conversations.

Conversation:
{conversation}

Write only the summary, no preamble."""


def load_sessions(path: str = SESSIONS_FILE) -> list[dict]:
    """Load past session summaries, or [] if none exist."""
    if not os.path.exists(path):
        return []
    with open(path, "r") as f:
        return json.load(f)


def save_session(summary: str, exchange_count: int, path: str = SESSIONS_FILE, max_sessions: int = 20) -> None:
    """Append a new session summary and trim to the most recent max_sessions."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sessions = load_sessions(path)
    sessions.append({
        "timestamp": datetime.now().isoformat(),
        "exchanges": exchange_count,
        "summary": summary,
    })
    sessions = sessions[-max_sessions:]  # keep only the last N — prevents unbounded growth
    with open(path, "w") as f:
        json.dump(sessions, f, indent=2)
```

`sessions[-max_sessions:]` keeps the last N entries and drops older ones, so the file
can't grow forever.

### Step 6 — Generate the summary (with fallbacks)

```python
def generate_session_summary(messages: list[dict], llm_fn, config: dict) -> str:
    """Create a concise session summary via the LLM, with graceful fallbacks."""
    conversation_text = "\n".join(
        f"{m['role'].upper()}: {m['content']}"
        for m in messages if m["role"] != "system"
    )
    non_system = [m for m in messages if m["role"] != "system"]

    # Outcome 1: tiny session (≤2 msgs) — don't waste an API call, store previews
    if len(non_system) <= 2:
        parts = []
        for m in non_system:
            preview = m["content"][:150]
            if len(m["content"]) > 150:
                preview += "..."
            parts.append(f"{m['role']}: {preview}")
        return " | ".join(parts)

    # Outcome 2: normal session — ask the LLM (cap input at 3000 chars)
    try:
        prompt = SESSION_SUMMARY_PROMPT.format(conversation=conversation_text[:3000])
        return llm_fn(
            [
                {"role": "system", "content": "You write concise conversation summaries. Be brief and factual."},
                {"role": "user", "content": prompt},
            ],
            config,
        )
    except Exception:
        # Outcome 3: LLM unreachable (maybe the net died — that's why they're quitting)
        first_user = next((m["content"][:100] for m in non_system if m["role"] == "user"), "")
        return f"Session started with: {first_user}..."
```

Three outcomes, each thoughtful: skip the API call when there's nothing to summarize; cap
input length so a marathon chat doesn't blow the token budget; and degrade gracefully if
the LLM is unreachable at exit.

### Step 7 — Build the context string for injection

```python
def build_session_context(sessions: list[dict], max_sessions: int = 5) -> str:
    """Format recent session summaries into a string for the system context."""
    recent = sessions[-max_sessions:]
    if not recent:
        return ""  # first-time user — nothing to inject

    lines = []
    for s in recent:
        date = s["timestamp"][:10]  # "2026-04-09T14:30:00" → "2026-04-09"
        lines.append(f"[{date}] {s['summary']}")

    return "Summary of previous conversations:\n" + "\n".join(lines)
```

The CLI will drop this string in as a second `system` message at startup.

---

## Tier 3 — In-session compression (the hard part)

**Problem:** A long chat accumulates hundreds of messages that won't fit in the context
window. **Solution:** once the conversation exceeds a threshold, compress the *older*
messages into one summary paragraph and keep the *recent* ones verbatim.

### Step 8 — The compression prompt and `should_compress`

```python
COMPRESS_PROMPT = """Condense the following conversation into a brief summary paragraph.
Preserve: key facts discussed, any user requests or preferences revealed, decisions made, and important context.
Be concise but don't lose critical details.

Conversation to compress:
{conversation}

Write only the summary paragraph, no preamble."""


def should_compress(messages: list[dict], threshold: int = 20) -> bool:
    """True when there are more than `threshold` real conversation messages.

    Excludes system messages and _summary artifacts — only real turns count.
    """
    convo_count = sum(1 for m in messages if m["role"] != "system" and not m.get("_summary"))
    return convo_count > threshold
```

We only count *real* messages: not the system prompt, not previous compression artifacts
(marked with a `_summary` flag we'll set below).

### Step 9 — `compress_messages`, the most complex function

The shape of a message list is always: system message(s) first, then the alternating
user/assistant conversation. Compression rebuilds it as: system message(s) + a
2-message summary "pair" + the last N real messages.

```python
def compress_messages(messages: list[dict], llm_fn, config: dict, keep_recent: int = 10) -> list[dict]:
    """Compress older messages into a rolling summary, keeping recent ones verbatim."""

    # STEP 1 — Separate leading system messages from the conversation
    system_msgs = []
    convo_msgs = []
    for msg in messages:
        # A system message BEFORE any conversation belongs to system_msgs.
        # Once conversation starts, everything else is conversation.
        if msg["role"] == "system" and not convo_msgs:
            system_msgs.append(msg)
        else:
            convo_msgs.append(msg)

    # Not enough to compress? Return unchanged.
    if len(convo_msgs) <= keep_recent:
        return messages

    # STEP 2 — Split into OLD (compress) and RECENT (keep verbatim)
    to_compress = convo_msgs[:-keep_recent]  # everything except the last N
    to_keep = convo_msgs[-keep_recent:]      # the last N

    # STEP 3 — Pull the previous summary out of the OLD chunk (if this isn't the first
    # compression). We fold it into the new summary so context accumulates.
    existing_summary = ""
    actual_to_compress = []
    for msg in to_compress:
        if msg.get("_summary"):
            existing_summary = msg["content"]   # a prior compression artifact
        else:
            actual_to_compress.append(msg)      # a real message to compress

    # STEP 4 — Ask the LLM to compress old messages (+ any prior summary) into a paragraph
    parts = []
    if existing_summary:
        parts.append(f"Previous context: {existing_summary}")
    for m in actual_to_compress:
        parts.append(f"{m['role'].upper()}: {m['content']}")
    conversation_text = "\n".join(parts)

    try:
        prompt = COMPRESS_PROMPT.format(conversation=conversation_text[:3000])
        summary = llm_fn(
            [
                {"role": "system", "content": "You compress conversations into brief summaries. Be concise but preserve key details."},
                {"role": "user", "content": prompt},
            ],
            config,
        )
    except Exception:
        # Fallback: just list the last few user-message topics
        snippets = [m["content"][:80] for m in actual_to_compress if m["role"] == "user"]
        summary = "Topics discussed: " + "; ".join(snippets[-5:])

    # STEP 5 — Rebuild: system msgs + a fake user/assistant summary pair + recent msgs
    summary_msg = {
        "role": "user",
        "content": f"[Conversation history summary: {summary}]",
        "_summary": True,   # internal marker — stripped before sending to the LLM
    }
    ack_msg = {
        "role": "assistant",
        "content": "I remember our earlier conversation. How can I help you now?",
        "_summary": True,
    }
    return system_msgs + [summary_msg, ack_msg] + to_keep
```

The two subtle design choices:

- **Why a user+assistant *pair*?** LLMs expect alternating user/assistant turns. A lone
  "user" summary would look like a question the model must answer. The fake assistant "ack"
  frames it as *context*, not a prompt.
- **The `_summary` flag.** It marks these as compression artifacts so we can (a) fold them
  into the *next* compression instead of losing them — that's Step 3 — and (b) strip them
  before sending to the LLM (the CLI does this). It's an internal bookkeeping field, never
  sent over the wire.

Trace the sizes: with `keep_recent=10` and 22 conversation messages, the first 12 collapse
into 2 summary messages, leaving `system + 2 + 10` — much smaller, and it stays bounded no
matter how long you chat.

## Checkpoint

Test the pure-logic parts (no LLM needed) by injecting a fake `llm_fn`:

```bash
python3 -c "
from something.memory import merge_extracted, should_compress, compress_messages, build_session_context

# merge dedupes
p = {'interests': ['Python']}
merge_extracted(p, {'interests': ['Python', 'Rust'], 'goals': ['focus']})
print('merged:', p)   # Python not duplicated, Rust + goals added

# should_compress ignores system/_summary messages
msgs = [{'role':'system','content':'x'}] + [{'role':'user','content':'hi'}]*25
print('compress?', should_compress(msgs, threshold=20))  # True

# compress_messages with a fake LLM
fake = lambda messages, cfg: 'SUMMARY OF OLD STUFF'
built = [{'role':'system','content':'sys'}] + [{'role':'user','content':f'm{i}'} for i in range(24)]
out = compress_messages(built, fake, {}, keep_recent=10)
print('before:', len(built), 'after:', len(out))   # 25 -> 13 (1 sys + 2 summary + 10 kept)
print('has summary flag:', any(m.get('_summary') for m in out))

# session context formatting
print(build_session_context([{'timestamp':'2026-04-09T10:00','summary':'talked Python'}]))
"
```

You should see the merge dedupe correctly, `compress? True`, the message count drop from
25 to 13, a summary flag present, and a formatted session-context string. That exercises
all three tiers' core logic without needing a live LLM.

## Recap & Next

You built the most sophisticated part of the app: persistent JSON storage, LLM-powered
fact extraction with duplicate-safe merging, session summaries with graceful fallbacks,
and a rolling compression scheme that keeps context bounded forever. These are real
techniques used in production AI apps.

Next: **[Lesson 09 — The coach](09-coach.md)**, a deliberately tiny module that shows the
value of good separation of concerns.
