"""
Configuration loader for SOMETHING.

Handles reading config.yaml, merging with defaults, and saving changes.
If config.yaml doesn't exist, it creates one with sensible defaults.
"""

import os
import yaml

# ── Default configuration ────────────────────────────────────────────────
# Every key here acts as a fallback. If the user's config.yaml is missing
# a key (e.g. they delete the memory section), the default fills in.
# This means the app never crashes due to a missing config key.
DEFAULT_CONFIG = {
    # APP name
    "app_name": "",

    # Which LLM provider to use. Empty string means "ask on startup".
    "provider": "",

    # ── Provider-specific settings ───────────────────────────────────
    "ollama": {
        "host": "http://localhost:11434",  # Ollama's default local address
        "model": "qwen3:latest",
    },
    "gemini": {
        "api_key": "",                     # User must provide this
        "model": "gemini-2.0-flash",
    },
    "groq": {
        "api_key": "",                     # User must provide this
        "model": "llama-3.3-70b-versatile",
    },

    # ── Break timer settings ─────────────────────────────────────────
    "timer": {
        "break_interval_minutes": 45,      # How often to remind
        "break_duration_minutes": 5,       # Suggested break length (shown in notification)
        "enabled": True,
    },

    # ── Motivational quotes settings ─────────────────────────────────
    "quotes": {
        "interval_minutes": 30,            # How often to show a quote
        "enabled": True,
    },

    # ── Memory system settings ───────────────────────────────────────
    "memory": {
        "profile_path": "data/user_profile.json",    # Tier 1: long-term profile
        "sessions_path": "data/sessions.json",       # Tier 2: session summaries
        "max_sessions": 20,                          # How many past sessions to keep on disk
        "compress_threshold": 20,                    # Tier 3: compress after this many messages
        "keep_recent": 10,                           # Keep this many messages verbatim after compression
        "auto_learn": True,                          # Extract traits from conversations automatically
    },

    # ── Desktop notification style ───────────────────────────────────
    "notifications": {
        "urgency": "normal",           # notify-send urgency: low, normal, critical
        "expire_time_ms": 10000,       # How long notification stays visible (ms)
    },

    # ── User info ────────────────────────────────────────────────────
    "user": {
        "name": "",                    # Pre-set your name so the assistant knows you
    },
}

def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge 'override' into 'base'.

    For nested dicts, merges key-by-key instead of replacing the whole dict.
    This way if the user only sets `timer.break_interval_minutes` in their
    config.yaml, the other timer keys still get their defaults.

    Example:
        base     = {"timer": {"interval": 45, "enabled": True}}
        override = {"timer": {"interval": 25}}
        result   = {"timer": {"interval": 25, "enabled": True}}
    """
    result = base.copy()
    for key, value in override.items():
        # If both sides are dicts, recurse. Otherwise, override wins.
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result

def load_config(path: str) -> dict:
    """Load config.yaml and merge with defaults.

    - If the file doesn't exist, creates it with DEFAULT_CONFIG.
    - If the file exists but is missing keys, defaults fill the gaps.
    - Returns a complete config dict that's safe to access any key on.
    """
    if not os.path.exists(path):
        # First run — write the defaults so the user has a template to edit
        with open(path, "w") as f:
            yaml.dump(DEFAULT_CONFIG, f, default_flow_style=False, sort_keys=False)
        return DEFAULT_CONFIG.copy()

    with open(path, "r") as f:
        user_config = yaml.safe_load(f) or {}  # safe_load returns None for empty file

    # Merge: user's values override defaults, but missing keys get filled in
    return _deep_merge(DEFAULT_CONFIG, user_config)

def save_config(config: dict, path: str) -> None:
    """Write the full config dict back to config.yaml.

    Called when the user chooses to save their provider selection.
    sort_keys=False preserves the logical grouping order.
    """
    with open(path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)

APP_NAME = load_config("config.yaml")["app_name"]