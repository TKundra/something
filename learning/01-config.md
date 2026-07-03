# Lesson 01 — Config

## Goal

Write `something/config.py`: a settings loader that reads `config.yaml`, fills in any
missing values with sensible defaults, and can write settings back.

You'll learn: **YAML parsing**, **the "defaults + overrides" pattern**, and how to write
a **recursive deep-merge**.

## Concepts

### The problem: partial config files

We want users to edit a `config.yaml` to change settings. But what if they only set
*one* value and delete the rest? Or what if we add a new setting in a future version and
their old file doesn't have it? A naive loader would crash with `KeyError` the moment
the code accesses a missing key.

### The solution: defaults + deep merge

We keep a complete `DEFAULT_CONFIG` dict in code. When we load the user's file, we
**merge** their values *on top of* the defaults. Any key they didn't set keeps its
default. The result is always complete, so the rest of the app can safely access any key.

A shallow merge isn't enough. Consider nested settings:

```python
default  = {"timer": {"interval": 45, "enabled": True}}
user     = {"timer": {"interval": 25}}                     # user only changed interval
```

`default | user` (a shallow merge) would replace the *whole* `timer` dict with
`{"interval": 25}` — losing `enabled`. We need a **deep** merge that recurses into
nested dicts and merges them key-by-key. The result we want:

```python
{"timer": {"interval": 25, "enabled": True}}
```

## Build it

Open `something/config.py`.

### Step 1 — The default config

Start with the imports and the complete defaults dict. Every key here is a fallback.

```python
"""
Configuration loader for SOMETHING.

Handles reading config.yaml, merging with defaults, and saving changes.
If config.yaml doesn't exist, it creates one with sensible defaults.
"""

import os
import yaml

DEFAULT_CONFIG = {
    "app_name": "",

    # Which LLM provider to use. Empty string means "ask on startup".
    "provider": "",

    "ollama": {
        "host": "http://localhost:11434",
        "model": "qwen3:latest",
    },
    "gemini": {
        "api_key": "",
        "model": "gemini-2.0-flash",
    },
    "groq": {
        "api_key": "",
        "model": "llama-3.3-70b-versatile",
    },

    "timer": {
        "break_interval_minutes": 45,
        "break_duration_minutes": 5,
        "enabled": True,
    },

    "quotes": {
        "interval_minutes": 30,
        "enabled": True,
    },

    "memory": {
        "profile_path": "data/user_profile.json",
        "sessions_path": "data/sessions.json",
        "max_sessions": 20,
        "compress_threshold": 20,
        "keep_recent": 10,
        "auto_learn": True,
    },

    "notifications": {
        "urgency": "normal",
        "expire_time_ms": 10000,
    },

    "user": {
        "name": "",
    },
}
```

Don't worry about what every key *means* yet — each becomes relevant in a later lesson.
For now, notice the shape: a mix of top-level values and nested dicts.

### Step 2 — The deep merge

This is the heart of the module. Read the comments carefully — recursion is the trick.

```python
def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge 'override' into 'base'.

    For nested dicts, merges key-by-key instead of replacing the whole dict.
    """
    result = base.copy()
    for key, value in override.items():
        # If both sides are dicts, recurse. Otherwise, override wins.
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
```

The leading underscore in `_deep_merge` is a Python convention meaning "private helper —
not part of this module's public API." Walk the logic: for each key the user set, if
*both* the default and the user value are dicts, we recurse into them; otherwise the
user's value simply wins.

### Step 3 — Load

```python
def load_config(path: str) -> dict:
    """Load config.yaml and merge with defaults.

    - If the file doesn't exist, creates it with DEFAULT_CONFIG.
    - If the file exists but is missing keys, defaults fill the gaps.
    """
    if not os.path.exists(path):
        # First run — write the defaults so the user has a template to edit
        with open(path, "w") as f:
            yaml.dump(DEFAULT_CONFIG, f, default_flow_style=False, sort_keys=False)
        return DEFAULT_CONFIG.copy()

    with open(path, "r") as f:
        user_config = yaml.safe_load(f) or {}  # safe_load returns None for an empty file

    return _deep_merge(DEFAULT_CONFIG, user_config)
```

Two subtleties worth internalizing:

- **`yaml.safe_load`** (not `yaml.load`) refuses to construct arbitrary Python objects
  from the file. Always use `safe_load` for files you didn't write — it prevents a
  malicious config from executing code.
- **`or {}`** — `safe_load` returns `None` for a totally empty file. `None` would break
  the merge, so we coerce it to an empty dict.

### Step 4 — Save

```python
def save_config(config: dict, path: str) -> None:
    """Write the full config dict back to config.yaml."""
    with open(path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)
```

`default_flow_style=False` produces readable block style (indented keys) instead of
inline `{a: 1, b: 2}`. `sort_keys=False` preserves our logical grouping order.

### Step 5 — Expose the app name

Some modules (like the notifier) want the app's name without passing the whole config
around. We load it once at import time:

```python
APP_NAME = load_config("config.yaml")["app_name"]
```

> **A note on this line.** It runs `load_config` the moment `config.py` is imported,
> which also *creates* `config.yaml` if it's missing. It's convenient but a little
> unusual (importing a module has a side effect on disk). We keep it because the finished
> project does — but it's the kind of design decision worth questioning. When you get to
> Lesson 12, think about whether you'd refactor it.

## Checkpoint

From your project root, with the venv active:

```bash
python3 -c "from something.config import load_config; import json; print(json.dumps(load_config('config.yaml'), indent=2))"
```

Two things should happen:

1. A `config.yaml` file appears in your folder (open it — it's your defaults).
2. The full config prints as JSON.

Now test the deep merge directly. Edit `config.yaml` and change **only**
`break_interval_minutes` under `timer` to `25`, delete the other two timer lines, save,
then re-run the command. You should see `timer` still has `enabled: true` and
`break_duration_minutes: 5` — the defaults filled the gaps. That's deep-merge working.

## Recap & Next

You built a config system that never crashes on a missing key, thanks to a recursive
deep-merge over a complete defaults dict. This pattern — *defaults in code, overrides
from a file* — shows up everywhere in real software.

Next: **[Lesson 02 — Colors](02-colors.md)**, a quick one that makes our terminal output
readable.
