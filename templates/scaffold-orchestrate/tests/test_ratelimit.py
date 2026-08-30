"""RateLimiter — deterministic timing with injected clock/sleep (no real time)."""

from plane.ratelimit import RateLimiter


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def now(self):
        return self.t

    def sleep(self, secs):
        self.slept.append(secs)
        self.t += secs


def test_acquire_records_within_window():
    c = Clock()
    rl = RateLimiter(per_min=60, sleep=c.sleep, now=c.now)
    for _ in range(10):
        rl.acquire()
    assert c.slept == []  # well under the per-minute ceiling


def test_blocks_when_window_full():
    c = Clock()
    rl = RateLimiter(per_min=3, sleep=c.sleep, now=c.now)
    for _ in range(3):
        rl.acquire()       # fills the window at t=1000
    rl.acquire()           # 4th must wait until the oldest stamp ages out (~60s)
    assert c.slept and c.slept[0] > 0


def test_waits_for_server_reset_when_exhausted():
    c = Clock()
    rl = RateLimiter(per_min=60, sleep=c.sleep, now=c.now)
    rl.observe({"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(c.t + 30)})
    rl.acquire()           # server said 0 remaining -> wait to reset
    assert c.slept and abs(c.slept[0] - 30) < 1e-6


def test_observe_parses_headers_case_insensitive():
    rl = RateLimiter()
    rl.observe({"x-ratelimit-remaining": "42", "x-ratelimit-reset": "1700000000"})
    snap = rl.snapshot()
    assert snap["remaining"] == 42 and snap["reset"] == 1700000000.0
