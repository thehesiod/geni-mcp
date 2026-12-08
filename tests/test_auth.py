import pytest

from geni_mcp_server.auth import _is_geni_domain, session_file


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
