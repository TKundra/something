# Lesson 05 — The Break Timer

## Goal

Write `something/timer.py`: a `WorkTimer` class that runs in the background and fires a
break reminder every N minutes — *without* freezing the chat, and *without* drifting off
schedule over time.

You'll learn: **threads**, **daemon threads**, **anti-drift scheduling**, and safe
start/stop of a background loop.

## Concepts

### Why a thread?

Our app has a chat loop that spends most of its time *blocked* waiting for you to type
(`input()`). If the timer lived in that same loop, it couldn't tick while we waited. So
the timer runs in its own **thread** — a separate line of execution that runs
concurrently with the main one.

### Daemon threads

A **daemon thread** is one that Python kills automatically when the main program exits.
We want that: when the user quits, the timer should die instantly with no cleanup and no
orphaned process. We set `daemon=True` when creating the thread.

### Anti-drift scheduling (the clever part)

The naive way to fire every 45 minutes:

```python
while running:
    time.sleep(45 * 60)
    notify(...)
```

The bug: `notify()` itself takes time (say 2 seconds). So each cycle is actually
`45min + 2s`, and the error **accumulates**. Over an 8-hour day you drift 20+ seconds late.

The fix is **absolute-time scheduling**: track the *target* time for the next fire, and
sleep only until that target — regardless of how long the work took.

```python
next_run = now + 45min
loop:
    sleep(next_run - now)   # sleep only the remaining time
    notify(...)
    next_run += 45min       # anchor to the schedule, not to "now"
```

Because `next_run` advances by exactly one interval each time (not "now + interval"),
overhead never compounds. Notifications stay locked to the original rhythm.

## Build it

Create `something/timer.py`:

```python
import time
import threading


class WorkTimer:
    """Background timer that reminds the user to take breaks at fixed intervals."""

    def __init__(self, config: dict, notify_fn):
        # Interval in seconds (config stores minutes)
        self.interval = config["timer"]["break_interval_minutes"] * 60

        # Suggested break length — only used in the notification text
        self.break_duration = config["timer"]["break_duration_minutes"]

        # The notification function, INJECTED (not imported). Swappable & testable.
        self.notify = notify_fn

        # Notification style, pulled from config
        self.urgency = config["notifications"]["urgency"]
        self.expire_ms = config["notifications"]["expire_time_ms"]

        # When the user started working (for get_elapsed_minutes)
        self._start_time = time.time()

        # Loop control flag and a handle to the thread
        self._running = False
        self._thread = None
```

Notice `notify_fn` is stored as `self.notify` — this is the injection from Lesson 04 in
action. The timer never imports `notify`; it just calls whatever it was given.

### Step 1 — `start()` with a duplicate guard

```python
    def start(self) -> None:
        """Start the background timer. Prevents duplicate threads."""
        if self._running:
            return  # already running — don't spawn a second thread

        self._running = True
        self._start_time = time.time()  # reset the "working since" clock

        # daemon=True → dies automatically when the program exits
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
```

The `if self._running: return` guard matters: calling `start()` twice by accident would
otherwise create two threads both firing notifications. `threading.Thread(target=...)`
says "run this function in a new thread"; `.start()` launches it.

### Step 2 — `_run()`, the anti-drift loop

```python
    def _run(self) -> None:
        """Worker loop. Uses absolute scheduling to prevent time drift."""
        # First notification fires exactly one interval from now
        next_run = time.time() + self.interval

        while self._running:
            # Sleep only the time remaining until the target (never negative)
            sleep_time = max(0, next_run - time.time())
            time.sleep(sleep_time)

            # We may have been asked to stop while sleeping
            if not self._running:
                break

            try:
                elapsed = self.get_elapsed_minutes()
                self.notify(
                    "Time for a Break!",
                    f"You've been working for {elapsed} minutes. "
                    f"Take a {self.break_duration}-minute break.",
                    self.urgency,
                    self.expire_ms,
                )
            except Exception as e:
                # A failed notification must NOT kill the thread — log and keep going
                print(f"\033[33m[timer] Notification error: {e}\033[0m")

            # Anchor the next fire to the schedule, not to "now"
            next_run += self.interval
```

Three defensive details:

- `max(0, next_run - time.time())` guards against a negative sleep if work overran the
  interval.
- The `if not self._running: break` after waking lets `stop()` interrupt a sleeping loop.
- The `try/except` around `notify` means one bad notification (e.g. `notify-send`
  crashing) logs an error but the timer survives.

### Step 3 — `stop()`, `reset()`, `get_elapsed_minutes()`

```python
    def stop(self) -> None:
        """Stop the timer and wait (briefly) for the thread to exit."""
        self._running = False
        if self._thread:
            # join() waits for the thread to finish; timeout avoids hanging
            # if it's mid-sleep
            self._thread.join(timeout=2)

    def reset(self) -> None:
        """Reset the elapsed-time counter (used by the /break command).

        Note: this only resets the counter shown in /timer. It does NOT
        restart the notification schedule — reminders keep their rhythm.
        """
        self._start_time = time.time()

    def get_elapsed_minutes(self) -> int:
        """Minutes since the timer started (or was last reset)."""
        return int((time.time() - self._start_time) / 60)
```

`join(timeout=2)` asks the thread to finish and waits up to 2 seconds — we don't want to
hang forever if it's stuck in a long sleep. (In practice, because it's a daemon thread,
it would die on exit anyway; `stop()` is for clean, explicit shutdown.)

## Checkpoint

We can test the anti-drift loop quickly by using a tiny interval. Save this as a scratch
file `test_timer.py` in your project root:

```python
from something.timer import WorkTimer

# Fake config with a 1-second interval so we don't wait 45 minutes
cfg = {
    "timer": {"break_interval_minutes": 1/60, "break_duration_minutes": 5},
    "notifications": {"urgency": "normal", "expire_time_ms": 5000},
}

# Inject a fake notify that just prints — proves injection works
def fake_notify(title, body, urgency, expire):
    print(f"FIRED: {title} — {body}")

import time
t = WorkTimer(cfg, fake_notify)
t.start()
print("timer running; waiting 3.5s...")
time.sleep(3.5)
t.stop()
print("stopped")
```

```bash
python3 test_timer.py
```

You should see `FIRED:` printed about 3 times (once per second), then `stopped`. Notice
we injected a *fake* notify — the timer didn't care. That's dependency injection paying
off. Delete `test_timer.py` when done.

## Recap & Next

You built your first background service: a daemon thread with anti-drift absolute-time
scheduling, a duplicate-start guard, exception isolation, and a clean stop. And you saw
why injecting `notify` makes the timer flexible and testable.

Next: **[Lesson 06 — Quotes](06-quotes.md)**, which reuses this exact thread pattern —
you'll see how a good pattern becomes a template.
