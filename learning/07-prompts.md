# Lesson 07 — System Prompts

## Goal

Write `something/prompts.py`: a function that builds the assistant's **system prompt**
dynamically, so it starts generic on day one and becomes personalized as the app learns
about you.

You'll learn: what a **system prompt** is, **string templating** with `.format()`, and how
to make behavior *data-driven* instead of hardcoded.

## Concepts

### What's a system prompt?

The first message in an LLM conversation, with `role: "system"`, sets the AI's identity
and rules — who it is, how it should behave, what it knows. Everything the model says is
shaped by it. Ours will say "You are SOMETHING, a productivity assistant for {name}..."
and then inject facts we've learned about the user.

### Why *build* it instead of hardcoding it?

Because we want the prompt to **evolve**. On first launch we know nothing — the prompt
should ask the user's name. After a week we know their goals and habits — the prompt
should include them so replies are personalized. Rather than write three separate prompts,
we write one *builder* that assembles the right prompt from the current profile.

This makes personalization **automatic**: as the memory system (next lesson) learns more,
the same builder produces a richer prompt. No code change needed — just more data.

### Templates with `.format()`

Python's `str.format()` fills `{placeholders}` in a string:

```python
"Hello {name}".format(name="Tarun")   # → "Hello Tarun"
```

We define template strings with placeholders and fill them from the profile.

## Build it

Create `something/prompts.py`:

```python
"""
Dynamic system prompt builder.

Builds the system prompt from the user's profile so it evolves:
  - Empty profile  → generic prompt that asks the user's name
  - Some data      → includes known traits, interests, goals
  - Rich profile   → fully personalized

Modes: "chat" (default) and "coach" (adds coaching instructions).
"""
from something.config import APP_NAME
```

### Step 1 — The template strings

```python
# Used once we know the user's name
BASE_PROMPT = """You are {app_name}, a personal AI productivity assistant for {name}.
You are honest — if you don't know something, say "I don't know" rather than guessing.
You are friendly, concise, and helpful. You help with productivity, answer questions, and provide motivation.
You have persistent memory across sessions — you remember previous conversations and what you've learned about the user."""

# Appended once we've learned anything. Each field shows "not yet known" if empty,
# so the model is aware of what it doesn't know.
PROFILE_SECTION = """
What I know about {name}:
- Traits: {traits}
- Interests: {interests}
- Goals: {goals}
- Habits: {habits}
- Preferences: {preferences}
- Notes: {notes}

Use this knowledge to personalize your responses. Reference their interests and goals when relevant. Tailor advice to their personality."""

# Extra instructions for coaching mode (/coach command)
COACH_ADDITION = """
You are now in productivity coaching mode. Based on what you know about {name}, provide specific, actionable advice.
Reference their actual habits and goals. Be encouraging but honest. Keep advice practical and personalized."""

# Used on first launch when we don't even know the user's name
UNKNOWN_USER = """You are {app_name}, a personal AI productivity assistant.
You are honest — if you don't know something, say "I don't know" rather than guessing.
You are friendly, concise, and helpful. Since this is our first conversation, get to know the user — ask their name and what they do."""
```

Four templates for four situations. Note the `{name}`, `{traits}`, etc. placeholders — the
builder fills them.

### Step 2 — The builder

```python
def build_system_prompt(profile: dict, mode: str = "chat") -> str:
    """Build the system prompt from the current profile and mode.

    Called at session start, after trait extraction, and by /coach (mode="coach").
    """
    name = profile.get("name", "").strip()

    # No name yet → use the first-time prompt that asks who they are
    if not name:
        return UNKNOWN_USER.format(app_name=APP_NAME)

    prompt = BASE_PROMPT.format(name=name, app_name=APP_NAME)

    # Have we learned ANYTHING? (any non-empty profile field)
    has_data = any(
        profile.get(key) for key in ["traits", "interests", "goals", "habits", "preferences", "notes"]
    )
    if has_data:
        prompt += PROFILE_SECTION.format(
            name=name,
            traits=", ".join(profile.get("traits", [])) or "not yet known",
            interests=", ".join(profile.get("interests", [])) or "not yet known",
            goals=", ".join(profile.get("goals", [])) or "not yet known",
            habits=", ".join(profile.get("habits", [])) or "not yet known",
            preferences=_format_preferences(profile.get("preferences", {})),
            notes=", ".join(profile.get("notes", [])) or "none yet",
        )

    if mode == "coach":
        prompt += COACH_ADDITION.format(name=name)

    return prompt
```

The logic is a series of decisions, each driven by *data*:

- No name → return the "get to know you" prompt and stop.
- Name but no facts → just the base prompt.
- Name + facts → base + a profile section listing what we know.
- Coach mode → tack on coaching instructions.

`", ".join(list) or "not yet known"` is a neat idiom: `join` on an empty list gives `""`,
which is falsy, so `or` substitutes the placeholder text.

### Step 3 — The preferences helper

Preferences are a dict (`{"theme": "dark"}`), not a list, so they format differently:

```python
def _format_preferences(prefs: dict) -> str:
    """Format the preferences dict, e.g. {"theme": "dark"} → 'theme: dark'."""
    if not prefs:
        return "not yet known"
    return ", ".join(f"{k}: {v}" for k, v in prefs.items())
```

## Checkpoint

Test all three stages of prompt evolution:

```bash
python3 -c "
from something.prompts import build_system_prompt

# Stage 1: brand new user (no name)
print('--- NEW ---')
print(build_system_prompt({'name': ''}))

# Stage 2: name known, no facts
print('--- NAMED ---')
print(build_system_prompt({'name': 'Tarun'}))

# Stage 3: rich profile + coach mode
print('--- RICH/COACH ---')
print(build_system_prompt(
    {'name': 'Tarun', 'interests': ['Python', 'Rust'], 'goals': ['improve focus']},
    mode='coach'))
"
```

You should see three visibly different prompts — the first asks for a name, the second
introduces the base personality, the third includes the interests/goals and coaching
instructions. Same function, different data → different behavior.

## Recap & Next

You made the assistant's personality **data-driven**: one builder produces prompts that
grow richer as the profile fills in. This is the payoff we'll unlock next — the memory
system fills that profile automatically.

Next: **[Lesson 08 — The memory system](08-memory.md)**, the biggest and most interesting
module: three tiers of memory that let the assistant remember you.
