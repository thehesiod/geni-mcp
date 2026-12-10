import json
import time
from pathlib import Path

import pytest

from geni_mcp_server import ratelimit

from geni_mcp_server.ratelimit import Bucket, SharedRateLimiter


def _limiter(path: Path, limit: int = 2, window: float = 0.5) -> SharedRateLimiter:
    return SharedRateLimiter(path, {"read": Bucket(limit, window), "write": Bucket(1, window)})


async def test_allows_limit_then_waits_for_window(tmp_path: Path) -> None:
    limiter = _limiter(tmp_path / "rl.json")
    start = time.monotonic()
    await limiter.acquire("read")
    await limiter.acquire("read")
    assert time.monotonic() - start < 0.2
    await limiter.acquire("read")  # third must wait for the first to leave the window
    assert time.monotonic() - start >= 0.45


async def test_buckets_are_independent(tmp_path: Path) -> None:
    limiter = _limiter(tmp_path / "rl.json")
    start = time.monotonic()
    await limiter.acquire("read")
    await limiter.acquire("read")
    await limiter.acquire("write")
    assert time.monotonic() - start < 0.2


async def test_state_is_shared_between_instances(tmp_path: Path) -> None:
    """Two limiters on one state file stand in for two MCP processes."""
    a, b = _limiter(tmp_path / "rl.json"), _limiter(tmp_path / "rl.json")
    start = time.monotonic()
    await a.acquire("read")
    await a.acquire("read")
    await b.acquire("read")
    assert time.monotonic() - start >= 0.45
    assert b.snapshot()["read"]["used"] >= 1


async def test_block_for_stalls_every_bucket_and_process(tmp_path: Path) -> None:
    a, b = _limiter(tmp_path / "rl.json"), _limiter(tmp_path / "rl.json")
    await a.block_for(0.4)
    assert b.snapshot()["blocked_for_s"] > 0
    start = time.monotonic()
    await b.acquire("write")
    assert time.monotonic() - start >= 0.35


def test_save_is_atomic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    limiter = SharedRateLimiter(tmp_path / "ratelimit.json")
    limiter._save({"read": [1.0]})

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(ratelimit.os, "replace", boom)
    with pytest.raises(OSError):
        limiter._save({"read": [2.0]})
    assert json.loads((tmp_path / "ratelimit.json").read_text()) == {"read": [1.0]}  # old state intact
