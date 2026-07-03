"""
Interactive terminal chat interface.

This is the main user-facing module. It handles:
  - The REPL (read-eval-print loop) where the user types messages
  - Streaming LLM responses to the terminal in real-time
  - Slash commands (/help, /timer, /break, /quote, /coach, /profile, /memory, /forget, /quit)
  - Wiring together the 3-tier memory system:
      • Tier 1: Profile loaded on start, traits extracted every 5 exchanges
      • Tier 2: Session summaries loaded on start, saved on exit
      • Tier 3: Messages compressed when context gets too long
  - Auto-detecting the user's name from their first message
"""

import threading

from something.colors import (
    GREEN,
    RESET,
    BOLD,
    CYAN,
    DIM,
    BLUE,
    YELLOW,
)
from something.config import APP_NAME
from something.llm import get_provider_name, chat_stream, chat
from something.memory import (
    load_profile,
    load_sessions,
    build_session_context,
    save_profile,
    should_compress,
    compress_messages,
    generate_session_summary,
    save_session, extract_traits
)
from something.prompts import build_system_prompt
from something.coach import get_coach_advice

# ── Help text (shown by /help command) ───────────────────────────────────
HELP_TEXT = f"""
{BOLD}Available Commands:{RESET}
  {CYAN}/help{RESET}            Show this help message
  {CYAN}/timer{RESET}           Show how long you've been working
  {CYAN}/break{RESET}           Reset work timer and take a break
  {CYAN}/quote [topic]{RESET}   Get a motivational quote (optional topic)
  {CYAN}/coach [topic]{RESET}   Get personalized productivity advice
  {CYAN}/profile{RESET}         Show what I've learned about you
  {CYAN}/forget{RESET}          Clear your profile data
  {CYAN}/quit{RESET}            Save and exit
"""

def print_welcome(profile: dict, timer, config: dict, sessions: list) -> None:
    """Print the welcome message after the ASCII banner.
    Shows: user's name (if known), active provider, session count, and status.
    """
    name = profile.get("name", "")
    if name:
        print(f"  Welcome back, {BOLD}{name}{RESET}!")
    else:
        print(f"  Welcome! I'm {APP_NAME}. Let's get to know each other.")

    print(f"  {DIM}Provider: {get_provider_name(config)}{RESET}")

    if timer:
        print(f"  {DIM}Break reminders are active{RESET}")

    if sessions:
        print(f"  {DIM}Loaded {len(sessions)} past session(s) into memory{RESET}")

    print(f"  {DIM}Type /help for commands, /quit to exit{RESET}")
    print(f"{'=' * 50}\n")

def _save_and_exit(
        messages: list,
        profile: dict,
        config: dict,
        exchange_count: int
) -> None:
    """Save all state and print goodbye message. Called on /quit and /exit.

    Saves:
      1. User profile (Tier 1) — always saved
      2. Session summary (Tier 2) — only if there was at least 1 exchange
    """
    save_profile(profile, config["memory"]["profile_path"])

    # Generate session summary (Tier 2) if there was meaningful conversation
    if exchange_count >= 1:
        print(f"{DIM}Saving session memory...{RESET}", end=" ", flush=True)
        try:
            summary = generate_session_summary(messages, chat, config)
            save_session(
                summary,
                exchange_count,
                config["memory"].get("sessions_path", "data/sessions.json"),
                config["memory"].get("max_sessions", 20),
            )
            print(f"{DIM}done{RESET}")
        except Exception:
            # LLM may be unreachable at exit time — don't block the exit
            print(f"{DIM}skipped (LLM unavailable){RESET}")

    print(f"\n{BLUE}Goodbye! Keep being productive!{RESET}\n")

