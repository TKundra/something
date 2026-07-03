"""
3-Tier Memory System for SOMETHING.

Manages how the assistant remembers information efficiently:

  Tier 1 — Long-term Memory (User Profile)
    What:  Structured facts about the user (traits, interests, goals, habits)
    Where: data/user_profile.json
    How:   Every 5 exchanges, the LLM extracts new facts from the conversation
    Cost:  ~100-200 tokens in system prompt. Tiny footprint, highest value.

  Tier 2 — Mid-term Memory (Session Summaries)
    What:  2-3 sentence LLM-generated summary of each past session
    Where: data/sessions.json
    How:   Generated when the user exits (/quit). Last 5 loaded on startup.
    Cost:  ~200-400 tokens. Gives cross-session continuity without full logs.

  Tier 3 — Short-term Memory (Sliding Window + Compression)
    What:  Current session messages with automatic compression
    Where: In-memory only (not persisted as raw messages)
    How:   When messages exceed threshold (default 20), older messages are
           LLM-compressed into a rolling summary. Last 10 kept verbatim.
    Cost:  Bounded — never exceeds ~keep_recent + summary paragraph.

This design means:
  - You can chat for hours without hitting context limits (Tier 3 compresses)
  - The assistant remembers last week's conversation (Tier 2 summaries)
  - The assistant knows who you are and what you care about (Tier 1 profile)
  - Total token overhead stays small regardless of usage history
"""

import json
import os
from datetime import datetime

# ═══════════════════════════════════════════════════════════════════════════
#  TIER 1: Long-term Memory (User Profile)
# ═══════════════════════════════════════════════════════════════════════════

# Template for a brand new user — all fields empty
EMPTY_PROFILE = {
    "name": "",
    "traits": [],        # e.g. ["curious", "detail-oriented", "prefers concise answers"]
    "preferences": {},   # e.g. {"theme": "dark", "communication_style": "direct"}
    "habits": [],        # e.g. ["works in long blocks", "skips lunch breaks"]
    "interests": [],     # e.g. ["Python", "system design", "productivity"]
    "goals": [],         # e.g. ["learn Rust", "improve focus habits"]
    "notes": [],         # anything else notable
    "updated_at": "",    # ISO timestamp of last update
}

def _read_file(path: str):
    with open(path, "r") as f:
        return json.load(f)

def load_profile(path: str) -> dict:
    """Load user profile from disk, or return empty template if it doesn't exist.
    Called once at the start of every session by run_cli() in cli.py.

    Example:
        profile = load_profile("data/user_profile.json")
        # Returns: {"name": "Tarun", "traits": ["curious"], ...}
        # Or if file doesn't exist: {"name": "", "traits": [], ...}
    """
    if not os.path.exists(path):
        return EMPTY_PROFILE.copy()
    return _read_file(path)

def save_profile(profile: dict, path: str) -> None:
    """Save user profile to disk with updated timestamp.

    Called:
      - After trait extraction (every 5 exchanges, from _background_learn)
      - After name detection (first exchange, from run_cli)
      - On /quit (from _save_and_exit)
      - On /forget (after clearing the profile)

    Creates the parent directory ("data/") if needed (handles first run).
    """

    # Stamp when this profile was last modified
    profile["updated_at"] = datetime.now().isoformat()

    # os.makedirs with exist_ok=True creates "data/" if it doesn't exist,
    # and does nothing if it already does. Prevents crash on first run.
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(profile, f, indent=2)

# This prompt is sent to the LLM to extract new facts from conversation.
# It includes the current profile so the LLM only returns genuinely NEW info.
# The {{}} is an escaped {} for the f-string — tells LLM to return empty JSON
# if nothing new was learned.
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

