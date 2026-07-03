"""
SOMETHING - Personal AI Productivity Assistant

This is the entry point for the entire application.
It handles:
  1. Loading configuration from config.yaml
  2. Showing the ASCII art banner
  3. Letting the user pick an LLM provider (Gemini / Groq / Ollama)
  4. Verifying the provider is reachable
  5. Starting background services (break timer, motivational quotes)
  6. Launching the interactive chat CLI
"""

import sys
import os

from something.config import load_config, save_config
from something.colors import (
    CYAN,
    DIM,
    RESET,
    BOLD,
    GREEN,
    YELLOW,
    RED,
    BLUE
)
from something.llm import get_provider_name, check_provider
from something.quotes import QuoteService
from something.cli import run_cli
from something.timer import WorkTimer
from something.notifier import notify

# Add the project root to Python's module search path so that
# `from something.xxx import ...` works regardless of where
# the user runs the script from (e.g. `python3 main.py` vs
# `python3 /home/user/Desktop/SOMETHING/main.py`)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Each tuple: (config_key, display_name, description)
# This list drives the provider selection menu — add a new provider
# here and in llm.py's _PROVIDERS dict to support it.
PROVIDER_OPTIONS = [
    ("gemini", "Gemini", "Google Gemini API (fast, free tier available)"),
    ("groq", "Groq", "Groq API (very fast cloud inference, free tier available)"),
    ("ollama", "Ollama", "Local LLM via Ollama (requires GPU for good speed)"),
]

def select_provider(config: dict) -> dict:
    """Show an interactive numbered menu and let the user pick a provider.

    Flow:
      1. Display all providers with status indicators (key configured / local)
      2. User enters 1, 2, or 3
      3. If the chosen provider needs an API key and none is saved, prompt for it
      4. Optionally save the choice to config.yaml for next time

    Returns the updated config dict with provider and api_key set.
    """
    print(f"\n{BOLD}Choose your LLM provider:{RESET}\n")

    for i, (key, name, desc) in enumerate(PROVIDER_OPTIONS, 1):
        # Show helpful status next to each option
        marker = ""
        if key == "ollama":
            marker = f" {DIM}(local){RESET}"
        elif config[key].get("api_key"):
            # Let the user know they already have a key saved
            marker = f" {GREEN}(key configured){RESET}"
        print(f"  {CYAN}{i}{RESET}) {BOLD}{name}{RESET}{marker}")
        print(f"     {DIM}{desc}{RESET}")
    print()

    # Input loop — keeps asking until we get a valid 1-3
    while True:
        try:
            choice = input(f"{GREEN}Enter choice (1-3): {RESET}").strip()
            idx = int(choice) - 1
            if 0 <= idx < len(PROVIDER_OPTIONS): # equivalent to: idx >= 0 and idx < len(PROVIDER_OPTIONS):
                break
        except (ValueError, EOFError):
            pass
        print(f"{YELLOW}Please enter 1, 2, or 3.{RESET}")

    provider_key, provider_name, _ = PROVIDER_OPTIONS[idx]
    config["provider"] = provider_key

    # Cloud providers (gemini, groq) need API keys. Ollama doesn't.
    if provider_key in ("gemini", "groq") and not config[provider_key].get("api_key"):
        print(f"\n{BOLD}{provider_name} requires an API key.{RESET}")

        # Keep asking until they give a non-empty key
        while True:
            api_key = input(f"{GREEN}Enter your {provider_name} API key: {RESET}").strip()
            if api_key:
                config[provider_key]["api_key"] = api_key
                break
            print(f"{YELLOW}API key cannot be empty.{RESET}")

    # Offer to persist the choice so they don't have to pick every time
    save = input(f"\n{GREEN}Save as default provider? (y/n): {RESET}").strip().lower()
    if save in ("y", "yes"):
        save_config(config, "config.yaml")
        print(f"{DIM}Saved to config.yaml{RESET}")

    return config

def main():
    """Application entry point. Orchestrates startup in this order:

    1. Load config
    2. Show banner
    3. Pick provider
    4. Check connection
    5. Start background threads
    6. Run CLI
    """

    # Load settings (creates config.yaml with defaults if it doesn't exist)
    config = load_config("config.yaml")

    # data/ stores user_profile.json and sessions.json (auto-created)
    os.makedirs("data", exist_ok=True)

    # ── ASCII art banner (rendered in cyan) ──────────────────────────
    print(f"""
{CYAN}  ███████╗ ██████╗ ███╗   ███╗███████╗████████╗██╗  ██╗██╗███╗   ██╗ ██████╗
  ██╔════╝██╔═══██╗████╗ ████║██╔════╝╚══██╔══╝██║  ██║██║████╗  ██║██╔════╝
  ███████╗██║   ██║██╔████╔██║█████╗     ██║   ███████║██║██╔██╗ ██║██║  ███╗
  ╚════██║██║   ██║██║╚██╔╝██║██╔══╝     ██║   ██╔══██║██║██║╚██╗██║██║   ██║
  ███████║╚██████╔╝██║ ╚═╝ ██║███████╗   ██║   ██║  ██║██║██║ ╚████║╚██████╔╝
  ╚══════╝ ╚═════╝ ╚═╝     ╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝╚═╝╚═╝  ╚═══╝ ╚═════╝{RESET}
{DIM}  Your Personal AI Productivity Assistant{RESET}
{DIM}  ─────────────────────────────────────────────────────────────{RESET}""")

    # ── Provider selection ───────────────────────────────────────────
    if not config["provider"]:
        # First launch — no provider saved, force selection
        config = select_provider(config)
    else:
        # Provider already saved — show it and offer to switch
        print(f"\n  {DIM}Provider: {get_provider_name(config)}{RESET}")
        switch = input(f"  {DIM}Press Enter to continue or 's' to switch provider: {RESET}").strip().lower()
        if switch == "s":
            config = select_provider(config)

    # ── Connectivity check ───────────────────────────────────────────
    # Ping the provider before entering the chat — fail fast with a
    # clear error message instead of crashing mid-conversation.
    print(f"\n{DIM}Checking connection to {get_provider_name(config)}...{RESET}", end=" ", flush=True)
    if not check_provider(config):
        provider = config["provider"]
        print(f"{RED}FAILED{RESET}")
        if provider == "ollama":
            print(f"{RED}Ollama is not running!{RESET}")
            print(f"Start it with: {BOLD}ollama serve{RESET}")
        elif provider == "gemini":
            print(f"{RED}Could not connect to Gemini API.{RESET}")
            print(f"Check your API key in config.yaml")
        elif provider == "groq":
            print(f"{RED}Could not connect to Groq API.{RESET}")
            print(f"Check your API key in config.yaml")
        sys.exit(1)
    print(f"{GREEN}OK{RESET}")

    # ── Start background services ────────────────────────────────────
    # Both run as daemon threads — they auto-terminate when main exits.
    # The notify function is injected (not imported inside) so the timer
    # and quotes don't depend on any specific notification method.
    timer = WorkTimer(config, notify_fn=notify)
    quotes = QuoteService(config, notify_fn=notify)

    if config["timer"]["enabled"]:
        timer.start()
    if config["quotes"]["enabled"]:
        quotes.start()

    # ── Launch the interactive chat ──────────────────────────────────
    # run_cli blocks here until the user types /quit or presses Ctrl+C
    try:
        run_cli(config, timer, quotes)
    except KeyboardInterrupt:
        print(f"\n{BLUE}Goodbye! Keep being productive!{RESET}\n")
        sys.exit(0)

if __name__ == "__main__":
    main()