# Lesson 10 — The Chat Loop

## Goal

Write `something/cli.py`: the interactive terminal chat — the REPL that reads your input,
streams the AI's reply, handles slash commands, and wires all three memory tiers together.

You'll learn: the **REPL pattern**, **streaming output** to the terminal, **command
routing**, and how to orchestrate every module you've built.

This is the integration lesson. Everything you wrote finally connects here.

## Concepts

### The REPL

REPL = **R**ead, **E**val, **P**rint, **L**oop. Read the user's input, decide what to do,
print a result, repeat forever until they quit. Our loop reads a line, and either routes it
to a slash-command handler or sends it to the LLM.

### Streaming to the terminal

Instead of `print(full_reply)` after waiting, we loop over `chat_stream(...)` and print
each chunk the instant it arrives with `print(chunk, end="", flush=True)`. `end=""` avoids
a newline between chunks; `flush=True` forces the text out immediately instead of buffering.
The effect: text appears live, like the AI is typing.

### The post-exchange pipeline

After each exchange (one user message + one AI reply) we run three checks:

1. **Name detection** (first exchange only) — grab the user's name from "my name is …".
2. **Compression** (Tier 3) — if the context got long, compress it.
3. **Trait extraction** (Tier 1) — every 5th exchange, learn about the user in a
   background thread.

## Build it

Open `something/cli.py`. Start with imports — this module pulls in nearly everything:

```python
"""
Interactive terminal chat interface — the REPL, streaming, slash commands,
and the wiring for all 3 memory tiers.
"""

import threading

from something.llm import chat, chat_stream, get_provider_name
from something.memory import (
    load_profile, save_profile, extract_traits,
    load_sessions, save_session, generate_session_summary,
    build_session_context, compress_messages, should_compress,
)
from something.prompts import build_system_prompt
from something.coach import get_coaching_advice
from something.colors import BLUE, BOLD, CYAN, DIM, GREEN, RESET, YELLOW
from something.config import APP_NAME
```

### Step 1 — Help text and the welcome banner

```python
HELP_TEXT = f"""
{BOLD}Available Commands:{RESET}
  {CYAN}/help{RESET}            Show this help message
  {CYAN}/timer{RESET}           Show how long you've been working
  {CYAN}/break{RESET}           Reset work timer and take a break
  {CYAN}/quote [topic]{RESET}   Get a motivational quote (optional topic)
  {CYAN}/coach [topic]{RESET}   Get personalized productivity advice
  {CYAN}/profile{RESET}         Show what I've learned about you
  {CYAN}/memory{RESET}          Show memory stats
  {CYAN}/forget{RESET}          Clear your profile data
  {CYAN}/quit{RESET}            Save and exit
"""


def print_welcome(profile: dict, timer, config: dict, sessions: list) -> None:
    """Print the greeting after the banner: name, provider, session count, status."""
    name = profile.get("name", "")
    if name:
        print(f"  Welcome back, {BOLD}{name}{RESET}!")
    else:
        print(f"  Welcome! I'm {APP_NAME}. Let's get to know each other.")
    print(f"  {DIM}Provider: {get_provider_name(config)}{RESET}")
    if sessions:
        print(f"  {DIM}Loaded {len(sessions)} past session(s) into memory{RESET}")
    print(f"  {DIM}Type /help for commands, /quit to exit{RESET}")
    if timer:
        print(f"  {DIM}Break reminders are active{RESET}")
    print(f"{'=' * 50}\n")
```

### Step 2 — The command router

Slash commands are parsed here. It returns `True` only for `/quit` (the signal to exit the
loop).