def merge_extracted(profile: dict, extracted: dict) -> dict:
    """Merge newly extracted facts into the existing profile.

    This is the function that actually updates the profile with new facts.
    It's called by extract_traits() after the LLM returns new info.

    For list fields (traits, habits, etc.): adds new items, skips duplicates.
    For preferences dict: updates/adds key-value pairs.

    Example:
        Current profile:  {"traits": ["curious"],       "interests": ["Python"]}
        LLM extracted:    {"traits": ["detail-oriented"], "interests": ["Python", "Rust"]}

        After merge:      {"traits": ["curious", "detail-oriented"], "interests": ["Python", "Rust"]}
        - "curious" was kept (already existed)
        - "detail-oriented" was added (new)
        - "Python" was NOT duplicated (already existed)
        - "Rust" was added (new)

    This is safe to call repeatedly — it won't create duplicate entries.
    """
    # Handle list fields: traits, habits, interests, goals, notes
    for key in ["traits", "habits", "interests", "goals", "notes"]:
        # Only process if the LLM actually returned this key and it's a list
        if key in extracted and isinstance(extracted[key], list):
            # Convert existing items to a set for fast O(1) "already exists?" checks
            # e.g. {"curious", "detail-oriented"} — checking "is X in here?" is instant
            existing = set(profile.get(key, []))
            for item in extracted[key]:
                if item not in existing:
                    # .setdefault(key, []) ensures the list exists before appending
                    # This handles the edge case where the profile key is missing entirely
                    profile.setdefault(key, []).append(item)

    # Handle preferences dict separately (key-value pairs, not a list)
    if "preferences" in extracted and isinstance(extracted["preferences"], dict):
        # dict.update() adds new keys AND overwrites existing ones
        # e.g. {"theme": "dark"}.update({"theme": "light", "font": "mono"})
        #   → {"theme": "light", "font": "mono"}
        profile.setdefault("preferences", {}).update(extracted["preferences"])

    return profile

def extract_traits(recent_messages: list[dict], profile: dict, llm_fn, config: dict) -> dict:
    """Ask the LLM to extract new user facts from recent conversation.

    This is the brain of Tier 1 memory. Here's what happens step by step:

    1. Take the last ~10 messages from the chat (passed in as recent_messages)
    2. Format them as text: "USER: hello\nASSISTANT: hi there\n..."
    3. Send them to the LLM along with the current profile
    4. The LLM returns JSON like: {"interests": ["Rust"], "goals": ["learn async"]}
    5. merge_extracted() adds those new facts to the profile

    Called in a background thread every 5 exchanges (see cli.py).
    If the LLM returns invalid JSON or errors out, the profile is
    returned unchanged — no corruption, no crash.

    Why background thread? Because this is an extra LLM call that the user
    doesn't need to wait for. The chat stays fast while learning happens silently.
    """

    # Build a text dump of the conversation (excluding system messages)
    # Result looks like:
    #   "USER: What's the best way to learn Rust?\nASSISTANT: I'd recommend..."
    conversation_text = "\n".join(
        f"{m['role'].upper()}: {m['content']}"
        for m in recent_messages
        if m['role'] != "system"
    )

    # Fill in the extraction prompt template with the current profile and conversation
    # The LLM sees BOTH so it can compare and only return NEW facts
    prompt = EXTRACT_PROMPT.format(
        profile=json.dumps(profile, indent=2),
        conversation=conversation_text,
    )

    try:
        # Ask the LLM to analyze the conversation and extract facts
        response = llm_fn(
            [
                {
                    "role": "system",
                    "content": "You extract structured information about users from conversations. Return only valid JSON."
                },
                {
                    "role": "user",
                    "content": prompt
                },
            ],
            config,
        )
        response = response.strip()

        # Some LLMs wrap their JSON response in markdown code blocks like:
        #   ```json
        #   {"traits": ["curious"]}
        #   ```
        # We need to strip that wrapper to get the raw JSON
        if response.startswith("```"):
            # Split on first newline to skip "```json", then rsplit on last "```"
            response = response.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        # Parse the JSON string into a Python dict
        # e.g. '{"interests": ["Rust"]}' → {"interests": ["Rust"]}
        extracted = json.loads(response)

        # Merge the new facts into the existing profile and return it
        return merge_extracted(profile, extracted)
    except (json.JSONDecodeError, Exception):
        # Two things can go wrong:
        #   1. json.JSONDecodeError — LLM returned text that isn't valid JSON
        #   2. Any other Exception — network error, timeout, API error, etc.
        #
        # In BOTH cases, we just return the profile unchanged.
        # No data lost, no crash. We'll try again in 5 more exchanges.
        return profile

