import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from geni_mcp_server.api import GeniAPI
from geni_mcp_server.client import GeniClient
from geni_mcp_server.ratelimit import Bucket, SharedRateLimiter


@dataclass
class FakeResponse:
    status_code: int = 200
    text: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        return json.loads(self.text)


@dataclass
class FakeHTTP:
    """Stands in for curl_cffi's AsyncSession: pops scripted responses, records every request."""

    responses: list[FakeResponse] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        assert self.responses, f"unexpected request {method} {url}"
        return self.responses.pop(0)

    async def close(self) -> None:
        pass


class FakeSession:
    account = "test"
    is_authenticated = True

    def cookies(self) -> list[dict]:
        return [{"name": "_geni_session", "value": "x", "domain": ".geni.com", "path": "/"}]

    def status(self) -> dict:
        return {"account": "test"}


@pytest.fixture
def limiter(tmp_path: Path) -> SharedRateLimiter:
    return SharedRateLimiter(tmp_path / "rl.json", {"read": Bucket(100, 1.0), "write": Bucket(100, 1.0)})


@pytest.fixture
def http() -> FakeHTTP:
    return FakeHTTP()


@pytest.fixture
def client(http: FakeHTTP, limiter: SharedRateLimiter) -> GeniClient:
    c = GeniClient(FakeSession(), limiter)  # type: ignore[arg-type]
    c._http = http  # type: ignore[assignment]
    return c


@pytest.fixture
def api(client: GeniClient) -> GeniAPI:
    return GeniAPI(client)
