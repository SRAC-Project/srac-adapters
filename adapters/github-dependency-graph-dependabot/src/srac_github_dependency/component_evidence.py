"""Import normalized component observations from external scanners such as SCANOSS.

The profile is an adapter-local exchange bridge, not a claim about a scanner's
native export format. It preserves source provenance and links only exact PURLs.
"""
from __future__ import annotations

import json
from pathlib import Path


PROFILE = "srac-component-observation-import/v1"


class ComponentEvidenceImportError(ValueError):
    """Raised when normalized component-observation input is invalid."""


def load_component_observations(path: str | Path, packages: list[dict]) -> tuple[list[dict], dict, dict]:
    source_path = Path(path)
    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ComponentEvidenceImportError(f"Cannot read component evidence import: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("profile") != PROFILE:
        raise ComponentEvidenceImportError(f"Component evidence must declare profile '{PROFILE}'")
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise ComponentEvidenceImportError("Component evidence 'observations' must be an array")
    by_purl: dict[str, list[dict]] = {}
    for package in packages:
        if package.get("purl"):
            by_purl.setdefault(package["purl"], []).append(package)

    result = []
    seen_ids: set[str] = set()
    for index, observation in enumerate(observations):
        prefix = f"observations[{index}]"
        if not isinstance(observation, dict):
            raise ComponentEvidenceImportError(f"{prefix} must be an object")
        for field in ("observationId", "componentPurl", "filePath", "provenance"):
            if field not in observation:
                raise ComponentEvidenceImportError(f"{prefix}.{field} is required")
        observation_id = observation["observationId"]
        if not isinstance(observation_id, str) or not observation_id.strip():
            raise ComponentEvidenceImportError(f"{prefix}.observationId must be a non-empty string")
        if observation_id in seen_ids:
            raise ComponentEvidenceImportError(f"{prefix}.observationId is duplicated: {observation_id}")
        seen_ids.add(observation_id)
        if not isinstance(observation["componentPurl"], str) or not observation["componentPurl"].startswith("pkg:"):
            raise ComponentEvidenceImportError(f"{prefix}.componentPurl must be a package URL")
        if not isinstance(observation["filePath"], str) or not observation["filePath"].strip():
            raise ComponentEvidenceImportError(f"{prefix}.filePath must be a non-empty string")
        if "confidence" in observation:
            confidence = observation["confidence"]
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
                raise ComponentEvidenceImportError(f"{prefix}.confidence must be a number between 0 and 1")
        if "evidenceType" in observation and not isinstance(observation["evidenceType"], str):
            raise ComponentEvidenceImportError(f"{prefix}.evidenceType must be a string")
        provenance = observation["provenance"]
        if not isinstance(provenance, dict):
            raise ComponentEvidenceImportError(f"{prefix}.provenance must be an object")
        for field in ("system", "artifactId", "revision"):
            if not isinstance(provenance.get(field), str) or not provenance[field].strip():
                raise ComponentEvidenceImportError(f"{prefix}.provenance.{field} must be a non-empty string")
        candidates = by_purl.get(observation["componentPurl"], [])
        if len(candidates) == 1:
            status = "matched-exactly"
        elif len(candidates) > 1:
            status = "ambiguous"
        else:
            status = "unmatched"
        enriched = dict(observation)
        enriched["association"] = {
            "status": status,
            "dependencySourceIds": [p.get("sourceId") for p in candidates],
            "matchedPurl": observation["componentPurl"] if candidates else None,
        }
        enriched["importedWithoutModification"] = True
        result.append(enriched)

    summary = {
        "profile": PROFILE,
        "sourceFile": source_path.name,
        "observationCount": len(result),
        "matchedCount": sum(x["association"]["status"] == "matched-exactly" for x in result),
        "unmatchedCount": sum(x["association"]["status"] == "unmatched" for x in result),
        "ambiguousCount": sum(x["association"]["status"] == "ambiguous" for x in result),
        "note": "Component observations are imported as software-identification evidence; they do not establish safety relevance or an approved safety determination.",
    }
    return result, summary, payload
