"""Read-only smoke tests against geni.com with the saved session. Opt-in: `uv run pytest -m live`.

They share the real rate limit with any running geni-mcp processes (≈3 page reads in total).
"""

import os

import pytest

from geni_mcp_server.api import GeniAPI
from geni_mcp_server.auth import GeniSession, get_default_account
from geni_mcp_server.auth_browser import BASE_DIR
from geni_mcp_server.client import GeniClient
from geni_mcp_server.ratelimit import SharedRateLimiter

pytestmark = pytest.mark.live

# A deceased, public profile in your tree and a name search that finds it (kept out of git; see CLAUDE.local.md).
PROFILE_ID = os.environ.get("GENI_LIVE_PROFILE_ID", "")
SEARCH_NAME = os.environ.get("GENI_LIVE_SEARCH_NAME", "")
if not (PROFILE_ID and SEARCH_NAME):
    pytestmark = [pytest.mark.live, pytest.mark.skip(reason="set GENI_LIVE_PROFILE_ID and GENI_LIVE_SEARCH_NAME")]


@pytest.fixture
async def live_api():
    client = GeniClient(GeniSession(get_default_account() or "default"), SharedRateLimiter(BASE_DIR / "ratelimit.json"))
    yield GeniAPI(client)
    await client.close()


async def test_live_profile_and_family(live_api: GeniAPI) -> None:
    profile = await live_api.get_profile(PROFILE_ID)
    assert profile["id"] == PROFILE_ID
    assert profile["name"]
    assert any(profile["family"].values()), profile


async def test_live_search(live_api: GeniAPI) -> None:
    out = await live_api.search(SEARCH_NAME)
    assert any(r["id"] == PROFILE_ID for r in out["results"]), out
