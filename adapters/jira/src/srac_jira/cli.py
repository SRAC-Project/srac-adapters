"""Command-line interface."""
from __future__ import annotations

import argparse
import os
import sys

from .client import JiraApiError, JiraClient
from .exporter import export_evidence


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export Jira issue evidence as read-only SRAC JSON records."
    )
    parser.add_argument("--output", default="exports", help="Output directory (default: exports)")
    parser.add_argument("--jql", default=os.getenv("JIRA_JQL", "ORDER BY key"))
    parser.add_argument("--include-changelog", action="store_true", default=None)
    args = parser.parse_args()

    base_url = os.getenv("JIRA_BASE_URL")
    email = os.getenv("JIRA_EMAIL")
    token = os.getenv("JIRA_API_TOKEN")
    if not all([base_url, email, token]):
        parser.error("Set JIRA_BASE_URL, JIRA_EMAIL, and JIRA_API_TOKEN.")

    approval_fields = [
        item.strip() for item in os.getenv("JIRA_APPROVAL_FIELDS", "").split(",")
        if item.strip()
    ]
    include_changelog = (
        args.include_changelog
        if args.include_changelog is not None
        else os.getenv("JIRA_INCLUDE_CHANGELOG", "false").lower() in {"1", "true", "yes"}
    )
    try:
        client = JiraClient(
            base_url, email, token,
            timeout=int(os.getenv("JIRA_TIMEOUT", "30")),
        )
        manifest = export_evidence(
            client,
            args.output,
            args.jql,
            approval_fields,
            include_changelog,
            int(os.getenv("JIRA_PAGE_SIZE", "100")),
        )
    except (JiraApiError, ValueError, OSError) as exc:
        print(f"Export failed: {exc}", file=sys.stderr)
        return 1

    print(f"Exported {manifest['issue_count']} issues to {args.output}")
    print(f"Manifest: {args.output}/manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
