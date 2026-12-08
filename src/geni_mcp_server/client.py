"""geni.com web-app HTTP client: cookie auth, Chrome TLS impersonation, shared rate limits, 429 handling."""

import logging
import re
import time
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from curl_cffi import CurlMime
from curl_cffi.requests import AsyncSession, Cookies, Response
from mcp.server.mcpserver.exceptions import ToolError
from tenacity import AsyncRetrying, RetryCallState, retry_if_exception_type, stop_after_attempt
from yarl import URL

from geni_mcp_server.auth import GeniSession
from geni_mcp_server.forms import HtmlForm, parse_form
from geni_mcp_server.ratelimit import READ, WRITE, SharedRateLimiter

logger = logging.getLogger(__name__)

BASE_URL = URL("https://www.geni.com")
_IMPERSONATE = "chrome"
_MAX_REDIRECTS = 3
_ALLOWED_HOSTS = {"www.geni.com", "geni.com"}
_CSRF_RE = re.compile(r'Tr8n\.csrfToken = "([^"]+)"')
_USER_ID_RE = re.compile(r'G\.User = \{[^}]*?\buser_id\s*:\s*"(\d+)"')  # account's internal user id (not its profile id)
_MAX_429_ATTEMPTS = 3
_DEFAULT_RETRY_AFTER = 60.0
# Edit forms are re-used between a dry run and the approved write so the approval costs no extra read.
FORM_CACHE_TTL = 300.0


class GeniAuthExpired(ToolError):
    pass


class GeniRateLimited(ToolError):
    def __init__(self, retry_after: float, url: str) -> None:
        super().__init__(f"geni.com 429 on {url} (Retry-After {retry_after:g}s)")
        self.retry_after = retry_after


class GeniHTTPError(ToolError):
    pass


class GeniNotFound(GeniHTTPError):
    """HTTP 404 from `download`."""


class GeniPermissionDenied(GeniHTTPError):
    """Geni redirected to its /error page (e.g. "You don't have permission to view this page")."""


def _error_page_message(html: str) -> str:
    box = BeautifulSoup(html, "html.parser").select_one("#errorExplanation")
    if box is None:
        return "(no message on Geni's error page)"

    if h1 := box.find("h1"):
        h1.extract()
    return " ".join(box.get_text(" ", strip=True).split()) or "(empty error message)"


def _retry_after_wait(retry_state: RetryCallState) -> float:
    assert retry_state.outcome is not None
    exc = retry_state.outcome.exception()
    assert isinstance(exc, GeniRateLimited), exc
    return exc.retry_after


def _is_login_redirect(location: str) -> bool:
    return "/login" in URL(location).path


