"""Validate and associate externally approved SRAC assertions.

This is an adapter-local import profile, not a claim that this JSON shape is the
published canonical SRAC API/schema. The imported assertion remains authoritative
in its originating system; this module only validates provenance and links it.
"""
from __future__ import annotations

import json
from pathlib import Path


PROFILE = "srac-github-assertion-import/v1"
ALLOWED_DETERMINATIONS = {"approved", "pending-review", "undetermined"}
ALLOWED_RELEVANCE = {"none", "low", "moderate", "high", "critical", "undetermined"}


class AssertionImportError(ValueError):
    """Raised when an SRAC assertion import is malformed or unsafe to associate."""


def load_assertions(path: str | Path, packages: list[dict]) -> tuple[list[dict], dict]:
    source_path = Path(path)
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AssertionImportError(f"Cannot read assertion import: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("profile") != PROFILE:
        raise AssertionImportError(f"Assertion import must declare profile '{PROFILE}'")
    assertions = payload.get("assertions")
    if not isinstance(assertions, list):
        raise AssertionImportError("Assertion import 'assertions' must be an array")

    by_purl: dict[str, list[dict]] = {}
    by_source_id: dict[str, list[dict]] = {}
    for package in packages:
        if package.get("purl"):
            by_purl.setdefault(package["purl"], []).append(package)
        if package.get("sourceId"):
            by_source_id.setdefault(package["sourceId"], []).append(package)

    imported = []
    seen_ids: set[str] = set()
    for index, item in enumerate(assertions):
        prefix = f"assertions[{index}]"
        if not isinstance(item, dict):
            raise AssertionImportError(f"{prefix} must be an object")
        for field in ("assertionId", "subject", "determinationStatus", "safetyRelevance", "rationale", "provenance"):
            if field not in item:
                raise AssertionImportError(f"{prefix}.{field} is required")
        assertion_id = item["assertionId"]
        if not isinstance(assertion_id, str) or not assertion_id.strip():
            raise AssertionImportError(f"{prefix}.assertionId must be a non-empty string")
        if assertion_id in seen_ids:
            raise AssertionImportError(f"{prefix}.assertionId is duplicated: {assertion_id}")
        seen_ids.add(assertion_id)
        if not isinstance(item["determinationStatus"], str) or item["determinationStatus"] not in ALLOWED_DETERMINATIONS:
            raise AssertionImportError(f"{prefix}.determinationStatus is not supported")
        if not isinstance(item["safetyRelevance"], str) or item["safetyRelevance"] not in ALLOWED_RELEVANCE:
            raise AssertionImportError(f"{prefix}.safetyRelevance is not supported")
        if item["determinationStatus"] == "undetermined" and item["safetyRelevance"] != "undetermined":
            raise AssertionImportError(f"{prefix}: undetermined status requires undetermined safetyRelevance")
        if not isinstance(item["rationale"], str) or not item["rationale"].strip():
            raise AssertionImportError(f"{prefix}.rationale must be a non-empty string")
        subject = item["subject"]
        if not isinstance(subject, dict):
            raise AssertionImportError(f"{prefix}.subject must be an object")
        unknown_subject_fields = set(subject) - {"purl", "githubDependencySourceId"}
        if unknown_subject_fields:
            raise AssertionImportError(f"{prefix}.subject contains unsupported fields: {sorted(unknown_subject_fields)}")
        purl = subject.get("purl")
        source_id = subject.get("githubDependencySourceId")
        if not (isinstance(purl, str) and purl.strip()) and not (isinstance(source_id, str) and source_id.strip()):
            raise AssertionImportError(f"{prefix}.subject must identify a dependency by purl or githubDependencySourceId")
        provenance = item["provenance"]
        if not isinstance(provenance, dict):
            raise AssertionImportError(f"{prefix}.provenance must be an object")
        for field in ("system", "artifactId", "revision"):
            if not isinstance(provenance.get(field), str) or not provenance[field].strip():
                raise AssertionImportError(f"{prefix}.provenance.{field} must be a non-empty string")
        if item["determinationStatus"] == "approved":
            for field in ("approvedBy", "approvedAt"):
                if not isinstance(provenance.get(field), str) or not provenance[field].strip():
                    raise AssertionImportError(f"{prefix}: approved assertions require provenance.{field}")
        if "evidenceReferences" in item:
            refs = item["evidenceReferences"]
            if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
                raise AssertionImportError(f"{prefix}.evidenceReferences must be an array of strings")

        purl_matches = by_purl.get(purl, []) if isinstance(purl, str) else []
        id_matches = by_source_id.get(source_id, []) if isinstance(source_id, str) else []
        if purl and source_id:
            purl_ids = {p.get("sourceId") for p in purl_matches}
            source_ids = {p.get("sourceId") for p in id_matches}
            if not purl_matches or not id_matches or purl_ids != source_ids:
                matches, status = [], "conflicting-subject-identifiers"
            else:
                matches = purl_matches
                status = "matched-exactly" if len(matches) == 1 else "ambiguous"
        else:
            candidates = purl_matches or id_matches
            if len(candidates) == 1:
                matches, status = candidates, "matched-exactly"
            elif len(candidates) > 1:
                matches, status = candidates, "ambiguous"
            else:
                matches, status = [], "unmatched"
        enriched = dict(item)
        enriched["association"] = {
            "status": status,
            "dependencySourceIds": [p.get("sourceId") for p in matches],
            "matchedPurls": [p.get("purl") for p in matches if p.get("purl")],
        }
        enriched["importedWithoutModification"] = True
        imported.append(enriched)

    summary = {
        "profile": PROFILE,
        "sourceFile": source_path.name,
        "assertionCount": len(imported),
        "approvedCount": sum(x["determinationStatus"] == "approved" for x in imported),
        "matchedCount": sum(x["association"]["status"] == "matched-exactly" for x in imported),
        "unmatchedCount": sum(x["association"]["status"] == "unmatched" for x in imported),
        "ambiguousCount": sum(x["association"]["status"] == "ambiguous" for x in imported),
        "conflictingCount": sum(x["association"]["status"] == "conflicting-subject-identifiers" for x in imported),
        "note": "Assertions are imported, not created or approved by this adapter. Confirm this adapter profile against the governing SRAC exchange contract before production interoperability.",
    }
    return imported, summary
