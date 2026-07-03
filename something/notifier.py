"""
Desktop notification sender.

Uses Linux's `notify-send` command to show system notifications.
If notify-send is not installed (e.g. on a headless server or macOS),
falls back to printing a colored message in the terminal.
"""

import subprocess
from something.config import APP_NAME

def notify(title: str, body: str, urgency: str = "normal", expire_ms: int = 10000) -> None:
    """Send a desktop notification.

    Args:
        title:      Notification title (e.g. "Time for a Break!")
        body:       Notification body text
        urgency:    "low", "normal", or "critical" — affects how the
                    desktop environment displays it (e.g. critical may
                    stay on screen longer or play a sound)
        expire_ms:  How long the notification stays visible (milliseconds).
                    10000 = 10 seconds.

    This function is passed as a dependency (notify_fn) to WorkTimer and
    QuoteService. This means if you wanted to send notifications via Slack,
    email, or anything else, you'd just write a different function with
    the same signature and pass that instead. No other code changes needed.
    """
    try:
        subprocess.run(
            [
                "notify-send",
                "--urgency", urgency,             # low / normal / critical
                "--expire-time", str(expire_ms),  # how long to show (ms)
                "--app-name", APP_NAME,           # shows as the app name in notification center
                title,
                body,
            ],
            check=False,                          # Don't raise exception if notify-send returns non-zero
            capture_output=True,                  # Suppress any stderr output from notify-send
        )
    except FileNotFoundError:
        # notify-send is not installed — fall back to terminal output
        # (this happens on macOS, headless Linux, or minimal installs)
        print(f"\033[33m[notification] {title}: {body}\033[0m")