# SOMETHING

```
  ███████╗ ██████╗ ███╗   ███╗███████╗████████╗██╗  ██╗██╗███╗   ██╗ ██████╗
  ██╔════╝██╔═══██╗████╗ ████║██╔════╝╚══██╔══╝██║  ██║██║████╗  ██║██╔════╝
  ███████╗██║   ██║██╔████╔██║█████╗     ██║   ███████║██║██╔██╗ ██║██║  ███╗
  ╚════██║██║   ██║██║╚██╔╝██║██╔══╝     ██║   ██╔══██║██║██║╚██╗██║██║   ██║
  ███████║╚██████╔╝██║ ╚═╝ ██║███████╗   ██║   ██║  ██║██║██║ ╚████║╚██████╔╝
  ╚══════╝ ╚═════╝ ╚═╝     ╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝╚═╝╚═╝  ╚═══╝ ╚═════╝
```

> **A personal AI productivity assistant that lives in your terminal.**
> It chats, it remembers you across sessions, it nudges you to take breaks, and it
> keeps you motivated — all from one lightweight Python CLI that works with **Gemini**,
> **Groq**, or a **local Ollama** model.

---

## Table of Contents

- [What is SOMETHING?](#what-is-something)
- [Key Features](#key-features)
- [Quick Start](#quick-start)
- [How It Works (Architecture)](#how-it-works-architecture)
- [The 3-Tier Memory System](#the-3-tier-memory-system)
- [Provider Abstraction](#provider-abstraction)
- [Background Services](#background-services)
- [Chat Commands](#chat-commands)
- [Configuration](#configuration)
- [Project Layout](#project-layout)
- [Extending SOMETHING](#extending-something)
- [Security Note](#security-note)

---

## What is SOMETHING?

SOMETHING is a command-line chat assistant with a memory. Unlike a plain wrapper
around an LLM API, it **learns who you are over time** and carries that knowledge
from one conversation to the next. Chat with it for a week and it starts referencing
your goals, habits, and interests without you repeating yourself.

While you work, two quiet background services run alongside the chat: a **break timer**
that reminds you to step away on a schedule, and a **motivational quote** feed. Both
push native desktop notifications.

It is deliberately small — pure Python, only two dependencies (`pyyaml` and `requests`) —
so the entire system is easy to read end to end.

---

## Key Features

| Feature | What it does |
|---------|--------------|
| 🧠 **Persistent memory** | Remembers your name, traits, goals, and past sessions across restarts |
| 🔌 **Multi-provider** | Swap between Gemini, Groq, and local Ollama by changing one config value |
| ⚡ **Streaming replies** | Responses print token-by-token as they arrive |
| ⏰ **Break reminders** | Desktop notification every N minutes so you don't burn out |
| 💬 **Motivational quotes** | Periodic notifications + on-demand LLM-generated quotes on any topic |
| 🎯 **Personalized coaching** | `/coach` gives advice grounded in *your* learned profile |
| 📉 **Auto-compression** | Long conversations are summarized on the fly so you never hit context limits |
| 🎨 **Colored terminal UI** | ANSI-styled prompts, banner, and status output |

---

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Pick a provider and get a key

- **Groq** — free tier, very fast → https://console.groq.com
- **Gemini** — free tier available → https://aistudio.google.com/apikey
- **Ollama** — fully local, no key → https://ollama.com (then `ollama serve`)

### 3. Run it

```bash
python3 main.py
```

On first launch you'll be walked through a provider menu, prompted for an API key
(if needed), and asked whether to save the choice. Then you're dropped into the chat.

```
Choose your LLM provider:

  1) Gemini
     Google Gemini API (fast, free tier available)
  2) Groq  (key configured)
     Groq API (very fast cloud inference, free tier available)
  3) Ollama  (local)
     Local LLM via Ollama (requires GPU for good speed)

Enter choice (1-3): _
```

---

## How It Works (Architecture)

At startup, `main.py` orchestrates a fixed sequence: load config → show banner →
select provider → verify the connection → spin up background threads → hand control
to the chat loop.

```
                          ┌──────────────────────────────────────────┐
                          │                 main.py                  │
                          │        (startup orchestrator)            │
                          └──────────────────────────────────────────┘
                                            │
        ┌───────────────┬───────────────────┼───────────────────┬──────────────┐
        ▼               ▼                   ▼                   ▼              ▼
  ┌───────────┐   ┌───────────┐      ┌────────────┐      ┌───────────┐  ┌───────────┐
  │ config.py │   │  llm.py   │      │  timer.py  │      │ quotes.py │  │  cli.py   │
  │           │   │           │      │ (thread)   │      │ (thread)  │  │ chat loop │
  │ load/save │   │ provider  │      │ break      │      │ periodic  │  │  (REPL)   │
  │ YAML +    │   │ dispatch  │      │ reminders  │      │ quotes    │  │           │
  │ defaults  │   │           │      └─────┬──────┘      └─────┬─────┘  └─────┬─────┘
  └───────────┘   └─────┬─────┘            │                   │              │
                        │                  │                   │              │
                        │                  ▼                   ▼              │
                        │            ┌──────────────────────────────┐         │
                        │            │        notifier.py           │         │
                        │            │  notify-send → desktop popup │         │
                        │            │  (falls back to terminal)    │         │
                        │            └──────────────────────────────┘         │
                        │                                                     │
                        │        ┌─────────────────────────────────────┐      │
                        └───────►│              memory.py              │◄─────┘
                                 │   3-tier memory + prompts.py        │
                                 │   profile / sessions / compression  │
                                 └───────────────┬─────────────────────┘
                                                 ▼
                                         ┌───────────────┐
                                         │    data/      │
                                         │ user_profile  │
                                         │  sessions     │
                                         └───────────────┘
```

**Startup flow, step by step:**

```
  ┌─────────────┐
  │   START     │
  └──────┬──────┘
         ▼
  load_config("config.yaml")  ── creates file with defaults if missing
         ▼
  print ASCII banner
         ▼
  provider saved? ──── no ───► show provider menu ──► (prompt for API key)
         │ yes                          │
         ▼                              ▼
  offer to switch  ◄────────────────────┘
         ▼
  check_provider()  ── unreachable ──► print helpful error ──► EXIT(1)
         │ OK
         ▼
  start WorkTimer thread   (if timer.enabled)
  start QuoteService thread (if quotes.enabled)
         ▼
  run_cli()  ── blocks in the REPL until /quit or Ctrl+C ──► save & exit
```

---

## The 3-Tier Memory System

This is the heart of SOMETHING. Instead of dumping the entire chat history into
every request (expensive, and it eventually overflows the context window), memory
is split into three tiers with different lifetimes and costs. Together they keep
total token overhead small no matter how long you've been using the app.

```
   ┌────────────────────────────────────────────────────────────────────────┐
   │  TIER 1 — LONG-TERM  ·  Who you are            data/user_profile.json  │
   │  ──────────────────────────────────────────────────────────────────────│
   │  Structured facts: name, traits, interests, goals, habits, prefs       │
   │  Updated: every 5 exchanges, an LLM extracts NEW facts in the          │
   │           background (non-blocking) and merges them in (no dupes).     │
   │  Cost: ~100-200 tokens, injected into the system prompt.               │
   └────────────────────────────────────────────────────────────────────────┘
   ┌────────────────────────────────────────────────────────────────────────┐
   │  TIER 2 — MID-TERM  ·  What happened before      data/sessions.json    │
   │  ──────────────────────────────────────────────────────────────────────│
   │  A 2-3 sentence LLM summary of each past session.                      │
   │  Written: on /quit.   Read: last 5 loaded at startup as context.       │
   │  Cost: ~200-400 tokens. Gives cross-session continuity.                │
   └────────────────────────────────────────────────────────────────────────┘
   ┌────────────────────────────────────────────────────────────────────────┐
   │  TIER 3 — SHORT-TERM  ·  The current chat        (in-memory only)      │
   │  ──────────────────────────────────────────────────────────────────────│
   │  Live message list. When it grows past `compress_threshold` (20),      │
   │  older messages are LLM-summarized into a rolling paragraph while      │
   │  the last `keep_recent` (10) are kept verbatim.                        │
   │  Cost: bounded — never grows without limit.                            │
   └────────────────────────────────────────────────────────────────────────┘
```

### How the tiers assemble into a single request

Every message you send is answered with a request built like this:

```
   messages = [
     ┌──────────────────────────────────────────────┐
     │ system: SYSTEM PROMPT                        │ ◄── Tier 1: your profile
     │         "You are SOMETHING, assistant for    │     baked into the prompt
     │          Tarun. Traits: curious, ..."        │
     ├──────────────────────────────────────────────┤
     │ system: "Summary of previous conversations:  │ ◄── Tier 2: last 5 session
     │          [2026-07-01] Discussed Rust ..."    │     summaries
     ├──────────────────────────────────────────────┤
     │ user/assistant: rolling summary pair         │ ◄── Tier 3: compressed
     │                 (only after compression)     │     older messages
     ├──────────────────────────────────────────────┤
     │ user: "..."      ┐                           │ ◄── Tier 3: recent
     │ assistant: "..." │ last ~10 messages,        │     messages, verbatim
     │ user: "..."      ┘ word-for-word             │
     └──────────────────────────────────────────────┘
   ]
```

### Tier 3 compression, visualized

When the conversation exceeds the threshold, `compress_messages()` folds the old
turns into a summary and keeps the recent ones untouched:

```
  BEFORE  (22 conversation messages — over threshold)
  ┌───────────────────────────────────────────────────────────────┐
  │ system  system │ msg1 reply1 ... msg6 reply6 │ msg7 ... msg11 │
  │  (kept as-is)  │   OLD — 12 messages         │  RECENT — 10   │
  └────────────────┴─────────────┬───────────────┴────────────────┘
                                 │  LLM summarizes into 1 paragraph
                                 ▼
  AFTER  (14 messages — much shorter)
  ┌─────────────────────────────────────────────────────────────┐
  │ system  system │ [summary] [ack]  │ msg7 ... msg11          │
  │  (kept as-is)  │ 2 fake msgs      │  RECENT — untouched     │
  └────────────────┴──────────────────┴─────────────────────────┘
```

The summary is stored as a `user`/`assistant` **pair** (marked internally with a
`_summary` flag) because LLMs expect alternating roles — a lone summary would be
mistaken for a real question. On the next compression, that previous summary is
rolled into the new one so context accumulates instead of being lost.

---

## Provider Abstraction

The rest of the codebase never knows which LLM is active. `llm.py` exposes just four
public functions and dispatches to the right backend through a lookup table. Adding
a provider is a localized change.

```
        chat()   chat_stream()   check_provider()   get_provider_name()
          │            │                │                    │
          └────────────┴───────┬────────┴────────────────────┘
                               ▼
                   ┌───────────────────────┐
                   │   _PROVIDERS table    │      config["provider"]
                   │  { "ollama": {...},   │  ◄── selects the row
                   │    "gemini": {...},   │
                   │    "groq":   {...} }  │
                   └───────────┬───────────┘
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
        ┌──────────┐    ┌──────────┐     ┌────────────┐
        │  Ollama  │    │  Gemini  │     │   Groq     │
        │  local   │    │  Google  │     │ OpenAI-    │
        │ /api/chat│    │ generate │     │ compatible │
        │  NDJSON  │    │ Content  │     │   SSE      │
        └──────────┘    └──────────┘     └────────────┘
```

Each provider implements three private functions — `_chat`, `_stream`, `_check` —
and each normalizes SOMETHING's standard OpenAI-style message format to whatever the
API expects (Gemini, for example, uses `systemInstruction`, calls the assistant role
`"model"`, and wraps text in `parts` arrays).

---

## Background Services

Both the break timer and the quote feed run as **daemon threads** so they can tick
while the main thread sits blocked on `input()`. Daemon threads are killed
automatically when the program exits — no cleanup, no orphaned processes.

```
   MAIN THREAD                 TIMER THREAD              QUOTES THREAD
   (chat REPL)                 (daemon)                  (daemon)
   ───────────                 ────────────              ─────────────
   blocked on input()          sleep(interval)           sleep(interval)
        │                           │                         │
   you type a message              wake                      wake
        │                           │                         │
   stream LLM reply           notify("Break!")          notify(random quote)
        │                           │                         │
       ...                     next_run += interval      next_run += interval
        │                           │                         │
        ▼                           ▼                         ▼
   (loops)                     (loops)                   (loops)
```

Both loops use **absolute scheduling** (`next_run += interval`) rather than naive
`sleep(interval)` so that time spent sending a notification doesn't accumulate into
drift over a long day. Notifications go through `notifier.py`, which shells out to
`notify-send` and falls back to a colored terminal line if it isn't installed
(macOS, headless servers, minimal Linux).

The `notify` function is **injected** into both services rather than imported inside
them — so you could route notifications to Slack or email by passing a different
function with the same signature, changing nothing else.

---

## Chat Commands

Anything not starting with `/` is sent to the LLM as a chat message. Slash commands
are handled locally:

| Command | Description |
|---------|-------------|
| `/help` | Show the command list |
| `/timer` | Show how long you've been working |
| `/break` | Reset the work timer and take a break |
| `/quote [topic]` | Get a motivational quote (optionally about a topic) |
| `/coach [topic]` | Get productivity advice personalized from your profile |
| `/profile` | Show what SOMETHING has learned about you |
| `/forget` | Wipe your profile and start fresh |
| `/quit` (or `/exit`) | Save profile + session summary, then exit |

> **Auto name detection:** on your first message, phrases like *"my name is Tarun"*,
> *"I'm Tarun"*, or *"call me Tarun"* are picked up automatically and saved to your
> profile.

---

## Configuration

All settings live in `config.yaml`. It's created with sensible defaults on first run,
and any keys you omit are back-filled from the defaults (via a recursive merge), so
the app never crashes on a missing key.

```yaml
app_name: SOMETHING
provider: groq            # gemini | groq | ollama  ("" = ask on startup)

ollama:
  host: http://localhost:11434
  model: qwen3:latest
gemini:
  api_key: ''
  model: gemini-2.0-flash
groq:
  api_key: ''             # ← put your key here (see Security Note below)
  model: llama-3.3-70b-versatile

timer:
  break_interval_minutes: 45   # how often to remind
  break_duration_minutes: 5    # suggested break length (shown in the popup)
  enabled: true

quotes:
  interval_minutes: 30
  enabled: true

memory:
  profile_path: data/user_profile.json   # Tier 1
  sessions_path: data/sessions.json      # Tier 2
  max_sessions: 20            # how many past sessions to keep on disk
  compress_threshold: 20      # Tier 3: compress after this many messages
  keep_recent: 10             # messages kept verbatim after compression
  auto_learn: true            # extract traits from conversations automatically

notifications:
  urgency: normal             # low | normal | critical
  expire_time_ms: 10000       # how long a notification stays on screen (ms)

user:
  name: ''                    # pre-set your name so the assistant knows you
```

---

## Project Layout

```
something/
├── main.py                 # Entry point: startup orchestration + banner + provider menu
├── config.yaml             # User settings (auto-created with defaults)
├── requirements.txt        # pyyaml, requests
├── data/                   # Auto-created; holds persistent memory
│   ├── user_profile.json   #   Tier 1: long-term profile
│   └── sessions.json       #   Tier 2: session summaries
└── something/
    ├── cli.py              # Interactive REPL, slash commands, memory wiring
    ├── llm.py              # Multi-provider client (Ollama / Gemini / Groq)
    ├── memory.py           # 3-tier memory: profile, sessions, compression
    ├── prompts.py          # Dynamic system-prompt builder (profile-aware)
    ├── coach.py            # /coach — personalized productivity advice
    ├── quotes.py           # Quote bank + periodic notifications + LLM quotes
    ├── timer.py            # Background break-reminder thread
    ├── notifier.py         # Desktop notifications via notify-send (with fallback)
    ├── config.py           # YAML load/save + defaults + deep-merge
    └── colors.py           # ANSI color constants
```

---

## Extending SOMETHING

**Add a new LLM provider** (e.g. OpenAI):

1. Write `_openai_chat`, `_openai_stream`, `_openai_check` in `llm.py`.
2. Register them in the `_PROVIDERS` dispatch table.
3. Add an `openai` section to `DEFAULT_CONFIG` in `config.py`.
4. Add an entry to `PROVIDER_OPTIONS` in `main.py` for the startup menu.

The rest of the app works unchanged, because everything goes through the four public
functions in `llm.py`.

**Change the notification channel** (e.g. Slack): write a function with the signature
`notify(title, body, urgency, expire_ms)` and pass it as `notify_fn` when constructing
`WorkTimer` and `QuoteService` in `main.py`.

---

## Security Note

⚠️ **`config.yaml` stores API keys in plaintext and is tracked in git.** Before
sharing this repository or making it public:

- Remove any real API keys from `config.yaml` and rotate them if they were committed.
- Consider adding `config.yaml` to `.gitignore` and committing a `config.example.yaml`
  template with empty key fields instead.

The `data/` directory contains your personal profile and conversation summaries — keep
it out of version control as well.

---

*Built as a compact, readable example of a memory-backed, multi-provider terminal AI assistant.*
