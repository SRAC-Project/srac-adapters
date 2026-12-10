"""Local, synthetic Jira Cloud REST API for offline exporter validation.

This server binds to loopback by default, accepts only authenticated GET requests,
and rejects every write method. It contains fictional data only.
"""
from __future__ import annotations

import base64
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def synthetic_issues() -> list[dict]:
    """Return deterministic fictional Jira issue records."""
    return [
        {
            "id": "90001",
            "key": "SAFE-1",
            "self": "http://127.0.0.1:8765/rest/api/3/issue/90001",
            "fields": {
                "summary": "Synthetic safety requirement for braking controller",
                "description": {"type": "doc", "version": 1, "content": []},
                "issuetype": {"id": "10001", "name": "Story"},
                "project": {"id": "900", "key": "SAFE", "name": "Synthetic Safety Project"},
                "status": {"name": "In Review", "statusCategory": {"key": "indeterminate"}},
                "priority": {"name": "High"},
                "labels": ["synthetic", "srac-validation"],
                "components": [{"id": "11", "name": "Braking"}],
                "assignee": {"displayName": "Alex Example", "accountId": "synthetic-user-1"},
                "reporter": {"displayName": "Taylor Example", "accountId": "synthetic-user-2"},
                "created": "2026-01-10T09:00:00.000+0000",
                "updated": "2026-02-12T12:30:00.000+0000",
                "customfield_10042": {"value": "Approved", "id": "1"},
                "issuelinks": [],
            },
        },
        {
            "id": "90002",
            "key": "SAFE-2",
            "self": "http://127.0.0.1:8765/rest/api/3/issue/90002",
            "fields": {
                "summary": "Synthetic verification evidence review",
                "description": "Fictional record for offline testing; not an actual safety approval.",
                "issuetype": {"id": "10002", "name": "Task"},
                "project": {"id": "900", "key": "SAFE", "name": "Synthetic Safety Project"},
                "status": {"name": "Open", "statusCategory": {"key": "new"}},
                "priority": {"name": "Medium"},
                "labels": ["synthetic"],
                "components": [{"id": "12", "name": "Verification"}],
                "assignee": None,
                "reporter": {"displayName": "Taylor Example", "accountId": "synthetic-user-2"},
                "created": "2026-01-11T10:00:00.000+0000",
                "updated": "2026-02-13T13:30:00.000+0000",
                "customfield_10042": None,
                "issuelinks": [],
            },
        },
    ]


def synthetic_changelogs() -> dict[str, list[dict]]:
    return {
        "SAFE-1": [
            {"id": "7001", "author": {"displayName": "Alex Example"},
             "created": "2026-02-11T11:00:00.000+0000",
             "items": [{"field": "status", "fromString": "Open", "toString": "In Review"}]},
            {"id": "7002", "author": {"displayName": "Taylor Example"},
             "created": "2026-02-12T12:00:00.000+0000",
             "items": [{"field": "customfield_10042", "fromString": "Pending", "toString": "Approved"}]},
        ],
        "SAFE-2": [
            {"id": "7003", "author": {"displayName": "Taylor Example"},
             "created": "2026-02-13T13:00:00.000+0000",
             "items": [{"field": "status", "fromString": "Open", "toString": "Open"}]},
        ],
    }


class SyntheticJiraHandler(BaseHTTPRequestHandler):
    server_version = "SyntheticJira/1.0"

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        expected = f"{os.getenv('SRAC_MOCK_JIRA_USER', 'demo@example.invalid')}:{os.getenv('SRAC_MOCK_JIRA_TOKEN', 'demo-token')}"
        expected_header = "Basic " + base64.b64encode(expected.encode()).decode()
        if self.headers.get("Authorization") != expected_header:
            self._json(401, {"errorMessages": ["Synthetic server authentication failed"]})
            return

        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/rest/api/3/search/jql":
            issues = synthetic_issues()
            token = query.get("nextPageToken", [None])[0]
            page = issues[1:2] if token == "page-2" else issues[:1]
            is_last = token == "page-2"
            payload = {"issues": page, "isLast": is_last}
            if not is_last:
                payload["nextPageToken"] = "page-2"
            self._json(200, payload)
            return

        prefix = "/rest/api/3/issue/"
        suffix = "/changelog"
        if parsed.path.startswith(prefix) and parsed.path.endswith(suffix):
            issue_key = parsed.path[len(prefix):-len(suffix)]
            all_items = synthetic_changelogs().get(issue_key)
            if all_items is None:
                self._json(404, {"errorMessages": ["Issue not found"]})
                return
            start = int(query.get("startAt", ["0"])[0])
            size = int(query.get("maxResults", ["100"])[0])
            items = all_items[start:start + size]
            self._json(200, {
                "startAt": start,
                "maxResults": size,
                "total": len(all_items),
                "isLast": start + len(items) >= len(all_items),
                "values": items,
            })
            return

        self._json(404, {"errorMessages": ["Unknown synthetic Jira endpoint"]})

    def do_POST(self) -> None:  # noqa: N802
        self._json(405, {"error": "Read-only synthetic server: writes are disabled"})

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST

    def log_message(self, _format: str, *_args) -> None:
        return


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    """Create the local synthetic server; it is not intended for network exposure."""
    return ThreadingHTTPServer((host, port), SyntheticJiraHandler)


def main() -> None:
    host = os.getenv("SRAC_MOCK_JIRA_HOST", "127.0.0.1")
    port = int(os.getenv("SRAC_MOCK_JIRA_PORT", "8765"))
    server = create_server(host, port)
    print(f"Synthetic Jira API listening on http://{host}:{port} (GET-only)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
