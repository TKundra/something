"""
Our app has a chat loop that spends most of its time blocked waiting for you to type (input()).
If the timer lived in that same loop, it couldn't tick while we waited. So the timer runs in its own thread —
a separate line of execution that runs concurrently with the main one.

A daemon thread is one that Python kills automatically when the main program exits. We want that: when the user quits,
the timer should die instantly with no cleanup and no orphaned process. We set daemon=True when creating the thread.
"""

import threading
import time

class WorkTimer:
    """Background timer that reminds the user to take breaks at fixed intervals."""

    def __init__(self, config: dict, notify_fn) -> None:
        # How often to remind (converted from minutes to seconds for time.sleep)
        self.interval = config["timer"]["break_interval_minutes"] * 60

        # Suggested break length (only used in the notification message text)
        self.break_duration = config["timer"]["break_duration_minutes"]

        # The notification function is passed in (not imported directly).
        # This means we can swap it for anything — notify-send, print, Slack, etc.
        self.notify = notify_fn

        # Notification style settings from config.yaml
        self.urgency = config["notifications"]["urgency"]
        self.expire_ms = config["notifications"]["expire_time_ms"]

        # Tracks when the user started working. Used by get_elapsed_minutes()
        self._start_time = time.time()

        # Controls the background loop — set to False to stop the thread
        self._running = False

        # Reference to the thread so we can .join() it on stop
        self._thread = None

    def start(self) -> None:
        """Start the background timer. Prevents duplicate threads."""

        # If already running, don't spawn a second thread
        if self._running:
            return

        self._running = True

        # Reset the clock so elapsed time starts from now
        self._start_time = time.time()

        # daemon=True means this thread dies automatically when main.py exits.
        # No cleanup needed — no orphan processes left behind.
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def get_elapsed_minutes(self) -> int:
        """How many minutes since the timer started (or was last reset).

        Used by:
        - _run() to show elapsed time in break notifications
        - /timer command to show the user how long they've been working
        """
        return int((time.time() - self._start_time) / 60)

    def reset(self) -> None:
        """Reset elapsed time (e.g. when user takes a break via /break command).

        Only resets the counter shown in /timer — does NOT restart the
        notification schedule. Notifications keep firing on their original rhythm.
        """
        self._start_time = time.time()

    def stop(self) -> None:
        """Stop the timer and wait for the thread to exit.

        Sets _running to False so the loop breaks on its next check,
        then waits up to 2 seconds for the thread to finish.
        """
        self._running = False

        # join() blocks until the thread exits (max 2 sec timeout so we
        # don't hang if the thread is stuck in a long sleep)
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        """Worker loop. Uses absolute scheduling to prevent time drift.

        Why not just time.sleep(self.interval)?
        Because sleep(45min) + notify(2sec) + sleep(45min) = 90min 2sec.
        Over an 8-hour day that drift adds up.

        Instead, we track the absolute target time:
            next_run = now + 45min
            sleep(next_run - now)   ← dynamic, accounts for time already spent
            notify()
            next_run += 45min       ← anchored to the original schedule

        This keeps notifications exactly on schedule regardless of
        how long notify() or any overhead takes.
        """

        # First notification fires exactly one interval from now
        next_run = time.time() + self.interval

        while self._running:
            # Calculate remaining sleep time (maybe less than interval
            # if notify or other work took time)
            sleep_time = max(0, next_run - time.time())
            time.sleep(sleep_time) # Nothing inside _run() executes during this period.

            # Check again after waking — stop() may have been called while sleeping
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
                # If notify-send is missing or crashes, log it but keep the
                # timer alive — don't let one failed notification kill the thread
                print(f"\033[33m[timer] Notification error: {e}\033[0m")

            # Schedule next run relative to the PREVIOUS target, not current time.
            # This is what prevents cumulative drift.
            next_run += self.interval