def handle_command(
        cmd: str,
        config: dict,
        timer,
        quotes,
        profile: dict,
        messages: list,
        exchange_count: int
) -> bool:
    """Process a slash command from the user.

    Args:
        cmd:             The raw command string (e.g. "/quote discipline")
        config:          Full app config
        timer:           WorkTimer instance (for /timer and /break)
        quotes:          QuoteService instance (for /quote)
        profile:         User profile dict (for /profile, /forget, /coach)
        messages:        Current message list (for /memory stats and /quit save)
        sessions:        Loaded session summaries (for /memory stats)
        exchange_count:  How many user-assistant exchanges happened this session

    Returns:
        True if the user wants to exit (/quit), False otherwise.
    """

    # Split command from arguments: "/quote discipline" → ("/quote", "discipline")
    parts = cmd.strip().split(maxsplit=1)
    command = parts[0].lower()
    args = parts[1] if len(parts) > 1 else ""

    if command in ("/quit", "/exit"):
        # Save profile + generate session summary, then exit
        _save_and_exit(messages, profile, config, exchange_count)
        return True

    elif command == "/help":
        print(HELP_TEXT)

    elif command == "/timer":
        # Show how long the user has been working since start/last reset
        elapsed = timer.get_elapsed_minutes()
        print(f"{CYAN}You've been working for {BOLD}{elapsed} minutes{RESET}{CYAN}.{RESET}")

    elif command == "/break":
        # Reset the elapsed time counter (notifications keep their own schedule)
        timer.reset()
        print(f"{CYAN}Timer reset! Enjoy your break. You deserve it.{RESET}")

    elif command == "/quote":
        # Try LLM-generated quote; fall back to static list if LLM fails
        print(f"{DIM}Generating quote...{RESET}")
        try:
            quote = quotes.generate_quote(args)
            print(f"\n{YELLOW}  \"{quote}\"{RESET}\n")
        except Exception:
            import random
            from something.quotes import BUILTIN_QUOTES
            print(f"\n{YELLOW}  \"{random.choice(BUILTIN_QUOTES)}\"{RESET}\n")

    elif command == "/coach":
        # Ask the LLM for productivity advice using the user's profile
        print(f"{DIM}Thinking about your productivity...{RESET}")
        try:
            advice = get_coach_advice(profile, args, config)
            print(f"\n{CYAN}{advice}{RESET}\n")
        except Exception as e:
            print(f"{YELLOW}Could not generate advice: {e}{RESET}")

    elif command == "/profile":
        # Display what the assistant has learned about the user
        if not any(profile.get(k) for k in ["traits", "interests", "goals", "habits", "preferences", "notes"]):
            print(f"{DIM}I haven't learned much about you yet. Keep chatting!{RESET}")
        else:
            print(f"\n{BOLD}What I know about you:{RESET}")
            name = profile.get("name", "Unknown")
            print(f"  {CYAN}Name:{RESET} {name}")
            for key in ["traits", "interests", "goals", "habits", "notes"]:
                items = profile.get(key, [])
                if items:
                    print(f"  {CYAN}{key.capitalize()}:{RESET} {', '.join(items)}")
            prefs = profile.get("preferences", {})
            if prefs:
                print(f"  {CYAN}Preferences:{RESET} {', '.join(f'{k}: {v}' for k, v in prefs.items())}")
            print()

    elif command == "/forget":
        # Wipe the user profile completely and save the empty one
        profile.clear()
        profile.update({
            "name": "",
            "traits": [],
            "preferences": {},
            "habits": [],
            "interests": [],
            "goals": [],
            "notes": [],
            "updated_at": "",
        })
        save_profile(profile, config["memory"]["profile_path"])
        print(f"{CYAN}Profile cleared. Starting fresh!{RESET}")

    else:
        print(f"{DIM}Unknown command: {command}. Type /help for available commands.{RESET}")

    return False

def _background_learn(recent_messages: list[dict], profile: dict, config: dict):
    """Run trait extraction in a background thread (non-blocking).

    Called every 5 exchanges. If it fails (LLM error, bad JSON), it
    silently skips — the profile stays as-is and we'll try again
    after 5 more exchanges.
    """
    try:
        extract_traits(recent_messages, profile, chat, config)
        save_profile(profile, config["memory"]["profile_path"])
    except Exception:
        pass  # Non-critical — don't crash the app over a failed extraction

