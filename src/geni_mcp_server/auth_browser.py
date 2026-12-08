"""Launch Chromium with remote debugging so the Geni MCP can extract the session after login.

Usage: `geni-auth-browser [account]` (console script).

The browser uses a persistent profile dir per account, so the login survives between launches.
After logging into www.geni.com, call the `save_session_from_browser` MCP tool (or
`geni-mcp-server --extract-session <account>`) to copy the session into the MCP's store.
"""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_PORT = 9229
BASE_DIR = Path.home() / ".geni-mcp"
LOGIN_URL = "https://www.geni.com/login"


def _profile_dir(account: str) -> Path:
    return BASE_DIR / "chrome-profiles" / account


def find_chromium() -> str | None:
    if env := os.environ.get("GENI_MCP_CHROMIUM"):
        if Path(env).exists():
            return env

    home = Path.home()
    candidates: list[Path] = [
        home / "Downloads" / "chrome-win" / "chrome-win" / "chrome.exe",
        home / "Downloads" / "chrome-win" / "chrome.exe",
    ]

    system = platform.system()
    if system == "Darwin":
        candidates += [
            Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        ]
    elif system == "Windows":
        for env_var in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            if base := os.environ.get(env_var):
                candidates += [
                    Path(base) / "Chromium" / "Application" / "chrome.exe",
                    Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe",
                ]

    for path in candidates:
        if path.exists():
            return str(path)

    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        if path := shutil.which(name):
            return path

    return None


def main() -> int:
    account = "default"
    port = int(os.environ.get("GENI_AUTH_PORT", DEFAULT_PORT))
    args = sys.argv[1:]
    if args and not args[0].startswith("--"):
        account = args[0]

    profile = _profile_dir(account)
    profile.mkdir(parents=True, exist_ok=True)

    if (chromium := find_chromium()) is None:
        print(
            "Chromium/Chrome not found. Set GENI_MCP_CHROMIUM=<path>, or install Chromium "
            "(https://download-chromium.appspot.com/) or Google Chrome.",
            file=sys.stderr,
        )
        return 1

    print(f"Launching {chromium}")
    print(f"  --remote-debugging-port={port}")
    print(f"  --user-data-dir={profile}")
    print()
    print(f"Log into www.geni.com in the browser window (account profile '{account}'),")
    print("then call save_session_from_browser to copy the session into the MCP store.")
    print()

    return subprocess.call([
        chromium,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        LOGIN_URL,
    ])


if __name__ == "__main__":
    sys.exit(main())
