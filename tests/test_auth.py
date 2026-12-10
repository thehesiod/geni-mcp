import pytest

from geni_mcp_server import auth_browser
from geni_mcp_server.auth import GeniNoSession, _is_geni_domain, extract_session_from_browser_async, session_file


@pytest.mark.parametrize(("domain", "ok"), [
    ("www.geni.com", True), (".geni.com", True), ("geni.com", True),
    ("evilgeni.com", False), ("geni.com.evil.net", False), (".notgeni.com", False),
])
async def test_cookie_domain_filter(domain: str, ok: bool) -> None:
    assert _is_geni_domain(domain) is ok


@pytest.mark.parametrize("account", ["../x", "a/b", "", "x" * 65])
async def test_account_names_cannot_escape_store(account: str) -> None:
    with pytest.raises(ValueError):
        session_file(account)


async def test_devtools_port_from_profile(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_browser, "BASE_DIR", tmp_path)
    with pytest.raises(GeniNoSession, match="start geni-auth-browser acct first"):
        await extract_session_from_browser_async("acct")
    profile = tmp_path / "chrome-profiles" / "acct"
    profile.mkdir(parents=True)
    (profile / "DevToolsActivePort").write_text("51234\n/devtools/browser/abc\n")
    assert auth_browser.devtools_port("acct") == 51234