def run_cli(config, timer, quotes):
    """Main chat loop. Called by main.py after background services start.

    This function:
        1. Loads user profile (Tier 1) and session summaries (Tier 2)
        2. Builds the initial message list (system prompt + session context)
        3. Enters the REPL loop:
            - Read user input
            - If slash command → handle it
            - If regular message → stream LLM response
            - Auto-detect user name from first message
            - Compress context if needed (Tier 3)
            - Extract traits every 5 exchanges (Tier 1, background thread)
        4. On exit, saves everything (profile + session summary)
    """

    # ── Load persistent state ────────────────────────────────────────
    profile = load_profile(config["memory"]["profile_path"])
    sessions = load_sessions(config["memory"].get("sessions_path", "data/sessions.json"))

    # If the user set their name in config.yaml, copy it to the profile
    if config["user"]["name"] and not profile.get("name"):
        profile["name"] = config["user"]["name"]

    print_welcome(profile, timer, config, sessions)

    # ── Build initial message list ───────────────────────────────────
    # messages[0] is always the system prompt (Tier 1: profile-aware)
    system_prompt = build_system_prompt(profile, mode="chat")
    messages = [{ "role": "system", "content": system_prompt }]

    # Tier 2: Inject recent session summaries so the LLM knows
    # what happened in previous conversations
    session_context = build_session_context(sessions, max_sessions=5)
    if session_context:
        messages.append({ "role": "system", "content": session_context })

    exchange_count = 0

    # Tier 3 compression settings
    compress_threshold = config["memory"].get("compress_threshold", 20)
    keep_recent = config["memory"].get("keep_recent", 10)

    # ── Main REPL loop ───────────────────────────────────────────────
    while True:
        try:
            user_input = input(f"{GREEN}you>{RESET} ").strip()
        except EOFError:
            # Ctrl+D or pipe closed — exit gracefully
            break

        if not user_input:
            continue

        # ── Slash commands ───────────────────────────────────────────
        if user_input.startswith("/"):
            should_exit = handle_command(
                user_input,
                config,
                timer,
                quotes,
                profile,
                messages,
                exchange_count
            )
            if should_exit:
                break
            continue

        # ── Send message to LLM and stream the response ─────────────
        messages.append({ "role": "user", "content": user_input })

        print(f"{BLUE}something>{RESET} ", end="", flush=True)
        response = ""

        try:
            # Strip the internal _summary flag before sending to the LLM.
            # The LLM doesn't know about our compression markers — it just
            # sees regular user/assistant messages.
            clean_messages = [{ k: v for k, v in m.items() if k != "_summary" } for m in messages]
            for chunk in chat_stream(clean_messages, config):
                print(chunk, end="", flush=True)  # Print each chunk as it arrives
                response += chunk
            print()  # Newline after streamed response
        except Exception as e:
            # LLM communication failed — show helpful error message
            provider = config["provider"]
            print(f"\n{YELLOW}Error communicating with {provider}: {e}{RESET}")
            if provider == "ollama":
                print(f"{DIM}Make sure Ollama is running: ollama serve{RESET}")
            else:
                print(f"{DIM}Check your API key in config.yaml{RESET}")
            messages.pop()  # Remove the user message that failed
            continue

        messages.append({"role": "assistant", "content": response})
        exchange_count += 1

        # ── Auto-detect username from first message ─────────────────
        # If the user says "my name is Tarun" or "I'm Tarun", we grab it
        # and update the profile + system prompt immediately.
        if not profile.get("name") and exchange_count == 1:
            lower = user_input.lower()
            for prefix in ["my name is ", "i'm ", "i am ", "call me "]:
                if prefix in lower:
                    idx = lower.index(prefix) + len(prefix)
                    name = user_input[idx:].split()[0].strip(".,!?")
                    if name:
                        profile["name"] = name.capitalize()
                        save_profile(profile, config["memory"]["profile_path"])
                        # Rebuild system prompt with the name
                        messages[0] = {"role": "system", "content": build_system_prompt(profile)}
                    break

        # ── Tier 3: Compress if context is getting too long ──────────
        if should_compress(messages, threshold=compress_threshold):
            print(f"{DIM}(compressing conversation memory...){RESET}")
            messages = compress_messages(messages, chat, config, keep_recent=keep_recent)

        # ── Tier 1: Extract traits every 5 exchanges (background) ────
        # This runs in a separate thread so it doesn't slow down the chat.
        # Sends the last 10 messages to the LLM for analysis.
        if exchange_count % 5 == 0 and config["memory"]["auto_learn"]:
            # implement background learn
            threading.Thread(
                target=_background_learn,
                args=(messages[-10:], profile, config),
                daemon=True
            ).start()

            # Rebuild system prompt with any newly learned traits
            messages[0] = {
                "role": "system",
                "content": build_system_prompt(profile)
            }

    # ── Final save on exit ───────────────────────────────────────────
    _save_and_exit(messages, profile, config, exchange_count)