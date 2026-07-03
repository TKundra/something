# Lesson 06 — Quotes

## Goal

Write `something/quotes.py`: a `QuoteService` that shows a motivational quote as a
periodic desktop notification, *and* can generate a fresh quote on demand via the LLM.

You'll learn: how to **reuse a proven pattern** (the timer's thread loop), and a
**two-source design** — cheap static data for the background job, the LLM for on-demand.

## Concepts

### Two sources, two reasons

- **Static bank** for the periodic notifications. A hardcoded list of 25 quotes. Why not
  the LLM? Because a background popup every 30 minutes shouldn't cost an API call or fail
  when the network hiccups. `random.choice(list)` is instant and reliable.
- **LLM** for the on-demand `/quote [topic]` command. Here the user *asked*, and might
  want a quote about a specific topic ("discipline", "coding"), so a live generation is
  worth it.

### Same thread pattern as the timer

The periodic loop is *identical in structure* to `WorkTimer._run`: daemon thread, absolute
-time scheduling, exception isolation. Recognizing that a pattern repeats — and copying it
deliberately — is a real skill. (In a larger codebase you might extract a shared base
class; here two copies is fine and keeps each service readable.)

## Build it

Create `something/quotes.py`. Start with imports and the static bank:

```python
"""
Motivational quotes service.

Two sources:
  1. BUILTIN_QUOTES — a static list, used for periodic notifications (no LLM cost).
  2. LLM-generated — on demand via generate_quote() (the /quote command).
"""

import random
import time
import threading

from something.llm import chat

BUILTIN_QUOTES = [
    "The secret of getting ahead is getting started. - Mark Twain",
    "It does not matter how slowly you go as long as you do not stop. - Confucius",
    "The only way to do great work is to love what you do. - Steve Jobs",
    "Believe you can and you're halfway there. - Theodore Roosevelt",
    "Success is not final, failure is not fatal: it is the courage to continue that counts. - Winston Churchill",
    "The future belongs to those who believe in the beauty of their dreams. - Eleanor Roosevelt",
    "Don't watch the clock; do what it does. Keep going. - Sam Levenson",
    "Everything you've ever wanted is on the other side of fear. - George Addair",
    "Hard work beats talent when talent doesn't work hard. - Tim Notke",
    "The best time to plant a tree was 20 years ago. The second best time is now. - Chinese Proverb",
    "Your limitation—it's only your imagination.",
    "Push yourself, because no one else is going to do it for you.",
    "Great things never come from comfort zones.",
    "Dream it. Wish it. Do it.",
    "Success doesn't just find you. You have to go out and get it.",
    "The harder you work for something, the greater you'll feel when you achieve it.",
    "Don't stop when you're tired. Stop when you're done.",
    "Wake up with determination. Go to bed with satisfaction.",
    "Do something today that your future self will thank you for.",
    "It's going to be hard, but hard does not mean impossible.",
    "Focus on being productive instead of busy. - Tim Ferriss",
    "Action is the foundational key to all success. - Pablo Picasso",
    "Either you run the day or the day runs you. - Jim Rohn",
    "The way to get started is to quit talking and begin doing. - Walt Disney",
    "You don't have to be great to start, but you have to start to be great. - Zig Ziglar",
]
```

(Feel free to write your own quotes — it's your app.)

### Step 1 — The class and its background loop

```python
class QuoteService:
    """Sends periodic motivational quotes; also generates quotes on demand."""

    def __init__(self, config: dict, notify_fn):
        self.interval = config["quotes"]["interval_minutes"] * 60
        self.notify = notify_fn          # injected, same as the timer
        self.config = config             # needed by generate_quote() to call the LLM
        self.urgency = config["notifications"]["urgency"]
        self.expire_ms = config["notifications"]["expire_time_ms"]
        self._running = False
        self._thread = None

    def start(self) -> None:
        """Launch the periodic quote thread (no-op if already running)."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        """Anti-drift loop — same pattern as timer.py."""
        next_run = time.time() + self.interval
        while self._running:
            sleep_time = max(0, next_run - time.time())
            time.sleep(sleep_time)
            if not self._running:
                break
            try:
                quote = random.choice(BUILTIN_QUOTES)
                self.notify("Motivation", quote, self.urgency, self.expire_ms)
            except Exception as e:
                print(f"\033[33m[quotes] Notification error: {e}\033[0m")
            next_run += self.interval

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
```

If any of this looks familiar, good — it's the timer pattern applied again. The only real
differences are the interval source (`quotes.interval_minutes`) and that we pick a
`random.choice` from the static bank instead of computing elapsed time.

### Step 2 — On-demand LLM generation

```python
    def generate_quote(self, topic: str = "") -> str:
        """Generate a motivational quote via the LLM (used by /quote [topic])."""
        prompt = "Give me a short, powerful motivational quote."
        if topic:
            prompt += f" Make it about: {topic}"

        # The system message constrains the model to return ONLY the quote —
        # no "Here's a quote for you:" preamble.
        return chat(
            [
                {
                    "role": "system",
                    "content": "You generate short motivational quotes. Reply with one quote only, no explanation or extra text.",
                },
                {"role": "user", "content": prompt},
            ],
            self.config,
        )
```

This is your first taste of **prompt engineering**: the `system` message shapes *how* the
model responds. Without "one quote only, no explanation," models love to add "Sure! Here's
a great one:" — annoying when you just want the quote.

## Checkpoint

Test the static loop with a short interval (like the timer test). Save `test_quotes.py`:

```python
import time
from something.quotes import QuoteService

cfg = {
    "quotes": {"interval_minutes": 1/60},  # 1 second
    "notifications": {"urgency": "normal", "expire_time_ms": 5000},
}
q = QuoteService(cfg, lambda *a: print("QUOTE:", a[1]))
q.start()
time.sleep(2.5)
q.stop()
print("done")
```

```bash
python3 test_quotes.py
```

You should see a couple of `QUOTE:` lines with random quotes. To test the LLM path, if you
have a provider configured from Lesson 03:

```bash
python3 -c "
from something.config import load_config
from something.quotes import QuoteService
q = QuoteService(load_config('config.yaml'), lambda *a: None)
print(q.generate_quote('discipline'))
"
```

Delete the scratch file when done.

## Recap & Next

You reused the timer's thread pattern deliberately, and built a two-source design: cheap
static quotes for the always-on background job, live LLM generation for explicit requests.
You also wrote your first constraining system prompt.

Next: **[Lesson 07 — System prompts](07-prompts.md)**, where we build the prompt that
gives the assistant its personality — and make it grow as it learns about you.
