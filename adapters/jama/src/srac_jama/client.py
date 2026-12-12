"""GET-only REST client. Never follows redirects or server-provided paging URLs."""
from __future__ import annotations

import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class JamaError(ValueError):
    """Retrieval or evidence validation failed."""


def positive_id(value):
    text = str(value)
    if not text.isascii() or not text.isdigit() or int(text) < 1:
        raise JamaError("Expected a positive numeric Jama ID")
    return text


def instance_url(value):
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username
            or parts.password or parts.query or parts.fragment):
        raise JamaError("Instance must be an HTTPS URL without credentials, query or fragment")
    if any(p in (".", "..") for p in parts.path.split("/")) or "%" in parts.path:
        raise JamaError("Invalid instance path")
    return value.rstrip("/")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class JamaClient:
    def __init__(self, instance, token, page_size=50, timeout=30, retries=3):
        self.instance = instance_url(instance)
        if not token or any(c in token for c in "\r\n"):
            raise JamaError("A bearer token is required")
        if type(page_size) is not int or not 1 <= page_size <= 50:
            raise JamaError("page_size must be between 1 and 50")
        if not math.isfinite(timeout) or timeout <= 0 or not 0 <= retries <= 5:
            raise JamaError("Invalid timeout or retry limit")
        self.page_size, self.timeout, self.retries = page_size, timeout, retries
        self._token = token
        self._opener = build_opener(NoRedirect())

    def get(self, path, params=None):
        if not path or path.startswith("/") or any(c in path for c in (":", "?", "#", "%", "\\")):
            raise JamaError("Expected a relative API path")
        if any(p in (".", "..") for p in path.split("/")):
            raise JamaError("Invalid API path")
        url = self.instance + "/rest/v1/" + path
        if params:
            url += "?" + urlencode(params, doseq=True)
        req = Request(url, headers={"Accept": "application/json",
                      "Authorization": "Bearer " + self._token}, method="GET")
        for attempt in range(self.retries + 1):
            try:
                with self._opener.open(req, timeout=self.timeout) as response:
                    payload = json.load(response)
                if not isinstance(payload, dict) or "data" not in payload:
                    raise JamaError("Malformed Jama response: missing data")
                return payload
            except HTTPError as error:
                if error.code in (429, 502, 503, 504) and attempt < self.retries:
                    retry = error.headers.get("Retry-After", "")
                    delay = min(int(retry), 30) if retry.isdigit() else 2 ** attempt
                    error.close()
                    time.sleep(delay)
                    continue
                status = error.code
                error.close()
                raise JamaError(f"Jama GET {path} failed with HTTP {status}") from None
            except (URLError, OSError):
                raise JamaError(f"Jama GET {path} failed: connection or TLS error") from None
            except (json.JSONDecodeError, UnicodeError):
                raise JamaError(f"Jama GET {path} returned invalid JSON") from None

    def one(self, path):
        data = self.get(path)["data"]
        if not isinstance(data, dict):
            raise JamaError("Expected a Jama object")
        return data

    def all(self, path, params=None):
        """Require count-bearing offset metadata; reject truncated/looping responses."""
        start, total, result = 0, None, []
        while True:
            page = self.get(path, {**(params or {}), "startAt": start,
                                  "maxResults": self.page_size})
            rows = page["data"]
            info = page.get("meta", {}).get("pageInfo", {})
            count, available, offset = (info.get(k) for k in ("resultCount", "totalResults", "startIndex"))
            if (not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows)
                    or any(type(v) is not int for v in (count, available, offset))
                    or count != len(rows) or offset != start or available < 0
                    or start + count > available or (total is not None and total != available)):
                raise JamaError("Inconsistent pagination; export rejected")
            total = available
            result.extend(rows)
            start += count
            if start == total:
                return result
            if count == 0:
                raise JamaError("Pagination made no progress; export rejected")