# ═══════════════════════════════════════════════════════════════════════════
#  TIER 2: Mid-term Memory (Session Summaries)
#
#  Each time the user exits, the LLM generates a 2-3 sentence summary
#  of the session. On next startup, the last 5 summaries are injected
#  as context so the assistant remembers what was discussed.
#
#  Example session summary:
#    "User asked about Python decorators and discussed their project
#     structure. They're working on a CLI tool and prefer minimal
#     dependencies. Decided to use click instead of argparse."
# ═══════════════════════════════════════════════════════════════════════════

SESSION_SUMMARY_PROMPT = """Summarize this conversation session in 2-3 concise sentences.
Focus on: what topics were discussed, what the user wanted, any decisions made, and any important context for future conversations.

Conversation:
{conversation}

Write only the summary, no preamble."""

def load_sessions(path: str) -> list[dict]:
    """Load past session summaries from disk.
    Called once at session start by run_cli() in cli.py.

    Returns a list like:
    [
        {"timestamp": "2026-04-08T...", "exchanges": 5, "summary": "User asked about..."},
        {"timestamp": "2026-04-09T...", "exchanges": 12, "summary": "Discussed..."},
    ]
    Or an empty list [] if no sessions exist yet.
    """
    if not os.path.exists(path):
        return []
    return _read_file(path)

