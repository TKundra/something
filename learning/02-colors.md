# Lesson 02 — Colors

## Goal

Write `something/colors.py`: a tiny module of ANSI color codes we'll use to style
terminal output (green prompts, blue AI replies, dim hints, red errors).

You'll learn: **what ANSI escape codes are** and how terminals render color.

## Concepts

### How terminals show color

Terminals interpret certain invisible character sequences as formatting commands. These
are **ANSI escape codes**. They start with the "escape" character (`\033`, also written
`\x1b` or `ESC`) followed by `[`, then a code, then `m`.

```
\033[1;32m   → turn on: bold (1) + green foreground (32)
\033[0m      → reset everything back to normal
```

So to print green text you wrap it: `\033[1;32m` + your text + `\033[0m`. If you forget
the reset, *everything after* stays green — including the next command's output. That's
why every colored string ends with `RESET`.

The numbers: `30–37` are foreground colors (31 red, 32 green, 34 blue, 36 cyan, 33
yellow), `1` means bold, `2` means dim, `0` resets.

We just store these as named constants so the rest of the app reads
`f"{GREEN}you>{RESET}"` instead of cryptic escape sequences.

## Build it

Create `something/colors.py`. That's the whole file:

```python
# ── ANSI color codes for terminal styling ────────────────────────────────
GREEN = "\033[1;32m"     # User prompt "you>"
BLUE = "\033[1;34m"      # Assistant prompt "something>"
CYAN = "\033[1;36m"      # Info messages and /profile output
YELLOW = "\033[33m"      # Warnings and quotes
DIM = "\033[2m"          # Secondary/grey text
RESET = "\033[0m"        # Reset all styling
BOLD = "\033[1m"         # Bold text
RED = "\033[1;31m"       # Red color
```

Each constant is just a string. There's no logic here — and that's a fine module. Small,
focused modules that do one obvious thing are a feature, not a failing.

## Checkpoint

```bash
python3 -c "from something.colors import GREEN, RESET, RED; print(f'{GREEN}green text{RESET} normal {RED}red text{RESET}')"
```

You should see the words "green text" in green and "red text" in red. If you instead see
the literal characters `\033[1;32m`, your terminal doesn't support ANSI codes (rare —
mostly old Windows `cmd.exe`; use Windows Terminal or WSL).

## Recap & Next

A one-file lesson to show that not every module is complex. Naming raw escape codes
makes every later `print` readable.

Next: **[Lesson 03 — The LLM client](03-llm.md)** — the core of the app, where we talk to
three different AI providers behind one clean interface.