```python
def handle_command(cmd, config, timer, quotes, profile, messages, sessions, exchange_count) -> bool:
    """Process a slash command. Returns True if the user wants to exit."""
    parts = cmd.strip().split(maxsplit=1)   # "/quote focus" → ["/quote", "focus"]
    command = parts[0].lower()
    args = parts[1] if len(parts) > 1 else ""

    if command in ("/quit", "/exit"):
        _save_and_exit(messages, profile, config, exchange_count)
        return True

    elif command == "/help":
        print(HELP_TEXT)

    elif command == "/timer":
        elapsed = timer.get_elapsed_minutes()
        print(f"{CYAN}You've been working for {BOLD}{elapsed} minutes{RESET}{CYAN}.{RESET}")

    elif command == "/break":
        timer.reset()
        print(f"{CYAN}Timer reset! Enjoy your break. You deserve it.{RESET}")

    elif command == "/quote":
        print(f"{DIM}Generating quote...{RESET}")
        try:
            quote = quotes.generate_quote(args)
            print(f"\n{YELLOW}  \"{quote}\"{RESET}\n")
        except Exception:
            import random
            from something.quotes import BUILTIN_QUOTES
            print(f"\n{YELLOW}  \"{random.choice(BUILTIN_QUOTES)}\"{RESET}\n")

    elif command == "/coach":
        print(f"{DIM}Thinking about your productivity...{RESET}")
        try:
            advice = get_coaching_advice(profile, args, config)
            print(f"\n{CYAN}{advice}{RESET}\n")
        except Exception as e:
            print(f"{YELLOW}Could not generate advice: {e}{RESET}")

    elif command == "/profile":
        if not any(profile.get(k) for k in ["traits", "interests", "goals", "habits", "preferences", "notes"]):
            print(f"{DIM}I haven't learned much about you yet. Keep chatting!{RESET}")
        else:
            print(f"\n{BOLD}What I know about you:{RESET}")
            print(f"  {CYAN}Name:{RESET} {profile.get('name', 'Unknown')}")
            for key in ["traits", "interests", "goals", "habits", "notes"]:
                items = profile.get(key, [])
                if items:
                    print(f"  {CYAN}{key.capitalize()}:{RESET} {', '.join(items)}")
            prefs = profile.get("preferences", {})
            if prefs:
                print(f"  {CYAN}Preferences:{RESET} {', '.join(f'{k}: {v}' for k, v in prefs.items())}")
            print()

    elif command == "/memory":
        _show_memory_stats(messages, sessions, profile, config)

    elif command == "/forget":
        profile.clear()
        profile.update({
            "name": "", "traits": [], "preferences": {}, "habits": [],
            "interests": [], "goals": [], "notes": [], "updated_at": "",
        })
        save_profile(profile, config["memory"]["profile_path"])
        print(f"{CYAN}Profile cleared. Starting fresh!{RESET}")

    else:
        print(f"{DIM}Unknown command: {command}. Type /help for available commands.{RESET}")

    return False
```

It's a long `if/elif` chain, but each branch is small and does one thing. `split(maxsplit=1)`
splits the command from its optional argument (so `/coach focus on mornings` gives
`command="/coach"`, `args="focus on mornings"`).

### Step 3 — The helper functions

```python
def _show_memory_stats(messages, sessions, profile, config) -> None:
    """Show a breakdown of all 3 memory tiers (the /memory command)."""
    system_count = sum(1 for m in messages if m["role"] == "system")
    summary_count = sum(1 for m in messages if m.get("_summary"))
    convo_count = len(messages) - system_count - summary_count

    print(f"\n{BOLD}Memory Stats:{RESET}")
    print(f"  {CYAN}Tier 1 (Long-term):{RESET} User profile — {_profile_item_count(profile)} learned facts")
    print(f"  {CYAN}Tier 2 (Mid-term):{RESET} {len(sessions)} saved session summaries")
    print(f"  {CYAN}Tier 3 (Short-term):{RESET} {convo_count} messages in context")
    if summary_count:
        print(f"  {DIM}({summary_count // 2} compression(s) applied this session){RESET}")
    compress_at = config["memory"].get("compress_threshold", 20)
    print(f"  {DIM}Compression triggers at {compress_at} messages{RESET}\n")


def _profile_item_count(profile: dict) -> int:
    """Count total learned facts across all profile fields."""
    count = 0
    for key in ["traits", "habits", "interests", "goals", "notes"]:
        count += len(profile.get(key, []))
    count += len(profile.get("preferences", {}))
    return count


def _save_and_exit(messages, profile, config, exchange_count) -> None:
    """Save profile (Tier 1) and, if we chatted, a session summary (Tier 2)."""
    save_profile(profile, config["memory"]["profile_path"])

    if exchange_count >= 1:
        print(f"{DIM}Saving session memory...{RESET}", end=" ", flush=True)
        try:
            summary = generate_session_summary(messages, chat, config)
            save_session(
                summary, exchange_count,
                config["memory"].get("sessions_path", "data/sessions.json"),
                config["memory"].get("max_sessions", 20),
            )
            print(f"{DIM}done{RESET}")
        except Exception:
            print(f"{DIM}skipped (LLM unavailable){RESET}")

    print(f"\n{BLUE}Goodbye! Keep being productive!{RESET}\n")


def _background_learn(recent_messages, profile, config):
    """Run trait extraction in a background thread (non-blocking, best-effort)."""
    try:
        extract_traits(recent_messages, profile, chat, config)
        save_profile(profile, config["memory"]["profile_path"])
    except Exception:
        pass  # never crash the app over a failed extraction
```

`_save_and_exit` skips the session summary if `exchange_count == 0` — no point summarizing
a session where you opened the app and immediately quit. `_background_learn` is what the
Tier 1 background thread will run; note it passes `chat` as the `llm_fn` we designed for.

### Step 4 — The main loop

This is the trunk that ties every branch together.