def save_session(
        summary: str,
        exchange_count: int,
        path: str,
        max_sessions: int = 20
) -> None:
    """Append a new session summary and trim to max_sessions.

    Called by _save_and_exit() in cli.py when the user types /quit.

    What it does:
      1. Load existing sessions from disk
      2. Append the new session (timestamp + exchange count + summary text)
      3. If there are more than max_sessions, drop the oldest ones
      4. Write back to disk

    Each session entry looks like:
    {
        "timestamp": "2026-04-06T14:30:00",
        "exchanges": 12,                      ← how many back-and-forth chats happened
        "summary": "User asked about..."      ← LLM-generated 2-3 sentence summary
    }
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)

    # Load what's already on disk (could be 0 to 20 sessions)
    sessions = load_sessions(path)

    # append the new session
    sessions.append({
        "timestamp": datetime.now().isoformat(),
        "exchanges": exchange_count,
        "summary": summary,
    })

    # Keep only the most recent N sessions to prevent unbounded growth
    # e.g. if max_sessions=20 and we now have 21, drop the oldest one
    # sessions[-20:] takes the last 20 items from the list
    sessions = sessions[-max_sessions:]

    with open(path, "w") as f:
        json.dump(sessions, f, indent=2)

def build_session_context(sessions: list[dict], max_sessions: int = 5) -> str:
    """Build a context string from recent session summaries for injection.

    Called once at session start by run_cli(). The result is added as a
    system message so the LLM knows what happened in previous conversations.

    Takes the last 5 sessions and formats them like:

        Summary of previous conversations:
        [2026-04-04] User asked about Python decorators and project structure.
        [2026-04-05] Discussed productivity techniques. User prefers Pomodoro.

    This string goes into messages[1] (right after the system prompt).
    The LLM reads it and can reference past topics naturally:
        "As we discussed yesterday about decorators..."

    Returns empty string "" if there are no past sessions (first time user).
    """

    # Take only the most recent N sessions
    recent = sessions[-max_sessions:]
    if not recent:
        return ""

    lines = []
    for s in recent:
        # s["timestamp"] is like "2026-04-09T14:30:00.123456"
        # [:10] extracts just "2026-04-09" (the date part)
        date = s["timestamp"][:10]
        lines.append(f"[{date}] {s['summary']}")

    return "Summary of previous conversations:\n" + "\n".join(lines)

def generate_session_summary(
        messages: list[dict],
        llm_fn,
        config: dict
) -> str:
    """Use the LLM to create a concise session summary.

    Called when the user exits (/quit). The summary captures what happened
    in this session so the assistant can reference it next time.

    Three possible outcomes:
      1. Short session (1 exchange) → just store a preview, don't waste an LLM call
      2. Normal session → LLM generates 2-3 sentence summary
      3. LLM fails → fallback to storing the first user message as a preview

    Example LLM-generated summary:
        "User discussed Python project structure and asked about decorators.
         They're building a CLI tool and decided to use click over argparse."
    """

    # Build the full conversation as text, excluding system messages
    # Result: "USER: hello\nASSISTANT: hi\nUSER: what is...\nASSISTANT: ..."
    conversation_text = "\n".join(
        f"{m['role'].upper()}: {m['content']}"
        for m in messages
        if m["role"] != "system"
    )

    # Filter out system messages to count actual conversation messages
    non_system = [m for m in messages if m["role"] != "system"]

    # ── Outcome 1: Very short session ────────────────────────────────
    # If there's only 1-2 messages (e.g. user said "hi", AI said "hello"),
    # don't waste an API call. Just store truncated previews.
    if len(non_system) <= 2:
        parts = []

        for m in non_system:
            # Take first 150 chars of each message
            preview = m["content"][:150]
            if len(m["content"]) > 150:
                preview += "..."
            parts.append(f"{m['role']}: {preview}")

        # Result: "user: hello | assistant: Hi! How can I help?"
        return "| ".join(parts)

    # ── Outcome 2: Normal session — ask LLM to summarize ────────────
    try:
        # Cap at 3000 chars to stay within reasonable token limits.
        # A 2-hour chat could be 50,000 chars — we don't need all of it.
        # The LLM can get the gist from the first 3000 chars.
        prompt = SESSION_SUMMARY_PROMPT.format(conversation=conversation_text[:3000])
        return llm_fn(
            [
                {
                    "role": "system",
                    "content": "You write concise conversation summaries. Be brief and factual."
                },
                {
                    "role": "user",
                    "content": prompt
                },
            ],
            config,
        )
    except Exception:
        # ── Outcome 3: LLM unreachable — best-effort fallback ───────
        # The user might be quitting because their internet died.
        # Don't crash — just save what we can from the raw text.
        first_user = next((m["content"][:100] for m in non_system if m["role"] == "user"), "")
        return f"Session started with: {first_user}..."

def should_compress(messages: list[dict], threshold: int = 20) -> bool:
    """Check if the conversation is long enough to trigger compression.

    Called after every exchange in run_cli(). Returns True when it's time
    to compress.

    Only counts REAL conversation messages — excludes:
      - system messages (prompt + session context) — always present, not conversation
      - _summary messages (compression artifacts) — don't count compressed summaries

    Example:
        messages = [system, system, summary, ack, user, assistant, user, assistant, ...]
                    ^^^^^^  ^^^^^^  ^^^^^^^  ^^^  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
                    skip    skip    skip     skip  count these → if > 20, compress!
    """

    convo_count = sum(1 for m in messages if m["role"] != "system" and not m.get("_summary"))
    return convo_count > threshold

# ═══════════════════════════════════════════════════════════════════════════
#  TIER 3: In-Session Compression (Sliding Window)
#
#  Problem: LLMs have limited context windows. A 2-hour chat session
#           could produce hundreds of messages that won't fit.
#
#  Solution: When messages exceed a threshold (default 20), compress
#            older messages into a single summary paragraph. Keep the
#            most recent messages (default 10) verbatim so the LLM
#            has full context for the current topic.
#
#  Message list structure after compression:
#    [system_prompt]                    ← always first
#    [session_context]?                 ← Tier 2 summaries (if any)
#    [rolling_summary, ack]            ← compressed older messages
#    [user, assistant, user, ...]      ← last 10 messages verbatim
#
#  The _summary flag on messages marks them as compression artifacts
#  so we can identify and re-compress them on subsequent passes.
# ═══════════════════════════════════════════════════════════════════════════

COMPRESS_PROMPT = """Condense the following conversation into a brief summary paragraph.
Preserve: key facts discussed, any user requests or preferences revealed, decisions made, and important context.
Be concise but don't lose critical details.

