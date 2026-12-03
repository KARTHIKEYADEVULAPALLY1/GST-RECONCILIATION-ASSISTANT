"""In-process brute-force throttle for the login endpoints.

Tracks failed attempts per (client IP, email) in a sliding window. This protects a
single backend process; when running several workers or replicas, put a shared rate
limiter (e.g. at the reverse proxy) in front as well.
"""

from collections import deque
import threading
import time

from app.config import settings


class LoginThrottle:
    """Sliding-window counter of failed login attempts."""

    def __init__(self, max_attempts: int, window_seconds: float):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._failures: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: tuple[str, str], now: float) -> deque[float]:
        bucket = self._failures.setdefault(key, deque())
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()
        return bucket

    def retry_after(self, ip: str, email: str) -> int:
        """Seconds until another attempt is allowed (0 when not locked)."""
        key = (ip, email.lower())
        now = time.monotonic()
        with self._lock:
            bucket = self._prune(key, now)
            if len(bucket) < self.max_attempts:
                return 0
            return max(1, int(self.window_seconds - (now - bucket[0])))

    def record_failure(self, ip: str, email: str) -> None:
        key = (ip, email.lower())
        now = time.monotonic()
        with self._lock:
            self._prune(key, now).append(now)
            # Keep memory bounded under credential-stuffing traffic.
            if len(self._failures) > 50_000:
                self._failures.clear()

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
