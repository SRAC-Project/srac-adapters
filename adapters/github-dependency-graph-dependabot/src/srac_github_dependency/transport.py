"""HTTPS transport with credential stripping on cross-origin redirects."""
from __future__ import annotations

import urllib.parse
import urllib.request


def _origin(url: str) -> tuple[str, str]:
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme.lower(), parsed.netloc.lower()


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Preserve credentials only when a redirect remains on the same origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            from urllib.error import HTTPError
            raise HTTPError(req.full_url, code, "Refusing non-HTTPS redirect", headers, fp)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and _origin(req.full_url) != _origin(newurl):
            for header in ("Authorization", "Proxy-Authorization", "Cookie", "Cookie2"):
                redirected.remove_header(header)
        return redirected


def safe_urlopen(request: urllib.request.Request, timeout: int = 30):
    opener = urllib.request.build_opener(SafeRedirectHandler())
    return opener.open(request, timeout=timeout)
