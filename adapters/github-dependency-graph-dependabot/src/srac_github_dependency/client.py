"""Minimal standard-library GitHub REST client; source operations are read-only."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .transport import safe_urlopen


class GitHubAPIError(RuntimeError):
    """Raised when GitHub returns an unsuccessful API response."""


class GitHubClient:
    def __init__(self, token: str | None = None, api_url: str = "https://api.github.com",
                 timeout: int = 30, retries: int = 3, poll_interval: float = 2.0,
                 max_polls: int = 30, api_version: str = "2026-03-10"):
        self.token = token or os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
        self.api_url = api_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.poll_interval = poll_interval
        self.max_polls = max_polls
        self.api_version = api_version
        parsed = urllib.parse.urlsplit(self.api_url)
        if (parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password
                or parsed.query or parsed.fragment):
            raise ValueError("GitHub API URL must be an absolute HTTPS URL without embedded credentials, query, or fragment")
        self._api_origin = (parsed.scheme, parsed.netloc)

    def _request(self, url: str, accept: str = "application/vnd.github+json") -> tuple[int, object, dict]:
        parsed = urllib.parse.urlsplit(url)
        if (parsed.scheme, parsed.netloc) == self._api_origin:
            authorization = self.token
        else:
            # GitHub's SBOM download URL can redirect to temporary object storage.
            # Never forward a GitHub bearer token to a different origin.
            authorization = None
        if parsed.scheme != "https":
            raise GitHubAPIError("Refusing non-HTTPS API or report URL")
        headers = {
            "Accept": accept,
            "X-GitHub-Api-Version": self.api_version,
            "User-Agent": "SRAC-GitHub-Dependency-Adapter/0.1.0",
        }
        if authorization:
            headers["Authorization"] = f"Bearer {authorization}"
        request = urllib.request.Request(url, headers=headers, method="GET")
        last_error = None
        for attempt in range(self.retries + 1):
            try:
                with safe_urlopen(request, timeout=self.timeout) as response:
                    body = response.read()
                    content_type = response.headers.get("Content-Type", "")
                    if "json" in content_type or body[:1] in (b"{", b"["):
                        return response.status, json.loads(body.decode("utf-8")), dict(response.headers.items())
                    return response.status, body, dict(response.headers.items())
            except urllib.error.HTTPError as exc:
                if exc.code == 202:
                    return 202, None, dict(exc.headers.items())
                if exc.code in (429, 502, 503, 504) and attempt < self.retries:
                    retry_after = exc.headers.get("Retry-After")
                    time.sleep(min(float(retry_after) if retry_after else 2 ** attempt, 30))
                    last_error = exc
                    continue
                detail = exc.read().decode("utf-8", errors="replace")[:1000]
                raise GitHubAPIError(f"GitHub API returned HTTP {exc.code}: {detail}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 10))
                    continue
        raise GitHubAPIError(f"GitHub API request failed: {last_error}") from last_error

    def get_json(self, path_or_url: str) -> object:
        url = path_or_url if path_or_url.startswith("https://") else self.api_url + path_or_url
        status, payload, _ = self._request(url)
        if status != 200:
            raise GitHubAPIError(f"Expected HTTP 200; received {status}")
        return payload

    def repository(self, owner: str, repo: str) -> dict:
        return self.get_json(f"/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}")

    def dependabot_alerts(self, owner: str, repo: str, state: str = "all") -> list[dict]:
        """Follow GitHub's Link-header pagination; no state parameter requests all states."""
        params = {"per_page": 100}
        if state != "all":
            params["state"] = state
        url = f"{self.api_url}/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}/dependabot/alerts?{urllib.parse.urlencode(params)}"
        items: list[dict] = []
        visited: set[str] = set()
        while url:
            if url in visited:
                raise GitHubAPIError("Dependabot pagination returned a repeated next URL")
            visited.add(url)
            status, payload, headers = self._request(url)
            if status != 200 or not isinstance(payload, list):
                raise GitHubAPIError(f"Unexpected Dependabot alerts response: HTTP {status}")
            items.extend(payload)
            link = headers.get("Link", "")
            next_match = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = next_match.group(1) if next_match else ""
        return items

    def sbom(self, owner: str, repo: str) -> dict:
        """Request GitHub's asynchronous SPDX report and retrieve its temporary download."""
        generation_url = (
            f"/repos/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}"
            "/dependency-graph/sbom/generate-report"
        )
        status, generated, _ = self._request(self.api_url + generation_url)
        if status != 201 or not isinstance(generated, dict):
            raise GitHubAPIError(f"SBOM generation failed: expected HTTP 201, received {status}")
        report_url = generated.get("sbom_url")
        if not isinstance(report_url, str):
            raise GitHubAPIError("SBOM generation response did not contain sbom_url")
        report_parts = urllib.parse.urlsplit(report_url)
        if (report_parts.scheme, report_parts.netloc) != self._api_origin:
            raise GitHubAPIError("SBOM report URL is not on the configured GitHub API origin")
        for _ in range(self.max_polls):
            status, payload, _headers = self._request(report_url)
            if status == 202:
                time.sleep(self.poll_interval)
                continue
            if status == 200 and isinstance(payload, dict):
                sbom = payload.get("sbom", payload)
                if isinstance(sbom, dict) and sbom.get("spdxVersion"):
                    return sbom
                raise GitHubAPIError("SBOM response did not contain an SPDX document")
            if status == 200 and isinstance(payload, bytes):
                try:
                    parsed = json.loads(payload.decode("utf-8"))
                    sbom = parsed.get("sbom", parsed)
                    if isinstance(sbom, dict) and sbom.get("spdxVersion"):
                        return sbom
                except (UnicodeDecodeError, json.JSONDecodeError):
                    pass
                raise GitHubAPIError("Downloaded SBOM was not valid SPDX JSON")
            raise GitHubAPIError(f"Unexpected SBOM fetch response: HTTP {status}")
        raise GitHubAPIError("Timed out waiting for GitHub to generate the SBOM")
