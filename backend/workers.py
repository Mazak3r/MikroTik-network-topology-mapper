"""workers.py - background refresh workers.

Each worker runs a function on its own thread at a fixed interval.
A worker can take longer than its interval — it just won't overlap
with itself (run() blocks until done, then sleeps the remainder).
"""

import threading
import time


class Worker:
    def __init__(self, name, fn, interval):
        self.name = name
        self.fn = fn
        self.interval = interval
        self._running = False
        self._thread = None
        self.last_run = 0.0
        self.last_duration = 0.0
        self.last_error = None
        self.run_count = 0

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="worker-" + self.name)
        self._thread.start()

    def stop(self):
        self._running = False

    def _loop(self):
        """Outer loop — auto-restarts the inner loop if it ever crashes."""
        print("[worker:{}] started (every {}s)".format(
            self.name, self.interval))
        while True:
            try:
                self._inner_loop()
            except Exception as e:
                import traceback
                self.last_error = str(e)
                print("[worker:{}] OUTER CRASH: {}".format(self.name, e))
                traceback.print_exc()
                # Cooldown before restart
                time.sleep(max(1.0, self.interval))
            if not self._running:
                break
    
    def _inner_loop(self):
        while self._running:
            t0 = time.time()
            try:
                self.fn()
                self.last_error = None
            except Exception as e:
                self.last_error = str(e)
                print("[worker:{}] error: {}".format(self.name, e))
            self.last_run = time.time()
            self.last_duration = self.last_run - t0
            self.run_count += 1
            remaining = self.interval - self.last_duration
            time.sleep(max(0.1, remaining))

    def status(self):
        return {
            "name": self.name,
            "running": self._running,
            "interval": self.interval,
            "run_count": self.run_count,
            "last_run": self.last_run,
            "last_duration": self.last_duration,
            "last_error": self.last_error,
        }
