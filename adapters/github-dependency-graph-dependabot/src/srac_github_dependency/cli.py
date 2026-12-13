"""Command-line interface for the SRAC GitHub evidence exporter."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .assertions import AssertionImportError, load_assertions
from .auth import GitHubAuthError, resolve_token
from .client import GitHubAPIError, GitHubClient
from .component_evidence import ComponentEvidenceImportError, load_component_observations
from .normalize import correlate_alerts, normalize_spdx
from .package import verify_package, write_package


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="srac-github-dependency",
        description="Export GitHub Dependency Graph and Dependabot evidence for SRAC (read-only).")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export", help="Create a new evidence package from GitHub")
    export.add_argument("--repository", required=True, help="GitHub repository in OWNER/REPO form")
    export.add_argument("--ref", help="Optional commit or ref captured as context; does not pin repository-level SBOM or alert snapshot")
    export.add_argument("--output", required=True, help="New output directory; existing directories are never overwritten")
    export.add_argument("--alerts-state", choices=("open", "dismissed", "fixed", "auto_dismissed", "all"), default="all")
    export.add_argument("--assertions", help="Optional JSON file of externally approved SRAC assertions; imported, never created or modified")
    export.add_argument("--component-evidence", help="Optional normalized external scanner observations (e.g. SCANOSS); exact-PURL linked only")
    export.add_argument("--no-sbom", action="store_true", help="Skip SBOM generation")
    export.add_argument("--no-alerts", action="store_true", help="Skip Dependabot alerts")
    export.add_argument("--allow-partial", action="store_true", help="Publish a partial package if an optional GitHub evidence source is unavailable")
    export.add_argument("--api-url", default="https://api.github.com", help="GitHub API base URL; for GHES use its /api/v3 endpoint")
    export.add_argument("--api-version", default="2026-03-10", help="GitHub REST API version supported by the target host")
    demo = sub.add_parser("demo", help="Create a fully synthetic evidence package without network access")
    demo.add_argument("--output", required=True, help="New output directory; existing directories are never overwritten")
    verify = sub.add_parser("verify", help="Verify package file hashes")
    verify.add_argument("package")
    return parser


def _assertion_input(path: str | None, packages: list[dict]) -> tuple[list[dict], dict | None, dict | None]:
    if not path:
        return [], None, None
    imported, summary = load_assertions(path, packages)
    raw_payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return imported, summary, raw_payload


def _component_evidence_input(path: str | None, packages: list[dict]):
    if not path:
        return [], None, None
    return load_component_observations(path, packages)


def export(args: argparse.Namespace) -> Path:
    parts = args.repository.split("/")
    if len(parts) != 2 or not all(parts):
        raise ValueError("--repository must be OWNER/REPO")
    owner, repo = parts
    client = GitHubClient(token=resolve_token(args.api_url, args.api_version), api_url=args.api_url,
                          api_version=args.api_version)
    collection_started_at = datetime.now(timezone.utc).isoformat()
    repository = client.repository(owner, repo)
    collection_errors = []

    def optional_source(name: str, operation):
        try:
            return operation(), "complete"
        except GitHubAPIError as exc:
            if not args.allow_partial:
                raise
            collection_errors.append({
                "source": name,
                "errorType": type(exc).__name__,
                "message": str(exc)[:500],
            })
            return None, "unavailable"

    default_branch_commit_before = None
    before_status = "not-applicable"
    if repository.get("default_branch"):
        branch_ref = urllib.parse.quote(repository["default_branch"], safe="")
        default_branch_commit_before, before_status = optional_source(
            "defaultBranchCommitBefore",
            lambda: client.get_json(f"/repos/{owner}/{repo}/commits/{branch_ref}"),
        )
    ref_context = None
    ref_status = "not-requested"
    if args.ref:
        requested_ref = urllib.parse.quote(args.ref, safe="")
        ref_context, ref_status = optional_source(
            "requestedRefContext",
            lambda: client.get_json(f"/repos/{owner}/{repo}/commits/{requested_ref}"),
        )
    sbom = None
    sbom_status = "skipped" if args.no_sbom else "complete"
    if not args.no_sbom:
        sbom, sbom_status = optional_source("dependencyGraphSbom", lambda: client.sbom(owner, repo))
    raw_alerts = []
    alerts_status = "skipped" if args.no_alerts else "complete"
    if not args.no_alerts:
        raw_alerts, alerts_status = optional_source(
            "dependabotAlerts", lambda: client.dependabot_alerts(owner, repo, args.alerts_state)
        )
    default_branch_commit_after = None
    after_status = "not-applicable"
    if repository.get("default_branch"):
        branch_ref = urllib.parse.quote(repository["default_branch"], safe="")
        default_branch_commit_after, after_status = optional_source(
            "defaultBranchCommitAfter",
            lambda: client.get_json(f"/repos/{owner}/{repo}/commits/{branch_ref}"),
        )
    collection_completed_at = datetime.now(timezone.utc).isoformat()
    packages, relationships = normalize_spdx(sbom or {})
    alerts = correlate_alerts(packages, raw_alerts)
    assertions, assertion_summary, raw_assertions = _assertion_input(args.assertions, packages)
    component_observations, component_summary, raw_component_evidence = _component_evidence_input(
        args.component_evidence, packages
    )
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
        "safetyAssertions": assertions,
        "assertionImport": assertion_summary,
        "componentObservations": component_observations,
        "componentEvidenceImport": component_summary,
        "safetyDeterminationPolicy": "This adapter does not assign safety relevance, safety criticality, or ASIL. Imported assertions remain attributable to their source and are not approved or altered by this adapter.",
    }
    required_source_statuses = [sbom_status, alerts_status, before_status, after_status, ref_status]
    complete_values = {"complete", "not-applicable", "not-requested"}
    status = "inconsistent" if head_changed else ("complete" if all(s in complete_values for s in required_source_statuses) else "partial")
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
            "defaultBranchCommitBefore": before_status,
            "defaultBranchCommitAfter": after_status,
            "requestedRefContext": ref_status,
            "dependencyGraphSbom": sbom_status,
            "dependabotAlerts": alerts_status,
            "sracAssertionImport": "imported" if args.assertions else "not-provided",
            "componentEvidenceImport": "imported" if args.component_evidence else "not-provided",
        },
        "counts": {
            "dependencies": len(packages), "relationships": len(relationships),
            "dependabotAlerts": len(alerts), "sracAssertions": len(assertions),
            "componentObservations": len(component_observations),
        },
        "errors": collection_errors,
        "limitations": [
            "Coverage is limited to data visible to the GitHub token and enabled repository features.",
            "Repository-level SBOM and Dependabot alert snapshots are not proven to correspond to the optional requested ref.",
            "A GitHub dependency graph SBOM represents graph-known dependencies, not necessarily every built or deployed artifact.",
            "Dependabot alert package matches are candidates only; the alert does not prove the vulnerable version is present in the SBOM.",
            "Dependabot alerts do not establish safety relevance or safety impact.",
            "Imported SRAC assertions are not modified; their import profile must be mapped to the governing SRAC exchange contract before production use.",
            "External component observations are linked by exact PURL only; this adapter-local profile is not a native SCANOSS API contract.",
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
    if raw_assertions is not None:
        raw["srac-assertions-input.json"] = raw_assertions
    if raw_component_evidence is not None:
        raw["component-observations-input.json"] = raw_component_evidence
    return write_package(args.output, evidence, coverage, raw)


def demo(output: str) -> Path:
    """Generate a synthetic end-to-end package; no GitHub requests are made."""
    captured = datetime.now(timezone.utc).isoformat()
    sbom = {
        "SPDXID": "SPDXRef-DOCUMENT", "spdxVersion": "SPDX-2.3",
        "name": "synthetic/acme-control", "dataLicense": "CC0-1.0",
        "documentNamespace": "https://example.invalid/srac/synthetic-demo",
        "packages": [{
            "SPDXID": "SPDXRef-Package-Requests", "name": "requests", "versionInfo": "2.31.0",
            "downloadLocation": "NOASSERTION", "licenseDeclared": "Apache-2.0",
            "externalRefs": [{"referenceCategory": "PACKAGE-MANAGER", "referenceType": "purl",
                              "referenceLocator": "pkg:pypi/requests@2.31.0"}],
        }],
        "relationships": [{"relationshipType": "DEPENDS_ON", "spdxElementId": "SPDXRef-Repository",
                           "relatedSpdxElement": "SPDXRef-Package-Requests"}],
    }
    raw_alerts = [{
        "number": 12, "state": "open", "html_url": "https://github.com/example/synthetic/security/dependabot/12",
        "created_at": captured, "updated_at": captured,
        "dependency": {"package": {"ecosystem": "pip", "name": "requests"}, "manifest_path": "requirements.txt",
                       "scope": "runtime", "relationship": "direct", "version_requirement": ">=2.0"},
        "security_advisory": {"ghsa_id": "GHSA-SYNTHETIC", "summary": "Synthetic demonstration advisory",
                              "severity": "high", "cvss": {"score": 7.5},
                              "epss": {"percentage": 0.12, "percentile": 0.7}},
        "security_vulnerability": {"vulnerable_version_range": "<2.32.0",
                                   "first_patched_version": {"identifier": "2.32.0"}},
    }]
    packages, relationships = normalize_spdx(sbom)
    alerts = correlate_alerts(packages, raw_alerts)
    with tempfile.TemporaryDirectory() as tmp:
        assertion_path = Path(tmp) / "assertions.json"
        assertion_path.write_text(json.dumps({
            "profile": "srac-github-assertion-import/v1",
            "assertions": [{
                "assertionId": "SRAC-DEMO-001",
                "subject": {"purl": "pkg:pypi/requests@2.31.0"},
                "determinationStatus": "approved",
                "safetyRelevance": "moderate",
                "rationale": "Synthetic example only; this is not a real engineering determination.",
                "evidenceReferences": ["DEMO-REQ-001"],
                "provenance": {"system": "Synthetic SRAC Demo", "artifactId": "DEMO-REQ-001",
                               "revision": "1", "approvedBy": "Example Reviewer",
                               "approvedAt": captured},
            }],
        }), encoding="utf-8")
        assertions, assertion_summary, raw_assertions = _assertion_input(str(assertion_path), packages)
        component_path = Path(tmp) / "components.json"
        component_path.write_text(json.dumps({
            "profile": "srac-component-observation-import/v1",
            "observations": [{
                "observationId": "SCANOSS-DEMO-001",
                "componentPurl": "pkg:pypi/requests@2.31.0",
                "filePath": "src/client.py",
                "provenance": {"system": "Synthetic SCANOSS Demo", "artifactId": "SCAN-001", "revision": "abc123"},
                "evidenceType": "component-match",
                "confidence": 0.98
            }]
        }), encoding="utf-8")
        component_observations, component_summary, raw_component_evidence = _component_evidence_input(
            str(component_path), packages
        )
    evidence = {
        "schemaVersion": "1.0", "adapter": {"name": "srac-github-dependency", "version": __version__},
        "source": {"system": "synthetic", "repository": "example/synthetic-control",
                   "capturedAt": captured, "revisionBinding": "synthetic-demo-only"},
        "dependencies": packages, "dependencyRelationships": relationships,
        "vulnerabilityAlerts": alerts, "safetyAssertions": assertions,
        "assertionImport": assertion_summary,
        "componentObservations": component_observations,
        "componentEvidenceImport": component_summary,
        "safetyDeterminationPolicy": "Synthetic demonstration data only; adapter does not create or approve safety determinations.",
    }
    coverage = {
        "status": "synthetic", "repository": "example/synthetic-control", "capturedAt": captured,
        "sources": {"repositoryMetadata": "synthetic", "dependencyGraphSbom": "synthetic",
                    "dependabotAlerts": "synthetic", "sracAssertionImport": "synthetic",
                    "componentEvidenceImport": "synthetic"},
        "counts": {"dependencies": len(packages), "relationships": len(relationships),
                   "dependabotAlerts": len(alerts), "sracAssertions": len(assertions),
                   "componentObservations": len(component_observations)},
        "limitations": ["All content is synthetic and must not be used as product, audit, or compliance evidence."],
    }
    return write_package(output, evidence, coverage, {
        "repository-metadata.json": {"full_name": "example/synthetic-control", "source": "synthetic"},
        "dependency-sbom.spdx.json": sbom, "dependabot-alerts.json": raw_alerts,
        "srac-assertions-input.json": raw_assertions,
        "component-observations-input.json": raw_component_evidence,
    })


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
        if args.command == "demo":
            path = demo(args.output)
            print(f"Synthetic demonstration package written: {path}")
            return 0
        path = export(args)
        print(f"Evidence package written: {path}")
        return 0
    except (AssertionImportError, ComponentEvidenceImportError, GitHubAPIError, GitHubAuthError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
