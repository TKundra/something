"""
Motivational quotes service.

Two sources of quotes:
  1. BUILTIN_QUOTES — a static list of 25 hand-picked quotes.
     Used for periodic notifications (fast, no LLM call needed).
  2. LLM-generated — on-demand via /quote command.
     Can generate quotes on any topic the user asks for.

The periodic notification runs in a daemon thread, same pattern as the timer.
"""

import time
import random
import threading

from something.llm import chat

# ── Static quote bank ────────────────────────────────────────────────────
# Used for periodic desktop notifications. No LLM call needed, so these
# work even if the LLM is slow or unreachable. 25 quotes = months of
# variety at one quote per 30 minutes.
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

class QuoteService:
    """Background service that sends periodic motivational quote notifications.

    Also provides on-demand LLM-generated quotes via generate_quote().
    """
    def __init__(self, config: dict, notify_fn):
        # How often to show a random quote (converted to seconds)
        self.interval = config["quotes"]["interval_minutes"] * 60

        # Notification function (injected, same as timer — swappable)
        self.notify = notify_fn

        # Full config — needed by generate_quote() to call the LLM
        self.config = config

        # Notification style from config
        self.urgency = config["notifications"]["urgency"]
        self.expire_ms = config["notifications"]["expire_time_ms"]

        # Controls the background loop — set to False to stop the thread
        self._running = False

        # Reference to the thread so we can .join() it on stop
        self._thread = None

    def start(self) -> None:
        """Launch the periodic quote notification thread.

        Picks a random quote from BUILTIN_QUOTES every `interval` seconds
        and sends it as a desktop notification. Uses the static list (not LLM)
        because it's instant and doesn't cost an API call.

        Prevents duplicate threads — if already running, does nothing.
        """

        # If already running, don't spawn a second thread
        if self._running:
            return

        self._running = True

        # daemon=True means this thread dies automatically when main.py exits
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the quote thread and wait for it to exit.

        Sets _running to False so the loop breaks on its next check,
        then waits up to 2 seconds for the thread to finish.
        """
        self._running = False

        if self._thread:
            self._thread.join(timeout=2)

    def generate_quote(self, topic: str = "") -> str:
        """Generate a motivational quote using the LLM (on-demand).

        Called by the /quote [topic] command. Unlike the periodic notifications,
        this actually calls the LLM so it can generate quotes on any topic.

        Args:
            topic: Optional topic (e.g. "discipline", "coding", "morning routine").
                   If empty, generates a general motivational quote.

        Returns:
            A single motivational quote as a string.
        """

        prompt = "Give me a short, powerful motivational quote."
        if topic:
            prompt += f" Make it about: {topic}"

        # The system message constrains the LLM to return just the quote,
        # no "Here's a quote for you:" preamble or explanation after.
        return chat(
            [
                {
                    "role": "system",
                    "content": "You generate short motivational quotes. Reply with one quote only, no explanation or extra text.",
                },
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            self.config
        )

    def _run(self) -> None:
        """Background loop with anti-drift scheduling (same pattern as timer.py).

        Uses absolute target time instead of naive sleep(interval):
            next_run = now + 30min
            sleep(next_run - now)       ← dynamic, absorbs overhead
            notify()
            next_run += 30min           ← anchored to original schedule

        This prevents cumulative drift from notification overhead.
        """

        # First quote fires exactly one interval from now
        next_run = time.time() + self.interval

        while self._running:
            # Calculate remaining sleep time (absorbs any overhead from previous iteration)
            sleep_time = max(0, next_run - time.time())
            time.sleep(sleep_time)

            # Check again after waking — stop() may have been called while sleeping
            if not self._running:
                break

            try:
                quote = random.choice(BUILTIN_QUOTES)
                self.notify("Motivation", quote, self.urgency, self.expire_ms)
            except Exception as e:
                # Don't let one failed notification kill the quote thread
                print(f"\033[33m[quotes] Notification error: {e}\033[0m")

            # Schedule next run relative to the PREVIOUS target, not current time
            next_run += self.interval
