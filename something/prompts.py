"""
Dynamic system prompt builder.

The system prompt is what tells the LLM who it is and how to behave.
This module builds it dynamically based on the user's profile:

  - Day 1 (empty profile):  Generic assistant prompt, asks user's name.
  - Day 7 (some data):      Prompt includes known traits, interests, goals.
  - Day 30 (rich profile):  Fully personalized — references habits, preferences,
                            personality, recent goals, and learning style.

The prompt evolves automatically as memory.py learns more about the user.
No code changes needed — just more conversations.

Modes:
  - "chat":  Default conversational mode.
  - "coach": Appends coaching-specific instructions (used by /coach command).
"""

from something.config import APP_NAME

# ── Prompt templates ─────────────────────────────────────────────────────
# These use {app_name}, {name}, {traits}, etc. as placeholders filled by build_system_prompt().

# Used when we know the user's name
BASE_PROMPT = """You are {app_name}, a personal AI productivity assistant for {name}.
You are honest — if you don't know something, say "I don't know" rather than guessing.
You are friendly, concise, and helpful. You help with productivity, answer questions, and provide motivation.
You have persistent memory across sessions — you remember previous conversations and what you've learned about the user."""

# Appended to BASE_PROMPT once we've learned anything about the user.
# Each field shows "not yet known" if we haven't learned it yet,
# so the LLM knows what it doesn't know.
PROFILE_SECTION = """
What I know about {name}:
- Traits: {traits}
- Interests: {interests}
- Goals: {goals}
- Habits: {habits}
- Preferences: {preferences}
- Notes: {notes}

Use this knowledge to personalize your responses. Reference their interests and goals when relevant. Tailor advice to their personality."""

# Extra instructions appended in coaching mode (/coach command)
COACH_ADDITION = """
You are now in productivity coaching mode. Based on what you know about {name}, provide specific, actionable advice.
Reference their actual habits and goals. Be encouraging but honest. Keep advice practical and personalized."""

# Used on first launch when we don't even know the user's name yet
UNKNOWN_USER = """You are {app_name}, a personal AI productivity assistant.
You are honest — if you don't know something, say "I don't know" rather than guessing.
You are friendly, concise, and helpful. Since this is our first conversation, get to know the user — ask their name and what they do."""

def build_system_prompt(profile: dict, mode: str = "chat") -> str:
    """Build the system prompt based on current profile and mode.

    This is called:
      - At the start of every session (to set up the LLM's personality)
      - After trait extraction (to update the prompt with new knowledge)
      - By the /coach command (with mode="coach")

    Args:
        profile: User profile dict from data/user_profile.json.
        mode:    "chat" (default) or "coach" (adds coaching instructions).

    Returns:
        Complete system prompt string ready to use as messages[0].
    """
    name = profile.get("name", "").strip()

    # No name yet — use the first-time prompt that asks who they are
    if not name:
        return UNKNOWN_USER.format(app_name=APP_NAME)

    prompt = BASE_PROMPT.format(name=name, app_name=APP_NAME)

    # Check if we've learned ANYTHING about the user (any non-empty field)
    has_data = any(profile.get(key) for key in ["traits", "interests", "goals", "habits", "preferences", "notes"])
    if has_data:
        # Inject all known facts — each list is joined with commas,
        # or shows "not yet known" if that category is empty
        prompt += PROFILE_SECTION.format(
            name        = name,
            traits      = ", ".join(profile.get("traits", [])) or "not yet known",
            interests   = ", ".join(profile.get("interests", [])) or "not yet known",
            goals       = ", ".join(profile.get("goals", [])) or "not yet known",
            habits      = ", ".join(profile.get("habits", [])) or "not yet known",
            preferences = _format_preferences(profile.get("preferences", {})),
            notes       = ", ".join(profile.get("notes", [])) or "none yet",
        )

    # In coaching mode, add extra instructions for actionable advice
    if mode == "coach":
        prompt += COACH_ADDITION.format(name=name)

    return prompt

def _format_preferences(prefs: dict) -> str:
    """Format the preferences dict as a readable string.

    Example: {"theme": "dark", "style": "concise"} → "theme: dark, style: concise"
    """
    if not prefs:
        return "not yet known"
    return ", ".join(f"{k}: {v}" for k, v in prefs.items())
