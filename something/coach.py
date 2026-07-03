"""
Productivity coaching module.

This is intentionally thin — the real value comes from the system prompt
built by prompts.py, which injects the user's profile (goals, habits,
traits) so the LLM gives personalized advice, not generic tips.

Called by the /coach [topic] command in the CLI.
"""

from something.prompts import build_system_prompt
from something.llm import chat

def get_coach_advice(profile: dict, topic: str, config: dict) -> str:
    """Ask the LLM for personalized productivity advice.

    Args:
        profile:  The user's learned profile (traits, goals, habits, etc.)
                  This gets injected into the system prompt so the LLM
                  can reference actual user data instead of being generic.
        topic:    Optional topic to focus on (e.g. "focus", "procrastination").
                  If empty, gives general productivity advice.
        config:   Full app config (provider, model, API keys).

    Returns:
        The LLM's coaching response as a string.

    Example:
        Empty profile  → "Here are some general productivity tips..."
        Rich profile   → "Tarun, since you mentioned you tend to skip breaks
                          and your goal is to improve focus, try the Pomodoro
                          technique with 25-minute blocks..."
    """

    # build_system_prompt with mode="coach" appends coaching-specific
    # instructions on top of the base prompt + user profile
    system = build_system_prompt(profile, mode="coach")

    user_msg = "Give me productive advice."
    if topic:
        user_msg = f"Give me productivity advice about: {topic}"
    
    return chat(
        [
            { "role": "system", "content": system },
            { "role": "user", "content": user_msg }
        ],
        config
    )