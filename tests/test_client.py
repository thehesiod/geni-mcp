import time

import pytest

from geni_mcp_server.client import GeniAuthExpired, GeniClient, GeniHTTPError, GeniPermissionDenied, GeniRateLimited
from tests.conftest import FakeHTTP, FakeResponse


async def test_429_honors_retry_after_and_blocks_other_processes(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(429, "slow down", {"retry-after": "0.3"}), FakeResponse(200, "<html>ok</html>")]
    start = time.monotonic()
    url, html = await client.get("/people/x/1")
    assert html == "<html>ok</html>"
    assert time.monotonic() - start >= 0.3
    assert len(http.calls) == 2
    assert client.limiter.snapshot()["blocked_for_s"] == 0  # penalty expired


async def test_429_gives_up_after_three_attempts(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(429, "", {"retry-after": "0.01"}) for _ in range(3)]
    with pytest.raises(GeniRateLimited):
        await client.get("/people/x/1")
    assert len(http.calls) == 3


async def test_get_follows_redirects_manually(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "/people/Anna-Schmidt/100"}), FakeResponse(200, "page")]
    url, _ = await client.get("/people/x/100")
    assert url == "https://www.geni.com/people/Anna-Schmidt/100"
    assert all(c["allow_redirects"] is False for c in http.calls)


async def test_login_redirect_means_expired_session(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "https://www.geni.com/login?return_to=x"})]
    with pytest.raises(GeniAuthExpired):
        await client.get("/profile/edit_basics/1")


async def test_post_does_not_follow_302(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "/people/A/1"})]
    resp = await client.post_form("/profile/edit_basics/1", [("a", "1"), ("a", "2")])
    assert resp.status_code == 302
    [call] = http.calls
    assert call["method"] == "POST" and call["allow_redirects"] is False
    assert call["data"] == [("a", "1"), ("a", "2")]


async def test_post_error_status_raises(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(500, "boom")]
    with pytest.raises(GeniHTTPError):
        await client.post_form("/x", [])


async def test_form_cache_saves_a_read(client: GeniClient, http: FakeHTTP) -> None:
    page = '<form action="/f" method="post"><input name="a" value="1"></form>'
    http.responses = [FakeResponse(200, page)]
    assert (await client.get_form("/f")).get("a") == "1"
    assert (await client.get_form("/f")).get("a") == "1"
    assert len(http.calls) == 1
    client.invalidate_form("/f")
    http.responses = [FakeResponse(200, page)]
    await client.get_form("/f")
    assert len(http.calls) == 2


async def test_refuses_off_site_redirect(client: GeniClient, http: FakeHTTP) -> None:
    http.responses = [FakeResponse(302, "", {"location": "https://evil.example/steal"})]
    with pytest.raises(GeniHTTPError, match="off geni.com"):
        await client.get("/people/x/1")
    assert len(http.calls) == 1


async def test_error_page_redirect_surfaces_geni_message(client: GeniClient, http: FakeHTTP) -> None:
    page = """<html><body><div id="errorExplanation">
<h1>Error</h1>

  You don't have permission to view this page
</div></body></html>"""
    http.responses = [FakeResponse(302, "", {"location": "https://www.geni.com/error"}), FakeResponse(200, page)]
    with pytest.raises(GeniPermissionDenied, match=r"GET /profile/edit_basics/7 → HTTP 302 → https://www\.geni\.com/"
                                                    r"error: You don't have permission to view this page"):
        await client.get("/profile/edit_basics/7")
