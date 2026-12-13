"""Optional GitHub App installation-token authentication for the read-only exporter."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import urllib.parse
from pathlib import Path

from .transport import safe_urlopen


class GitHubAuthError(RuntimeError):
    """Raised when GitHub App credentials cannot be exchanged for an installation token."""


def resolve_token(api_url: str, api_version: str = "2026-03-10") -> str | None:
    """Prefer an explicitly supplied token; otherwise mint a short-lived App token.

    GitHub App mode requires the optional PyJWT[crypto] extra and these environment
    variables: GITHUB_APP_ID, GITHUB_APP_INSTALLATION_ID, GITHUB_APP_PRIVATE_KEY_PATH.
    """
    parsed_api_url = urllib.parse.urlsplit(api_url)
    if parsed_api_url.scheme.lower() != "https" or not parsed_api_url.netloc or parsed_api_url.username or parsed_api_url.password:
        raise GitHubAuthError("GitHub API base URL must be an absolute HTTPS URL without embedded credentials")
    explicit = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if explicit:
        return explicit
    app_values = {
        "GITHUB_APP_ID": os.getenv("GITHUB_APP_ID"),
        "GITHUB_APP_INSTALLATION_ID": os.getenv("GITHUB_APP_INSTALLATION_ID"),
        "GITHUB_APP_PRIVATE_KEY_PATH": os.getenv("GITHUB_APP_PRIVATE_KEY_PATH"),
    }
    if not any(app_values.values()):
        return None
    missing = [key for key, value in app_values.items() if not value]
    if missing:
        raise GitHubAuthError("GitHub App authentication is incomplete; missing " + ", ".join(missing))
    try:
        import jwt
    except ImportError as exc:
        raise GitHubAuthError("Install the optional App-auth extra: pip install '.[app-auth]'") from exc
    try:
        private_key = Path(app_values["GITHUB_APP_PRIVATE_KEY_PATH"]).expanduser().read_text(encoding="utf-8")
        now = int(time.time())
        app_jwt = jwt.encode(
            {"iat": now - 60, "exp": now + 540, "iss": app_values["GITHUB_APP_ID"]},
            private_key,
            algorithm="RS256",
        )
    except (OSError, ValueError) as exc:
        raise GitHubAuthError(f"Cannot load GitHub App private key: {exc}") from exc

    url = (
        api_url.rstrip("/") + "/app/installations/"
        + app_values["GITHUB_APP_INSTALLATION_ID"] + "/access_tokens"
    )
    request = urllib.request.Request(
        url,
        data=b"{}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {app_jwt}",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": api_version,
            "User-Agent": "SRAC-GitHub-Dependency-Adapter/0.1.0",
        },
        method="POST",
    )
    try:
        with safe_urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        raise GitHubAuthError(f"GitHub App installation-token exchange failed: {exc}") from exc
    token = payload.get("token") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise GitHubAuthError("GitHub App token response did not contain a token")
    return token
