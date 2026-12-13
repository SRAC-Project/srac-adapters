"""Command-line interface for the SRAC GitHub evidence exporter."""
from __future__ import annotations

import argparse
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .client import GitHubAPIError, GitHubClient
from .normalize import correlate_alerts, normalize_spdx
from .package import verify_package, write_package


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="srac-github-dependency",
        description="Export GitHub Dependency Graph and Dependabot evidence for SRAC (read-only).")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export", help="Create a new evidence package")
    export.add_argument("--repository", required=True, help="GitHub repository in OWNER/REPO form")
    export.add_argument("--ref", help="Optional commit or ref captured as context; does not pin repository-level SBOM or alert snapshot")
    export.add_argument("--output", required=True, help="New output directory; existing directories are never overwritten")
    export.add_argument("--alerts-state", choices=("open", "dismissed", "fixed", "auto_dismissed", "all"), default="all")
    export.add_argument("--no-sbom", action="store_true", help="Skip SBOM generation")
    export.add_argument("--no-alerts", action="store_true", help="Skip Dependabot alerts")
    export.add_argument("--api-url", default="https://api.github.com", help=argparse.SUPPRESS)
    verify = sub.add_parser("verify", help="Verify package file hashes")
    verify.add_argument("package")
    return parser


def export(args: argparse.Namespace) -> Path:
    parts = args.repository.split("/")
    if len(parts) != 2 or not all(parts):
        raise ValueError("--repository must be OWNER/REPO")
    owner, repo = parts
    client = GitHubClient(api_url=args.api_url)
    collection_started_at = datetime.now(timezone.utc).isoformat()
    repository = client.repository(owner, repo)
    default_branch_commit_before = None
    if repository.get("default_branch"):
        branch_ref = urllib.parse.quote(repository["default_branch"], safe="")
        default_branch_commit_before = client.get_json(f"/repos/{owner}/{repo}/commits/{branch_ref}")
    ref_context = None
    if args.ref:
        requested_ref = urllib.parse.quote(args.ref, safe="")
        ref_context = client.get_json(f"/repos/{owner}/{repo}/commits/{requested_ref}")
    sbom = None if args.no_sbom else client.sbom(owner, repo)
    raw_alerts = [] if args.no_alerts else client.dependabot_alerts(owner, repo, args.alerts_state)
    default_branch_commit_after = None
    if repository.get("default_branch"):
        branch_ref = urllib.parse.quote(repository["default_branch"], safe="")
        default_branch_commit_after = client.get_json(f"/repos/{owner}/{repo}/commits/{branch_ref}")
    collection_completed_at = datetime.now(timezone.utc).isoformat()
    packages, relationships = normalize_spdx(sbom or {})
    alerts = correlate_alerts(packages, raw_alerts)
    before_sha = (default_branch_commit_before or {}).get("sha")
    after_sha = (default_branch_commit_after or {}).get("sha")
    head_changed = bool(before_sha and after_sha and before_sha != after_sha)
    evidence = {
        "schemaVersion": "1.0",
        "adapter": {"name": "srac-github-dependency", "version": __version__},
        "source": {
            "system": "GitHub",
            "repository": repository.get("full_name"),
            "repositoryId": repository.get("id"),
            "repositoryUrl": repository.get("html_url"),
            "defaultBranch": repository.get("default_branch"),
            "visibility": repository.get("visibility"),
            "observedHeadShaBefore": before_sha,
            "observedHeadShaAfter": after_sha,
            "observedPushedAt": repository.get("pushed_at"),
            "requestedRef": args.ref,
            "requestedRefSha": (ref_context or {}).get("sha"),
            "collectionStartedAt": collection_started_at,
            "collectionCompletedAt": collection_completed_at,
            "revisionBinding": "context-only; GitHub repository-level SBOM and Dependabot alert responses are not asserted to be pinned to requestedRefSha",
        },
        "dependencies": packages,
        "dependencyRelationships": relationships,
        "vulnerabilityAlerts": alerts,
        "safetyAssertions": [],
        "safetyDeterminationPolicy": "This adapter does not assign safety relevance, safety criticality, or ASIL. Dependabot vulnerability alerts remain security evidence only.",
    }
    status = "inconsistent" if head_changed else ("complete" if not args.no_sbom and not args.no_alerts else "partial")
    coverage = {
        "status": status,
        "repository": repository.get("full_name"),
        "collectionStartedAt": collection_started_at,
        "collectionCompletedAt": collection_completed_at,
        "consistency": {
            "defaultBranchHeadChangedDuringCapture": head_changed,
            "note": "A stable branch head does not prove that repository-level SBOM or alert snapshots are commit-pinned."
        },
        "sources": {
            "repositoryMetadata": "complete",
            "defaultBranchCommitBefore": "complete" if default_branch_commit_before else "unavailable",
            "defaultBranchCommitAfter": "complete" if default_branch_commit_after else "unavailable",
            "requestedRefContext": "complete" if ref_context else ("not-requested" if not args.ref else "unavailable"),
            "dependencyGraphSbom": "skipped" if args.no_sbom else "complete",
            "dependabotAlerts": "skipped" if args.no_alerts else "complete",
        },
        "counts": {"dependencies": len(packages), "relationships": len(relationships), "dependabotAlerts": len(alerts)},
        "limitations": [
            "Coverage is limited to data visible to the GitHub token and enabled repository features.",
            "Repository-level SBOM and Dependabot alert snapshots are not proven to correspond to the optional requested ref.",
            "A GitHub dependency graph SBOM represents graph-known dependencies, not necessarily every built or deployed artifact.",
            "Dependabot alerts do not establish safety relevance or safety impact.",
            "No source-side safety decisions are created or changed.",
        ],
    }
    raw = {"repository-metadata.json": repository}
    if default_branch_commit_before is not None:
        raw["default-branch-commit-before.json"] = default_branch_commit_before
    if default_branch_commit_after is not None:
        raw["default-branch-commit-after.json"] = default_branch_commit_after
    if ref_context is not None:
        raw["requested-ref-commit.json"] = ref_context
    if sbom is not None:
        raw["dependency-sbom.spdx.json"] = sbom
    if not args.no_alerts:
        raw["dependabot-alerts.json"] = raw_alerts
    return write_package(args.output, evidence, coverage, raw)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify":
            errors = verify_package(args.package)
            if errors:
                for error in errors:
                    print(f"ERROR: {error}", file=sys.stderr)
                return 1
            print("Package integrity verified (hashes only; authenticity is not established).")
            return 0
        path = export(args)
        print(f"Evidence package written: {path}")
        return 0
    except (GitHubAPIError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
