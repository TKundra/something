# Lesson 11 — The Entry Point

## Goal

Write `main.py`: the front door. It loads config, shows a banner, lets you pick a provider,
checks the connection, starts the background threads, and launches the chat. Then you run
the whole app for real.

You'll learn: **application bootstrapping**, **startup orchestration**, and Python's
`if __name__ == "__main__"` idiom.

## Concepts

### Orchestration

`main.py` doesn't implement features — it *sequences* them. Bootstrapping means doing setup
steps in the right order, each depending on the last:

```
load config → show banner → pick provider → check connection → start threads → run chat
```

If any early step fails (e.g. the provider is unreachable), we want to fail *fast* with a
clear message, not crash halfway through a conversation.

### `if __name__ == "__main__"`

When you run `python3 main.py`, Python sets that file's `__name__` to `"__main__"`. When a
file is *imported* instead, `__name__` is the module name. Guarding the startup call with
`if __name__ == "__main__": main()` means the app runs when executed directly but not
merely when imported (useful for testing).

### The import path trick

`sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` adds the project root to
Python's module search path, so `from something.xxx import ...` works no matter what
directory you launch from.

## Build it

Create `main.py` in your project root (not inside `something/`).

### Step 1 — Imports and the provider menu data

```python
"""
SOMETHING — Personal AI Productivity Assistant. Entry point.

Loads config → shows banner → picks provider → checks connection →
starts background threads → launches the chat CLI.
"""

import sys
import os

# Make `from something.xxx import ...` work regardless of launch directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from something.config import load_config, save_config
from something.llm import check_provider, get_provider_name
from something.notifier import notify
from something.timer import WorkTimer
from something.quotes import QuoteService
from something.cli import run_cli
from something.colors import BLUE, BOLD, CYAN, DIM, GREEN, RESET, YELLOW, RED

# (config_key, display_name, description). Add a provider here AND in llm.py's
# _PROVIDERS dict to support it — the menu is driven by this list.
PROVIDER_OPTIONS = [
    ("gemini", "Gemini", "Google Gemini API (fast, free tier available)"),
    ("groq", "Groq", "Groq API (very fast cloud inference, free tier available)"),
    ("ollama", "Ollama", "Local LLM via Ollama (requires GPU for good speed)"),
]
```

### Step 2 — The provider selection menu

```python
def select_provider(config: dict) -> dict:
    """Show a numbered menu, capture the choice, prompt for an API key if needed."""
    print(f"\n{BOLD}Choose your LLM provider:{RESET}\n")

    for i, (key, name, desc) in enumerate(PROVIDER_OPTIONS, 1):
        marker = ""
        if key == "ollama":
            marker = f" {DIM}(local){RESET}"
        elif config[key].get("api_key"):
            marker = f" {GREEN}(key configured){RESET}"
        print(f"  {CYAN}{i}{RESET}) {BOLD}{name}{RESET}{marker}")
        print(f"     {DIM}{desc}{RESET}")
    print()

    # Keep asking until we get a valid 1–3
    while True:
        try:
            choice = input(f"{GREEN}Enter choice (1-3): {RESET}").strip()
            idx = int(choice) - 1
            if 0 <= idx < len(PROVIDER_OPTIONS):
                break
        except (ValueError, EOFError):
            pass
        print(f"{YELLOW}Please enter 1, 2, or 3.{RESET}")

    provider_key, provider_name, _ = PROVIDER_OPTIONS[idx]
    config["provider"] = provider_key

    # Cloud providers need an API key; Ollama doesn't
    if provider_key in ("gemini", "groq") and not config[provider_key].get("api_key"):
        print(f"\n{BOLD}{provider_name} requires an API key.{RESET}")
        if provider_key == "gemini":
            print(f"{DIM}Get one at: https://aistudio.google.com/apikey{RESET}")
        else:
            print(f"{DIM}Get one at: https://console.groq.com/keys{RESET}")
        while True:
            api_key = input(f"{GREEN}Enter your {provider_name} API key: {RESET}").strip()
            if api_key:
                config[provider_key]["api_key"] = api_key
                break
            print(f"{YELLOW}API key cannot be empty.{RESET}")

    # Offer to persist the choice
    save = input(f"\n{GREEN}Save as default provider? (y/n): {RESET}").strip().lower()
    if save in ("y", "yes"):
        save_config(config, "config.yaml")
        print(f"{DIM}Saved to config.yaml{RESET}")

    return config
```

The two `while True` loops are **input validation** — they keep asking until the answer is
valid (a number 1–3, or a non-empty key). `enumerate(PROVIDER_OPTIONS, 1)` numbers the menu
starting at 1.

### Step 3 — `main()`, the orchestrator

