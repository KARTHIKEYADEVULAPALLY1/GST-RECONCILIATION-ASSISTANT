"""In-process brute-force throttle for authentication, sign-up, and reset endpoints.

Tracks attempts per (client IP, action/email key) in a sliding window. Protecting a single
backend worker process relies on ``UVICORN_WORKERS=1`` or a shared reverse-proxy rate limiter
in front when scaling horizontally across multiple workers or replicas.
"""

from collections import OrderedDict, deque
import threading
import time

from app.config import settings

_MAX_TRACKED_KEYS = 50_000


class LoginThrottle:
    """Thread-safe sliding-window rate limiter with bounded memory and non-mutating checks."""

    def __init__(self, max_attempts: int, window_seconds: float):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _prune_bucket(self, key: tuple[str, str], now: float) -> deque[float] | None:
        bucket = self._failures.get(key)
        if bucket is None:
            return None
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()
        if not bucket:
            self._failures.pop(key, None)
            return None
        return bucket

    def _evict_if_full(self, now: float) -> None:
        if len(self._failures) < _MAX_TRACKED_KEYS:
            return
        # First drop keys whose window has naturally expired, preserving active lockouts.
        for existing_key in list(self._failures.keys()):
            self._prune_bucket(existing_key, now)
        while len(self._failures) >= _MAX_TRACKED_KEYS:
            self._failures.popitem(last=False)

    def retry_after(self, ip: str, email: str) -> int:
        """Seconds until another attempt is allowed (0 when not locked)."""
        key = (ip, email.lower())
        now = time.monotonic()
        with self._lock:
            bucket = self._prune_bucket(key, now)
            if bucket is None or len(bucket) < self.max_attempts:
                return 0
            return max(1, int(self.window_seconds - (now - bucket[0])))

    def record_failure(self, ip: str, email: str) -> None:
        key = (ip, email.lower())
        now = time.monotonic()
        with self._lock:
            bucket = self._prune_bucket(key, now)
            if bucket is None:
                self._evict_if_full(now)
                bucket = deque()
                self._failures[key] = bucket
            else:
                self._failures.move_to_end(key)
            bucket.append(now)

    def reset(self, ip: str, email: str) -> None:
        with self._lock:
            self._failures.pop((ip, email.lower()), None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()


login_throttle = LoginThrottle(
    max_attempts=settings.LOGIN_MAX_FAILED_ATTEMPTS,
    window_seconds=settings.LOGIN_LOCKOUT_MINUTES * 60,
)

# Every sign-up attempt (successful or not) counts, per client IP, over one hour.
signup_throttle = LoginThrottle(
    max_attempts=settings.SIGNUP_MAX_PER_HOUR,
    window_seconds=3600,
)

# "Forgot password" / resend-verification requests per client IP + email, over one hour.
reset_throttle = LoginThrottle(
    max_attempts=settings.PASSWORD_RESET_MAX_PER_HOUR,
    window_seconds=3600,
)