```python
def run_cli(config: dict, timer, quotes) -> None:
    """Main chat loop. Called by main.py after background services start."""
    # ── Load persistent state (Tier 1 + Tier 2) ──
    profile = load_profile(config["memory"]["profile_path"])
    sessions = load_sessions(config["memory"].get("sessions_path", "data/sessions.json"))

    # Seed the name from config if set and not already known
    if config["user"]["name"] and not profile.get("name"):
        profile["name"] = config["user"]["name"]

    print_welcome(profile, timer, config, sessions)

    # ── Build the initial message list ──
    messages = [{"role": "system", "content": build_system_prompt(profile, mode="chat")}]

    # Tier 2: inject recent session summaries as a second system message
    session_context = build_session_context(sessions, max_sessions=5)
    if session_context:
        messages.append({"role": "system", "content": session_context})

    exchange_count = 0
    compress_threshold = config["memory"].get("compress_threshold", 20)
    keep_recent = config["memory"].get("keep_recent", 10)

    # ── REPL ──
    while True:
        try:
            user_input = input(f"{GREEN}you>{RESET} ").strip()
        except EOFError:
            break  # Ctrl+D or piped input ended

        if not user_input:
            continue

        # Slash command?
        if user_input.startswith("/"):
            if handle_command(user_input, config, timer, quotes, profile, messages, sessions, exchange_count):
                break
            continue

        # Regular message → stream the reply
        messages.append({"role": "user", "content": user_input})
        print(f"{BLUE}something>{RESET} ", end="", flush=True)
        response = ""
        try:
            # Strip the internal _summary flag before sending — the LLM never sees it
            clean_messages = [{k: v for k, v in m.items() if k != "_summary"} for m in messages]
            for chunk in chat_stream(clean_messages, config):
                print(chunk, end="", flush=True)
                response += chunk
            print()
        except Exception as e:
            provider = config["provider"]
            print(f"\n{YELLOW}Error communicating with {provider}: {e}{RESET}")
            if provider == "ollama":
                print(f"{DIM}Make sure Ollama is running: ollama serve{RESET}")
            else:
                print(f"{DIM}Check your API key in config.yaml{RESET}")
            messages.pop()  # remove the user message that failed
            continue

        messages.append({"role": "assistant", "content": response})
        exchange_count += 1

        # ── Post-exchange pipeline ──

        # 1. Name detection (first exchange only, if unknown)
        if not profile.get("name") and exchange_count == 1:
            lower = user_input.lower()
            for prefix in ["my name is ", "i'm ", "i am ", "call me "]:
                if prefix in lower:
                    idx = lower.index(prefix) + len(prefix)
                    name = user_input[idx:].split()[0].strip(".,!?")
                    if name:
                        profile["name"] = name.capitalize()
                        save_profile(profile, config["memory"]["profile_path"])
                        messages[0] = {"role": "system", "content": build_system_prompt(profile)}
                    break

        # 2. Tier 3: compress if the context is getting long
        if should_compress(messages, threshold=compress_threshold):
            print(f"{DIM}(compressing conversation memory...){RESET}")
            messages = compress_messages(messages, chat, config, keep_recent=keep_recent)

        # 3. Tier 1: extract traits every 5 exchanges (background thread)
        if exchange_count % 5 == 0 and config["memory"]["auto_learn"]:
            threading.Thread(
                target=_background_learn,
                args=(messages[-10:], profile, config),
                daemon=True,
            ).start()
            messages[0] = {"role": "system", "content": build_system_prompt(profile)}

    # ── Final save on exit (also covers Ctrl+D, which breaks the loop) ──
    _save_and_exit(messages, profile, config, exchange_count)
```

Study a few things:

- **`clean_messages`** strips the `_summary` flag with a dict comprehension before every
  send. Our internal bookkeeping never leaks to the API.
- **Error recovery**: if the LLM call fails, we print a helpful message and `messages.pop()`
  to remove the user turn that got no reply — so the history stays consistent.
- **`messages[0] = ...`** rebuilds the system prompt in place after learning a name or new
  traits, so the *next* turn reflects what we just learned.
- **The background thread** gets `messages[-10:]` (a copy of the last 10) so it can analyze
  recent chat without blocking your typing.

## Checkpoint

We can't run the full REPL until `main.py` exists (next lesson), but we can smoke-test the
command router in isolation with a fake timer:

```bash
python3 -c "
from something.config import load_config
from something.cli import handle_command
cfg = load_config('config.yaml')

class FakeTimer:
    def get_elapsed_minutes(self): return 42
    def reset(self): pass

profile = {'name': 'Tarun', 'interests': ['Python']}
msgs = [{'role':'system','content':'x'}]
print('exit?', handle_command('/timer', cfg, FakeTimer(), None, profile, msgs, [], 0))
handle_command('/help', cfg, FakeTimer(), None, profile, msgs, [], 0)
handle_command('/profile', cfg, FakeTimer(), None, profile, msgs, [], 0)
handle_command('/memory', cfg, FakeTimer(), None, profile, msgs, [], 0)
"
```

You should see the timer report 42 minutes, the help text, your profile, and memory stats
— all without a live LLM. `exit?` should be `False`.

## Recap & Next

You built the REPL that integrates every module: streaming chat, a full slash-command
router, and the post-exchange pipeline that drives all three memory tiers. The app is
almost alive — it just needs a front door.

Next: **[Lesson 11 — The entry point](11-main.md)**, where `main.py` bootstraps everything
and you finally run the whole thing.
