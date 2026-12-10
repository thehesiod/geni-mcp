"""Client-side rate limiting for geni.com, shared across every geni-mcp process on this machine.

Geni's Rails app 429s a whole login session (reads *and* writes) once either budget is exceeded, and the
penalty escalates (Retry-After 10 s → 60 s) on repeat violations. Several Claude sessions run this MCP at
once against the same account, so an in-process limiter is not enough: the sliding-window timestamps and
the "blocked until" deadline live in one JSON state file guarded by a file lock.

Measured 2026-11-30 (see CLAUDE.md): page GETs ≈10 per rolling 60 s; POSTs ≈3 per 10 s. The defaults below
keep a margin under both because the server's clock/window alignment is unknown.
"""

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception_type

logger = logging.getLogger(__name__)

READ = "read"
WRITE = "write"


@dataclass(frozen=True)
class Bucket:
    limit: int
    window: float


DEFAULT_BUCKETS: dict[str, Bucket] = {
    READ: Bucket(limit=8, window=60.0),
    WRITE: Bucket(limit=2, window=10.0),
}


class _MustWait(Exception):
    def __init__(self, seconds: float, reason: str) -> None:
        super().__init__(f"wait {seconds:.1f}s ({reason})")
        self.seconds = seconds


def _wait_from_exception(retry_state: RetryCallState) -> float:
    assert retry_state.outcome is not None
    exc = retry_state.outcome.exception()
    assert isinstance(exc, _MustWait), exc
    return exc.seconds


class SharedRateLimiter:
    """Sliding-window limiter whose state is shared by all processes using the same `state_file`."""

    def __init__(self, state_file: Path, buckets: dict[str, Bucket] | None = None) -> None:
        self._state_file = state_file
        self._lock = FileLock(f"{state_file}.lock")
        self._buckets = buckets or DEFAULT_BUCKETS
        state_file.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> dict:
        if not self._state_file.exists():
            return {}

        text = self._state_file.read_text()
        return json.loads(text) if text.strip() else {}

    def _save(self, state: dict) -> None:
        """Write a temp file and rename it over the state file (under the lock), so an interrupted write can
        never leave partial JSON that every later request would fail on."""
        tmp = self._state_file.with_name(f"{self._state_file.name}.tmp")
        tmp.write_text(json.dumps(state))
        os.replace(tmp, self._state_file)

    def _try_reserve(self, bucket: str) -> None:
        spec = self._buckets[bucket]
        with self._lock:
            state = self._load()
            now = time.time()
            if (blocked_until := state.get("blocked_until", 0.0)) > now:
                raise _MustWait(blocked_until - now, "geni 429 penalty")

            stamps = sorted(t for t in state.get(bucket, []) if t > now - spec.window)
            if len(stamps) >= spec.limit:
                raise _MustWait(stamps[0] + spec.window - now + 0.05, f"{bucket} budget")

            stamps.append(now)
            state[bucket] = stamps
            self._save(state)

    async def acquire(self, bucket: str) -> None:
        """Reserve one request slot in `bucket`, sleeping (never bursting) until one is free."""
        async for attempt in AsyncRetrying(
            retry=retry_if_exception_type(_MustWait),
            wait=_wait_from_exception,
            before_sleep=lambda rs: logger.info("geni rate limit: %s", rs.outcome.exception()),
            reraise=True,
        ):
            with attempt:
                await asyncio.to_thread(self._try_reserve, bucket)

    def _block(self, seconds: float) -> None:
        with self._lock:
            state = self._load()
            state["blocked_until"] = max(state.get("blocked_until", 0.0), time.time() + seconds)
            self._save(state)

    async def block_for(self, seconds: float) -> None:
        """Record a server 429 so every process backs off until Retry-After has elapsed."""
        await asyncio.to_thread(self._block, seconds)

    def snapshot(self) -> dict:
        """Current usage per bucket (for check_auth_status / debugging)."""
        with self._lock:
            state = self._load()
        now = time.time()
        info: dict = {
            name: {"used": sum(1 for t in state.get(name, []) if t > now - spec.window),
                   "limit": spec.limit, "window_s": spec.window}
            for name, spec in self._buckets.items()
        }
        info["blocked_for_s"] = round(max(0.0, state.get("blocked_until", 0.0) - now), 1)
        return info
