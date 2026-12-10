"""Transform Jira records into portable, integrity-checkable SRAC evidence."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .client import JiraClient

CORE_FIELDS = [
    "summary", "description", "issuetype", "project", "status", "priority",
    "labels", "components", "fixVersions", "versions", "assignee", "reporter",
    "creator", "created", "updated", "resolution", "duedate", "parent",
    "issuelinks", "attachment", "comment",
]


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def build_issue_evidence(
    issue: dict[str, Any],
    approval_field_names: list[str] | None = None,
    changelog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    fields = issue.get("fields") or {}
    approval_field_names = approval_field_names or []
    approval = {
        key: value for key, value in fields.items()
        if key in approval_field_names
        or key.lower() in {name.lower() for name in approval_field_names}
    }
    return {
        "schema": "https://srac-project.github.io/schemas/jira-evidence/v1",
        "source": {
            "system": "Atlassian Jira",
            "issue_id": str(issue.get("id", "")),
            "issue_key": issue.get("key"),
            "self": issue.get("self"),
            "project_key": (fields.get("project") or {}).get("key"),
            "project_id": (fields.get("project") or {}).get("id"),
        },
        "record": {
            "fields": fields,
            "approval_fields": approval,
            "changelog": changelog if changelog is not None else None,
        },
        "evidence_notes": {
            "read_only": True,
            "revision_semantics": (
                "Jira issue ID and key identify the source item. Jira does not expose "
                "a universal immutable issue revision; updated timestamp and exported "
                "changelog are retained as available revision context."
            ),
            "approval_semantics": (
                "Approval fields are copied as configured source fields. Their presence "
                "does not itself establish an SRAC safety approval or determination."
            ),
        },
    }


def export_evidence(
    client: JiraClient,
    output_dir: str | Path,
    jql: str,
    approval_field_names: list[str] | None = None,
    include_changelog: bool = False,
    page_size: int = 100,
) -> dict[str, Any]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    fields = list(CORE_FIELDS)
    for name in approval_field_names or []:
        if name not in fields:
            fields.append(name)

    manifest: dict[str, Any] = {
        "schema": "https://srac-project.github.io/schemas/jira-export-manifest/v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source_system": "Atlassian Jira Cloud REST API v3",
        "jql": jql,
        "read_only": True,
        "issue_count": 0,
        "issues": [],
    }
    for issue in client.search_issues(jql, fields, page_size):
        changelog = (
            client.get_changelog(issue["key"], page_size)
            if include_changelog and issue.get("key") else None
        )
        evidence = build_issue_evidence(issue, approval_field_names, changelog)
        payload = canonical_json(evidence)
        key = str(issue.get("key") or issue.get("id") or "unknown")
        safe_key = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        filename = f"{safe_key}.json"
        (output / filename).write_bytes(payload + b"\n")
        manifest["issues"].append({
            "issue_id": str(issue.get("id", "")),
            "issue_key": issue.get("key"),
            "file": filename,
            "sha256": sha256_bytes(payload),
        })
        manifest["issue_count"] += 1

    manifest_payload = canonical_json(manifest)
    (output / "manifest.json").write_bytes(manifest_payload + b"\n")
    return manifest