class GeniClient:
    def __init__(self, session: GeniSession, limiter: SharedRateLimiter) -> None:
        self._session = session
        self._limiter = limiter
        self._http: AsyncSession | None = None
        self._form_cache: dict[str, tuple[float, str]] = {}
        self._csrf: str | None = None
        self._user_id: str | None = None

    def _client(self) -> AsyncSession:
        if self._http is None:
            jar = Cookies()
            for c in self._session.cookies():
                jar.set(c["name"], c["value"], domain=c["domain"], path=c.get("path") or "/")
            self._http = AsyncSession(
                impersonate=_IMPERSONATE,
                cookies=jar,
                timeout=60,
                headers={"referer": str(BASE_URL) + "/"},
            )
        return self._http

    async def close(self) -> None:
        if self._http is not None:
            await self._http.close()
            self._http = None

    @property
    def limiter(self) -> SharedRateLimiter:
        return self._limiter

    async def _send(self, bucket: str, method: str, url: str, **kwargs: Any) -> Response:
        """One HTTP request, rate-limited; on 429 record the penalty for all processes and retry after it."""
        async for attempt in AsyncRetrying(
            retry=retry_if_exception_type(GeniRateLimited),
            wait=_retry_after_wait,
            stop=stop_after_attempt(_MAX_429_ATTEMPTS),
            before_sleep=lambda rs: logger.warning("%s", rs.outcome.exception()),
            reraise=True,
        ):
            with attempt:
                await self._limiter.acquire(bucket)
                resp = await self._client().request(method, url, allow_redirects=False, **kwargs)
                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after") or _DEFAULT_RETRY_AFTER)
                    await self._limiter.block_for(retry_after)
                    raise GeniRateLimited(retry_after, url)
        return resp

    def _check_auth(self, resp: Response) -> None:
        if resp.status_code in (301, 302, 303) and _is_login_redirect(resp.headers.get("location", "")):
            raise GeniAuthExpired(
                "geni.com redirected to the login page — the saved session expired. Log into www.geni.com in the "
                "geni-auth-browser window, then call save_session_from_browser."
            )

    async def get(self, path: str, params: dict[str, str] | None = None) -> tuple[str, str]:
        """GET an HTML page, following redirects manually so each hop takes its own read slot.

        Returns (final_url, html).
        """
        url = str(BASE_URL.join(URL(path)))
        hops: list[str] = []
        for _ in range(_MAX_REDIRECTS + 1):
            resp = await self._send(READ, "GET", url, params=params)
            self._check_auth(resp)
            if resp.status_code not in (301, 302, 303, 307, 308):
                break
            hops.append(f"HTTP {resp.status_code} → {resp.headers['location']}")
            target = URL(url).join(URL(resp.headers["location"]))
            if target.scheme != "https" or target.host not in _ALLOWED_HOSTS:
                raise GeniHTTPError(f"refusing to follow redirect off geni.com: {target}")
            url, params = str(target), None
        else:
            raise GeniHTTPError(f"too many redirects fetching {path}")

        if resp.status_code != 200:
            raise GeniHTTPError(f"GET {url} → HTTP {resp.status_code}")
        if URL(url).path == "/error":
            # Geni answers forbidden pages (e.g. edit forms of profiles you don't manage) with 302 → /error + 200.
            raise GeniPermissionDenied(f"GET {path} → {', '.join(hops) or 'error page'}: "
                                       f"{_error_page_message(resp.text)}")
        if m := _CSRF_RE.search(resp.text):
            self._csrf = m.group(1)  # session-wide Rails token; remember it so form-less POSTs cost no extra read
        if m := _USER_ID_RE.search(resp.text):
            self._user_id = m.group(1)
        return url, resp.text

    async def download(self, path: str) -> Response:
        """GET a file (bytes in `.content`) in the read bucket; no redirects; anything but 200 is an error."""
        url = str(BASE_URL.join(URL(path)))
        resp = await self._send(READ, "GET", url)
        self._check_auth(resp)
        if resp.status_code == 404:
            raise GeniNotFound(f"GET {url} → HTTP 404: {resp.text[:300]}")
        if resp.status_code != 200:
            raise GeniHTTPError(f"GET {url} → HTTP {resp.status_code}: {resp.text[:300]}")
        return resp

    async def csrf_token(self) -> str:
        """The session's authenticity_token (from any page already fetched, else one cheap page read)."""
        if self._csrf is None:
            await self.get("/account_settings/profile_privacy")
        if self._csrf is None:
            raise GeniHTTPError("could not find Geni's authenticity_token (Tr8n.csrfToken) on the page")
        return self._csrf

    async def user_id(self) -> str:
        """The account's internal user id (`G.User.user_id` in every full page — differs from its profile id)."""
        if self._user_id is None:
            await self.get("/account_settings/profile_privacy")
        if self._user_id is None:
            raise GeniHTTPError("could not find Geni's user id (G.User.user_id) on the page")
        return self._user_id

    async def get_form_html(self, path: str) -> str:
        """HTML of an edit-form page, cached briefly so a read, a dry run and the approved write share one GET."""
        if (hit := self._form_cache.get(path)) and time.monotonic() - hit[0] < FORM_CACHE_TTL:
            return hit[1]

        _, html = await self.get(path)
        self._form_cache[path] = (time.monotonic(), html)
        return html

    async def get_form(self, path: str, **selector: str) -> HtmlForm:
        return parse_form(await self.get_form_html(path), **selector)

    def invalidate_form(self, path: str) -> None:
        self._form_cache.pop(path, None)

    async def post_multipart(self, path: str, fields: list[tuple[str, str]],
                             files: list[tuple[str, Path, str]]) -> Response:
        """POST multipart/form-data (file uploads) with redirects disabled; `files` = (field, local path, mime type).
        Geni's upload forms answer 302 to an `upload_response` page on success."""
        url = str(BASE_URL.join(URL(path)))
        mime = CurlMime()
        for name, value in fields:
            mime.addpart(name=name, data=value.encode())
        for name, local_path, content_type in files:
            mime.addpart(name=name, filename=local_path.name, content_type=content_type, local_path=local_path)
        try:
            resp = await self._send(WRITE, "POST", url, multipart=mime, headers={"origin": str(BASE_URL)})
        finally:
            mime.close()
        self._check_auth(resp)
        if resp.status_code not in (200, 201, 302, 303):
            raise GeniHTTPError(f"POST {url} → HTTP {resp.status_code}: {resp.text[:300]}")
        return resp

    async def post_form(self, path: str, pairs: list[tuple[str, str]], *, accept_json: bool = False) -> Response:
        """POST a urlencoded form with redirects disabled (a 302 is Geni's success signal for edit forms).

        Not following the redirect saves a read slot. Raises on anything other than 2xx/302.
        """
        url = str(BASE_URL.join(URL(path)))
        headers = {"content-type": "application/x-www-form-urlencoded; charset=UTF-8", "origin": str(BASE_URL)}
        if accept_json:
            headers |= {"accept": "application/json, text/javascript, */*; q=0.01", "x-requested-with": "XMLHttpRequest"}
        resp = await self._send(WRITE, "POST", url, data=pairs, headers=headers)
        self._check_auth(resp)
        if resp.status_code in (302, 303) and URL(resp.headers.get("location", "")).path == "/error":
            raise GeniPermissionDenied(f"POST {path} → HTTP {resp.status_code} → /error: Geni refused the save "
                                       f"(no permission to edit)")
        if resp.status_code not in (200, 201, 302, 303):
            raise GeniHTTPError(f"POST {url} → HTTP {resp.status_code}: {resp.text[:300]}")
        return resp
