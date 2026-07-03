# Lesson 04 — Notifications

## Goal

Write `something/notifier.py`: a function that pops up a Linux desktop notification, and
falls back to printing in the terminal when that's not available.

You'll learn: **running external programs with `subprocess`**, graceful fallback, and the
idea of **dependency injection** (which pays off in the next lesson).

## Concepts

### Calling an external command

Linux desktops ship a command called `notify-send` that shows a notification popup:

```bash
notify-send "Title" "Body text"
```

Python's `subprocess` module lets us run that command from code. But `notify-send` might
not exist (macOS, a headless server, a minimal install). We handle that: if the command
is missing, Python raises `FileNotFoundError`, which we catch and fall back to a `print`.

### Dependency injection (the important idea)

Our timer and quote services will need to *send notifications*. The naive approach is for
them to `import notify` and call it. But then the timer is welded to this one
notification method forever.

Instead, we'll **pass the `notify` function in** as an argument when we build the timer
(`WorkTimer(config, notify)`). The timer just calls whatever function it was handed. This
is *dependency injection*: the dependency is *injected* from outside rather than hardcoded
inside.

Why it's worth it:

- **Swappable** — want Slack or email notifications instead? Write a function with the
  same `(title, body, urgency, expire_ms)` signature and pass *that*. The timer doesn't
  change.
- **Testable** — in a test you can pass a fake function that records calls, so you can
  check the timer without actually popping up notifications.

You don't build the injection here — you just write `notify` so its signature is clean
enough to be injected later.

## Build it

Create `something/notifier.py`:

```python
"""
Desktop notification sender.

Uses Linux's `notify-send`. Falls back to printing in the terminal if it's unavailable.
"""

import subprocess
from something.config import APP_NAME


def notify(title: str, body: str, urgency: str = "normal", expire_ms: int = 10000) -> None:
    """Send a desktop notification.

    Args:
        title:     Notification title (e.g. "Time for a Break!")
        body:      Notification body text
        urgency:   "low", "normal", or "critical"
        expire_ms: How long the notification stays visible, in milliseconds

    This function is passed as a dependency (notify_fn) to WorkTimer and QuoteService,
    so the notification method is swappable (Slack, email, etc.) without touching them.
    """
    try:
        subprocess.run(
            [
                "notify-send",
                "--urgency", urgency,
                "--expire-time", str(expire_ms),
                "--app-name", APP_NAME,
                title,
                body,
            ],
            check=False,          # don't raise if notify-send returns non-zero
            capture_output=True,  # swallow notify-send's own stdout/stderr
        )
    except FileNotFoundError:
        # notify-send isn't installed — fall back to the terminal
        print(f"\033[33m[notification] {title}: {body}\033[0m")
```

Things worth noticing:

- **The command is a *list*, not a string.** `subprocess.run(["notify-send", title, body])`
  passes each element as a separate argument. This avoids shell-quoting bugs and shell
  injection — the values are never interpreted by a shell.
- **`check=False`** means "don't raise an exception if the command exits non-zero." A
  failed notification shouldn't crash the app.
- **`capture_output=True`** hides any chatter `notify-send` prints, keeping our terminal
  clean.
- **`FileNotFoundError`** is what Python raises when the *program itself* (`notify-send`)
  doesn't exist. That's our signal to fall back to a plain colored `print`.
- We import `APP_NAME` from config so the notification shows our app's name.

The default parameter values (`urgency="normal"`, `expire_ms=10000`) mean callers can
just do `notify("Hi", "there")` and get sensible behavior.

## Checkpoint

```bash
python3 -c "from something.notifier import notify; notify('Test', 'It works!')"
```

- On a Linux desktop with `notify-send`: a popup appears.
- Anywhere else: you'll see `[notification] Test: It works!` printed in yellow.

Either outcome means the module works — the fallback is a feature, not a failure.

## Recap & Next

You ran an external program safely with `subprocess`, handled its absence gracefully, and
designed `notify` with a clean signature so it can be *injected* into other services.

Next: **[Lesson 05 — The break timer](05-timer.md)**, our first background thread — and
where dependency injection earns its keep.