```python
def main():
    """Application entry point. Orchestrates startup."""
    config = load_config("config.yaml")
    os.makedirs("data", exist_ok=True)  # for user_profile.json + sessions.json

    # ── ASCII banner ──
    print(f"""
{CYAN}  ███████╗ ██████╗ ███╗   ███╗███████╗████████╗██╗  ██╗██╗███╗   ██╗ ██████╗
  ██╔════╝██╔═══██╗████╗ ████║██╔════╝╚══██╔══╝██║  ██║██║████╗  ██║██╔════╝
  ███████╗██║   ██║██╔████╔██║█████╗     ██║   ███████║██║██╔██╗ ██║██║  ███╗
  ╚════██║██║   ██║██║╚██╔╝██║██╔══╝     ██║   ██╔══██║██║██║╚██╗██║██║   ██║
  ███████║╚██████╔╝██║ ╚═╝ ██║███████╗   ██║   ██║  ██║██║██║ ╚████║╚██████╔╝
  ╚══════╝ ╚═════╝ ╚═╝     ╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝╚═╝╚═╝  ╚═══╝ ╚═════╝{RESET}
{DIM}  Your Personal AI Productivity Assistant{RESET}
{DIM}  ─────────────────────────────────────────────────────────────{RESET}""")

    # ── Provider selection ──
    if not config["provider"]:
        config = select_provider(config)              # first launch — force a choice
    else:
        print(f"\n  {DIM}Provider: {get_provider_name(config)}{RESET}")
        switch = input(f"  {DIM}Press Enter to continue or 's' to switch provider: {RESET}").strip().lower()
        if switch == "s":
            config = select_provider(config)

    # ── Connectivity check (fail fast) ──
    print(f"\n{DIM}Checking connection to {get_provider_name(config)}...{RESET}", end=" ", flush=True)
    if not check_provider(config):
        provider = config["provider"]
        print(f"{RED}FAILED{RESET}")
        if provider == "ollama":
            print(f"{RED}Ollama is not running!{RESET}")
            print(f"Start it with: {BOLD}ollama serve{RESET}")
        elif provider == "gemini":
            print(f"{RED}Could not connect to Gemini API.{RESET}\nCheck your API key in config.yaml")
        elif provider == "groq":
            print(f"{RED}Could not connect to Groq API.{RESET}\nCheck your API key in config.yaml")
        sys.exit(1)
    print(f"{GREEN}OK{RESET}")

    # ── Start background services (daemon threads) ──
    # notify is INJECTED, not imported inside the services — so they stay swappable
    timer = WorkTimer(config, notify)
    quotes = QuoteService(config, notify)
    if config["timer"]["enabled"]:
        timer.start()
    if config["quotes"]["enabled"]:
        quotes.start()

    # ── Launch the chat (blocks until /quit or Ctrl+C) ──
    try:
        run_cli(config, timer, quotes)
    except KeyboardInterrupt:
        print(f"\n{BLUE}Goodbye! Keep being productive!{RESET}\n")
        sys.exit(0)


if __name__ == "__main__":
    main()
```

The flow is exactly the sequence from Concepts. Notice:

- **Fail fast**: `check_provider` runs *before* any threads start. If it fails,
  `sys.exit(1)` stops with a specific, actionable message.
- **Injection at the seams**: `WorkTimer(config, notify)` and `QuoteService(config, notify)`
  — the whole chain of dependency injection you set up in Lessons 04–06 comes together in
  these two lines.
- **`KeyboardInterrupt`**: catches Ctrl+C so quitting is graceful, not a stack trace.

## Checkpoint — run the whole app!

```bash
python3 main.py
```

You should see the banner, then either a provider menu (first run) or a "Press Enter to
continue" prompt. Pick a provider, let the connection check pass, and you'll land in the
chat:

```
you> my name is Tarun
something> Nice to meet you, Tarun! ...
you> /profile
you> /timer
you> /quote focus
you> /quit
```

Things to verify:

- The reply **streams** in live (Lesson 10).
- After `/quit`, check that `data/user_profile.json` now has your name, and
  `data/sessions.json` has a summary (Tier 1 + Tier 2 persistence).
- Chat for 20+ messages and watch for `(compressing conversation memory...)` (Tier 3).
- Chat 5 exchanges, `/quit`, relaunch, and `/profile` — it may have learned something
  (Tier 1 background extraction).

If the connection check fails, re-read the error — it tells you exactly what to fix (API
key or `ollama serve`).

## Recap & Next

You wrote the orchestrator that boots the whole system in order, fails fast on a bad
connection, injects `notify` into the background services, and hands control to the REPL.
**You've built the entire application.** 🎉

Next: **[Lesson 12 — Run & extend](12-running-and-extending.md)**, where we review what you
built, cover debugging, and add a fourth LLM provider to prove the abstractions hold.
