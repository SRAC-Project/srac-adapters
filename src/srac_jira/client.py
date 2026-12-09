"""Minimal read-only Jira Cloud REST API v3 client."""
from __future__ import annotations

from typing import Any, Iterator
from urllib.parse import quote

import requests
from requests.auth import HTTPBasicAuth


class JiraApiError(RuntimeError):
    """Raised when Jira returns an unsuccessful response."""


class JiraClient:
    def __init__(
        self,
        base_url: str,
        email: str,
        api_token: str,
        timeout: int = 30,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.auth = HTTPBasicAuth(email, api_token)
        self.session.headers.update({
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "SRAC-Jira-Evidence-Exporter/0.1.0",
        })

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        # Deliberately GET-only: this exporter never changes Jira data.
        response = self.session.get(
            f"{self.base_url}{path}", params=params, timeout=self.timeout
        )
        if not response.ok:
            detail = response.text[:1000]
            raise JiraApiError(
                f"Jira GET {path} failed ({response.status_code}): {detail}"
            )
        return response.json()

    def search_issues(
        self, jql: str, fields: list[str], page_size: int = 100
    ) -> Iterator[dict[str, Any]]:
        token: str | None = None
        while True:
            params: dict[str, Any] = {
                "jql": jql,
                "maxResults": page_size,
                "fields": ",".join(fields),
            }
            if token:
                params["nextPageToken"] = token
            page = self._get("/rest/api/3/search/jql", params)
            yield from page.get("issues", [])
            token = page.get("nextPageToken")
            if not token or page.get("isLast") is True:
                break

    def get_changelog(self, issue_key: str, page_size: int = 100) -> list[dict[str, Any]]:
        start_at = 0
        all_items: list[dict[str, Any]] = []
        safe_key = quote(issue_key, safe="")
        while True:
            page = self._get(
                f"/rest/api/3/issue/{safe_key}/changelog",
                {"startAt": start_at, "maxResults": page_size},
            )
            items = page.get("values", [])
            all_items.extend(items)
            start_at += len(items)
            total = page.get("total")
            if not items or page.get("isLast") is True:
                break
            if total is not None and start_at >= total:
                break
        return all_items
