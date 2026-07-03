# Lesson 09 — The Coach

## Goal

Write `something/coach.py`: the productivity-coaching feature. It's deliberately *tiny* —
and that's the lesson.

You'll learn: **separation of concerns** — why the smallest module in the project is a
sign of *good* design, not missing work.

## Concepts

### Where did all the logic go?

You might expect a "coach" to be complex. It isn't — because the hard parts already live
elsewhere:

- **Personalization** lives in `prompts.py` (`build_system_prompt(profile, mode="coach")`
  already injects the user's goals and habits).
- **Talking to the AI** lives in `llm.py` (`chat`).

So the coach only has to *combine* them: build the coaching prompt, ask for advice, return
the text. Roughly a dozen lines. When each module owns exactly one responsibility, features
that use them become thin glue. That's separation of concerns working for you.

If instead the coach rebuilt the prompt itself and called the HTTP API directly, you'd
have duplicated logic in two places — and two places to fix every bug.

## Build it

Create `something/coach.py`:

```python
"""
Productivity coaching.

Intentionally thin — the real value is in prompts.py (which injects the user's
profile) and llm.py (which talks to the model). Called by the /coach command.
"""

from something.llm import chat
from something.prompts import build_system_prompt


def get_coaching_advice(profile: dict, topic: str, config: dict) -> str:
    """Ask the LLM for personalized productivity advice.

    Args:
        profile: user profile — injected into the system prompt for personalization
        topic:   optional focus (e.g. "focus", "procrastination"); "" = general advice
        config:  full app config
    """
    # mode="coach" appends coaching instructions on top of the profile-aware base prompt
    system = build_system_prompt(profile, mode="coach")

    user_msg = "Give me productivity advice."
    if topic:
        user_msg = f"Give me productivity advice about: {topic}"

    return chat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user_msg},
        ],
        config,
    )
```

That's the whole module. Read it and notice: it makes *no* decisions about how to
personalize (that's `build_system_prompt`) and *no* decisions about how to reach the model
(that's `chat`). It just wires a coach-mode prompt to a chat call.

## Checkpoint

With a provider configured:

```bash
python3 -c "
from something.config import load_config
from something.coach import get_coaching_advice
cfg = load_config('config.yaml')
profile = {'name': 'Tarun', 'habits': ['skips breaks'], 'goals': ['improve focus']}
print(get_coaching_advice(profile, 'focus', cfg))
"
```

You should get advice that references the profile (breaks, focus) — because the coach-mode
prompt injected it. Without a provider configured, just re-read the code and confirm you
understand *why* it's this short.

## Recap & Next

You saw that a well-factored codebase makes new features tiny. The coach borrows all its
intelligence from modules you already built.

Next: **[Lesson 10 — The chat loop](10-cli.md)**, where we finally wire *everything*
together into an interactive REPL.
