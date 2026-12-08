"""Geni session management — cookie-jar extraction over CDP + on-disk storage. Multi-account.

geni.com's official `/api` is OAuth-only, but the web app's own endpoints accept the browser session.
The user logs in once in the Chromium launched by `geni-auth-browser`; we copy every geni.com cookie out
over the Chrome DevTools Protocol into `~/.geni-mcp/accounts/<account>/session.json`.
"""

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

import websockets
from curl_cffi import requests as curl_requests
from yarl import URL

from geni_mcp_server.auth_browser import BASE_DIR, devtools_port

logger = logging.getLogger(__name__)

CONFIG_FILE = BASE_DIR / "config.json"
GENI_DOMAIN = "geni.com"


_ACCOUNT_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class GeniNoSession(RuntimeError):
    pass


def _is_geni_domain(domain: str) -> bool:
    d = domain.lstrip(".").lower()
    return d == GENI_DOMAIN or d.endswith("." + GENI_DOMAIN)


def _load_config() -> dict:
    if not CONFIG_FILE.exists():
        return {}

    return json.loads(CONFIG_FILE.read_text())


def _save_config(config: dict) -> None:
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, indent=2))


def session_file(account: str) -> Path:
    if not _ACCOUNT_RE.match(account):
        raise ValueError(f"account name must match {_ACCOUNT_RE.pattern}, got {account!r}")
    return BASE_DIR / "accounts" / account / "session.json"


def _write_private(path: Path, text: str) -> None:
    """Session cookies are bearer credentials: owner-only dir + file (no-op beyond ACL defaults on Windows)."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def get_default_account() -> str | None:
    return _load_config().get("default")


async def _cdp_get_all_cookies(port: int) -> list[dict]:
    """Pull every cookie from the Chromium on `port` (Network.getAllCookies needs a page-level target)."""
    list_url = (URL("http://127.0.0.1") / "json").with_port(port)
    resp = await asyncio.to_thread(curl_requests.get, str(list_url), timeout=10)
    if not (pages := [p for p in resp.json() if p.get("type") == "page"]):
        raise GeniNoSession(f"No page targets on Chromium debug port {port} — run geni-auth-browser first.")

    page = next((p for p in pages if GENI_DOMAIN in p.get("url", "")), pages[0])
    async with websockets.connect(page["webSocketDebuggerUrl"], max_size=20 * 1024 * 1024) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Network.getAllCookies"}))
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("id") == 1:
                return msg.get("result", {}).get("cookies", [])


async def extract_session_from_browser_async(account: str, port: int | None = None) -> dict:
    """Copy the geni.com cookies out of the Chromium launched by geni-auth-browser. `port=None` = the port that
    browser recorded in its profile's DevToolsActivePort (it picks a random one)."""
    if port is None:
        try:
            port = devtools_port(account)
        except FileNotFoundError as e:
            raise GeniNoSession(str(e)) from e
    cookies = [
        {k: c[k] for k in ("name", "value", "domain", "path", "expires")}
        for c in await _cdp_get_all_cookies(port)
        if _is_geni_domain(c["domain"])
    ]
    if not cookies:
        raise GeniNoSession(
            f"No geni.com cookies on Chromium debug port {port} — log into www.geni.com in the "
            f"geni-auth-browser window first."
        )

    _write_private(session_file(account), json.dumps({"saved_at": int(time.time()), "cookies": cookies}, indent=2))

    config = _load_config()
    if account not in (accounts := config.setdefault("accounts", [])):
        accounts.append(account)
    config.setdefault("default", account)
    _save_config(config)

    logger.info("Saved %d geni.com cookies for account '%s'", len(cookies), account)
    return {"account": account, "num_cookies": len(cookies), "cookie_names": sorted(c["name"] for c in cookies)}


def extract_session_from_browser(account: str, port: int | None = None) -> dict:
    """Sync wrapper — CLI only; fails inside a running event loop."""
    return asyncio.run(extract_session_from_browser_async(account, port))


class GeniSession:
    """Saved cookie jar for one account."""

    def __init__(self, account: str) -> None:
        self.account = account
        self._data: dict | None = None
        self.reload()

    def reload(self) -> None:
        path = session_file(self.account)
        self._data = json.loads(path.read_text()) if path.exists() else None

    @property
    def is_authenticated(self) -> bool:
        return bool(self._data and self._data.get("cookies"))

    def cookies(self) -> list[dict]:
        """Saved cookies with their domain/path, so the HTTP client only ever sends them to geni.com."""
        if not self.is_authenticated:
            raise GeniNoSession(
                f"Account '{self.account}' has no saved session. Run geni-auth-browser, log into www.geni.com, "
                f"then call save_session_from_browser."
            )

        assert self._data is not None
        return self._data["cookies"]

    def status(self) -> dict:
        info: dict = {"account": self.account, "session_file": str(session_file(self.account)),
                      "has_session": self.is_authenticated}
        if self._data:
            info |= {"saved_at": self._data.get("saved_at"), "num_cookies": len(self._data.get("cookies", []))}
        return info