Conversation to compress:
{conversation}

Write only the summary paragraph, no preamble."""

def compress_messages(
        messages: list[dict],
        llm_fn,
        config: dict,
        keep_recent: int = 10
) -> list[dict]:
    """Compress older messages into a rolling summary, keeping recent ones verbatim.

    This is the most complex function in the project. Let's walk through it
    with a concrete example.

    BEFORE (22 messages total, threshold=20 triggers compression):
        messages = [
            {system: "You are SOMETHING..."},            ← system_msgs[0]
            {system: "Summary of previous sessions..."}, ← system_msgs[1]
            {user: "msg 1"},                             ─┐
            {assistant: "reply 1"},                       │
            {user: "msg 2"},                              │ OLD (12 msgs)
            {assistant: "reply 2"},                       │ → will be compressed
            ...                                           │   into 1 paragraph
            {user: "msg 6"},                              │
            {assistant: "reply 6"},                      ─┘
            {user: "msg 7"},                             ─┐
            {assistant: "reply 7"},                       │
            ...                                           │ RECENT (10 msgs)
            {user: "msg 11"},                             │ → kept word-for-word
            {assistant: "reply 11"},                     ─┘
        ]

    AFTER (14 messages total — much shorter!):
        messages = [
            {system: "You are SOMETHING..."},             ← same
            {system: "Summary of previous sessions..."},  ← same
            {user: "[Summary: discussed X, Y, Z...]",    ─┐ compressed old msgs
                _summary: True},                          │ (2 fake messages)
            {assistant: "I remember our conversation.",   │
                _summary: True},                         ─┘
            {user: "msg 7"},                             ─┐
            {assistant: "reply 7"},                       │ same 10 recent
            ...                                           │ messages, untouched
            {user: "msg 11"},                             │
            {assistant: "reply 11"},                     ─┘
        ]

    The function does this in 5 steps.
    """

    # ── STEP 1: Separate system messages from conversation ───────────
    #
    # The messages list always starts with 1-2 system messages:
    #   messages[0] = system prompt ("You are SOMETHING, assistant for Tarun...")
    #   messages[1] = session context ("Summary of previous conversations...")  ← optional
    #
    # After those, it's all user/assistant messages (the actual conversation).
    # We need to separate them because system messages are NEVER compressed.
    #
    # system_msgs = everything at the start with role="system"
    # convo_msgs  = everything after that (user + assistant messages)

    system_msgs = []  # Will hold: [{system: prompt}, {system: session_context}]
    convo_msgs = []   # Will hold: [{user: "msg1"}, {assistant: "reply1"}, ...]

    for msg in messages:
        # "not convo_msgs" means we haven't seen any non-system message yet.
        # Once we hit the first user/assistant message, ALL subsequent messages
        # go into convo_msgs (even if a system message appears later, which shouldn't happen).
        if msg["role"] == "system" and not convo_msgs:
            system_msgs.append(msg)
        else:
            convo_msgs.append(msg)

    # If there aren't enough conversation messages to compress, return unchanged.
    # This can happen if keep_recent=10 and there are only 8 conversation messages.
    if len(convo_msgs) <= keep_recent:
        return messages

    # ── STEP 2: Split conversation into OLD and RECENT ───────────────
    #
    # Example with 22 convo messages and keep_recent=10:
    #   to_compress = convo_msgs[:-10]  → first 12 messages (OLD — will be summarized)
    #   to_keep     = convo_msgs[-10:]  → last 10 messages  (RECENT — kept verbatim)
    #
    # Python's [-N:] slice takes the last N items from a list.
    # Python's [:-N] slice takes everything EXCEPT the last N items.

    to_compress = convo_msgs[:-keep_recent]  # Old messages → will become a summary
    to_keep = convo_msgs[-keep_recent:]      # Recent messages → kept as-is

    # ── STEP 3: Handle existing summary from previous compression ────
    #
    # If we've already compressed once before, the to_compress list will contain
    # our previous summary messages (marked with _summary=True).
    # We need to INCLUDE that old summary in the new compression so context
    # accumulates over time instead of being lost.
    #
    # Example: If this is the 2nd compression, to_compress might look like:
    #   [{user: "[Summary: talked about Python...]", _summary: True},    ← old summary
    #    {assistant: "I remember...", _summary: True},                   ← old ack
    #    {user: "msg 7"},                                                ← new msgs
    #    {assistant: "reply 7"},
    #    ...]
    #
    # We separate them: old summary text goes into existing_summary,
    # actual new messages go into actual_to_compress.

    existing_summary = ""       # Text from previous compression (if any)
    actual_to_compress = []     # Real user/assistant messages to compress

    for msg in to_compress:
        if msg.get("_summary"):
            # This is a compression artifact from last time — grab its text
            existing_summary = msg["content"]
        else:
            # This is a real conversation message — needs to be compressed
            actual_to_compress.append(msg)

    # ── STEP 4: Ask the LLM to compress the old messages ────────────
    #
    # We build a text block with:
    #   - The previous summary (if any) — so context accumulates
    #   - All the old messages formatted as "USER: ... / ASSISTANT: ..."
    # Then we ask the LLM to condense it into one paragraph.
    parts = []
    if existing_summary:
        # Include the old summary so the LLM knows what came before
        parts.append(f"Previous context: {existing_summary}")
    for m in actual_to_compress:
        # Format each message: "USER: What is Python?" or "ASSISTANT: Python is..."
        parts.append(f"{m['role'].upper()}: {m['content']}")
    conversation_text = "\n".join(parts)

    try:
        # Cap at 3000 chars — very long conversations don't need every word,
        # the LLM can get the gist from the first ~3000 characters
        prompt = COMPRESS_PROMPT.format(conversation=conversation_text[:3000])
        summary = llm_fn(
            [
                {
                    "role": "system",
                    "content": "You compress conversations into brief summaries. Be concise but preserve key details."
                },
                {
                    "role": "user",
                    "content": prompt
                },
            ],
            config,
        )
    except Exception:
        # LLM failed (network error, timeout, etc.)
        # Fallback: just list the topics from user messages
        # e.g. "Topics discussed: What is Python?; How do decorators work?"
        snippets = []
        for m in actual_to_compress:
            if m["role"] == "user":
                snippets.append(m["content"][:80])
        summary = "Topics discussed: " + "; ".join(snippets[-5:])

    # ── STEP 5: Rebuild the message list ─────────────────────────────
    #
    # We create 2 fake messages to hold the summary:
    #
    #   summary_msg (role=user):      "[Conversation history summary: ...]"
    #   ack_msg (role=assistant):     "I remember our earlier conversation."
    #
    # Why a user+assistant PAIR?
    # Because LLMs expect alternating user/assistant messages.
    # If we just injected a lone "user" summary, the LLM would think
    # the user is asking a question and try to answer it.
    # The fake "assistant" ack tells the LLM "this is context, not a question."
    #
    # The _summary=True flag is our internal marker. It tells us:
    #   "This message is a compression artifact, not a real conversation."
    # We use it to:
    #   - Identify and re-compress on the next pass (Step 3 above)
    #   - Strip it before sending to the LLM (cli.py removes _summary keys)
    #   - Count compressions in /memory stats

    summary_msg = {
        "role": "user",
        "content": f"[Conversation history summary: {summary}]",
        "_summary": True,   # Internal marker — stripped before sending to LLM
    }
    ack_msg = {
        "role": "assistant",
        "content": "I remember our earlier conversation. How can I help you now?",
        "_summary": True,
    }

    # Final assembly: system messages + summary pair + recent messages
    # e.g. [system, system, summary_user, summary_assistant, msg7, reply7, ..., msg11, reply11]
    return system_msgs + [summary_msg, ack_msg] + to_keep
