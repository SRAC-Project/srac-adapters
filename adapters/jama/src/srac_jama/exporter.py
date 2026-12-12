"""Build adapter-local evidence packages; assertions are never safety determinations."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .client import JamaError, instance_url, positive_id

SEMANTICS = ("safetyRelevance", "safetyClass", "riskClassification", "componentId", "approvalState")


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def digest(value):
    return hashlib.sha256(value).hexdigest()


def validate_mapping(mapping):
    if not isinstance(mapping, dict) or set(mapping) - {"itemTypes", "fields"}:
        raise JamaError("Mapping accepts only itemTypes and fields")
    types, fields = mapping.get("itemTypes", {}), mapping.get("fields", {})
    if not isinstance(types, dict) or not isinstance(fields, dict):
        raise JamaError("itemTypes and fields must be objects")
    for key, value in types.items():
        positive_id(key)
        if not isinstance(value, str) or not value.strip():
            raise JamaError("Item type roles must be nonempty strings")
    if set(fields) - set(SEMANTICS) or any(not isinstance(v, str) or not v for v in fields.values()):
        raise JamaError("Unknown semantic field or invalid Jama field name")
    return mapping


def collect(client, project_id, baseline_id=None):
    """Fetch all required calls before publishing any evidence package."""
    project = positive_id(project_id)
    project_record = client.one(f"projects/{project}")
    baseline = None
    if baseline_id is not None:
        baseline_id = positive_id(baseline_id)
        baseline = client.one(f"baselines/{baseline_id}")
        if str(baseline.get("project")) != project:
            raise JamaError("Baseline project is missing or does not match requested project")
        items = client.all(f"baselines/{baseline_id}/versioneditems")
    else:
        items = client.all("items", {"project": project})
    relationships = {}
    for item in items:
        item_id = positive_id(item.get("id"))
        if str(item.get("project")) != project:
            raise JamaError("Item project is missing or outside requested scope")
        if item_id in relationships:
            raise JamaError("Duplicate item ID; export rejected")
        if baseline_id is not None:
            relationships[item_id] = client.all(
                f"baselines/{baseline_id}/versioneditems/{item_id}/versionedrelationships")
        else:
            # Preserve both directions and raw source endpoint semantics.
            relationships[item_id] = {
                direction: client.all(f"items/{item_id}/{direction}relationships")
                for direction in ("upstream", "downstream")
            }
    types = []
    for type_id in sorted({positive_id(item.get("itemType")) for item in items}):
        types.append(client.one(f"itemtypes/{type_id}"))
    return {"project": project_record, "baseline": baseline, "items": items,
            "relationships": relationships, "itemTypes": types}


def build_package(capture, instance, project_id, mapping, *, baseline_id=None,
                  origin="live", extracted_at=None):
    validate_mapping(mapping)
    instance, project = instance_url(instance), positive_id(project_id)
    baseline_id = positive_id(baseline_id) if baseline_id is not None else None
    if origin not in ("live", "synthetic", "offline"):
        raise JamaError("Invalid data origin")
    extracted_at = extracted_at or datetime.now(timezone.utc).isoformat()
    if datetime.fromisoformat(extracted_at.replace("Z", "+00:00")).tzinfo is None:
        raise JamaError("Extraction timestamp requires timezone")
    if str(capture["project"].get("id")) != project:
        raise JamaError("Captured project does not match scope")
    if baseline_id is not None:
        baseline = capture.get("baseline") or {}
        if str(baseline.get("id")) != baseline_id or str(baseline.get("project")) != project:
            raise JamaError("Captured baseline does not match scope")
    elif capture.get("baseline") is not None:
        raise JamaError("Baseline capture requires an explicit baseline scope")
    metadata = {"sourceSystem": "Jama Connect", "sourceInstance": instance,
                "projectId": project, "baselineId": baseline_id,
                "extractionTime": extracted_at, "dataOrigin": origin}
    records, seen, gaps = [], set(), []
    for item in capture["items"]:
        item_id = positive_id(item.get("id"))
        type_id = positive_id(item.get("itemType"))
        if item_id in seen or str(item.get("project")) != project:
            raise JamaError("Duplicate item or project scope mismatch")
        seen.add(item_id)
        if item.get("version") is None:
            gaps.append({"objectId": item_id, "field": "resolvedRevision", "status": "unknown"})
        relations = capture["relationships"].get(item_id)
        if baseline_id is not None:
            valid_relations = isinstance(relations, list)
        else:
            valid_relations = (isinstance(relations, dict) and
                               set(relations) == {"upstream", "downstream"} and
                               all(isinstance(v, list) for v in relations.values()))
        if not valid_relations:
            raise JamaError("Missing or invalid relationship capture")
        fields = item.get("fields", {})
        if not isinstance(fields, dict):
            raise JamaError("Item fields must be an object")
        assertions = {}
        for semantic in SEMANTICS:
            field = mapping.get("fields", {}).get(semantic)
            value = fields.get(field) if field else None
            assertions[semantic] = {"sourceField": field, "value": value,
                                    "status": "recorded" if value is not None else "unknown",
                                    "independentlyVerified": False}
            if value is None:
                gaps.append({"objectId": item_id, "field": semantic, "status": "unknown"})
        records.append({**metadata, "objectId": item_id,
                        "documentKey": item.get("documentKey"),
                        "objectType": mapping.get("itemTypes", {}).get(type_id, "unknown"),
                        "sourceItemType": type_id, "resolvedRevision": item.get("version"),
                        "retrievalPath": (f"baselines/{baseline_id}/versioneditems" if baseline_id
                                          else "items?project=" + project),
                        "sourceModifiedDate": item.get("modifiedDate"),
                        "assertions": assertions, "relationships": relations,
                        "relationshipContext": "baseline" if baseline_id else "current",
                        "raw": item})
    if set(capture["relationships"]) != seen:
        raise JamaError("Relationship capture scope differs from item scope")
    records.sort(key=lambda r: int(r["objectId"]))
    coverage = {**metadata, "scope": "Selected project or baseline, subject to API account visibility",
                "items": "retrieved", "relationships": "retrieved",
                "itemTypes": "retrieved", "fieldDefinitionsContext": "current",
                "baselines": "selected baseline retrieved" if baseline_id else "not requested",
                "reviews": "unavailable", "approvalTiming": "unknown",
                "electronicSignatures": "unavailable", "history": "not retrieved",
                "attachments": "not retrieved", "gaps": gaps,
                "consistency": "baseline snapshot" if baseline_id else "non-atomic current traversal"}
    evidence = {"format": "srac-jama-evidence", "formatVersion": 1, **metadata,
                "project": capture["project"], "baseline": capture.get("baseline"),
                "itemTypes": capture["itemTypes"], "mapping": mapping, "records": records}
    artifacts = {"evidence.json": json_bytes(evidence), "coverage.json": json_bytes(coverage)}
    manifest = {"format": "srac-jama-manifest", "formatVersion": 1, **metadata,
                "readOnly": True, "complete": True, "recordCount": len(records),
                "retrievalMethod": "Jama REST v1 GET" if origin == "live" else "offline capture",
                "liveExtractionPerformed": origin == "live",
                "files": {name: digest(content) for name, content in artifacts.items()},
                "limitations": ["Complete means the requested traversal finished, not universal evidence coverage.",
                                "Source assertions are not independent safety determinations.",
                                "Digests establish byte integrity, not authenticity, approval validity or compliance.",
                                "Current exports are not transactional snapshots; use a baseline when required.",
                                "Item type definitions reflect the current schema, including in baseline exports."]}
    artifacts["manifest.json"] = json_bytes(manifest)
    return artifacts


def write_package(output, artifacts):
    """Publish a new directory atomically. Existing exports are never overwritten."""
    output = Path(output).absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        raise JamaError("Output already exists; choose a new directory")
    with tempfile.TemporaryDirectory(prefix=".jama-", dir=output.parent) as temp:
        stage = Path(temp) / "package"
        stage.mkdir()
        for name, content in artifacts.items():
            (stage / name).write_bytes(content)
        os.rename(stage, output)


def verify_package(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("format") != "srac-jama-manifest" or manifest.get("formatVersion") != 1
            or manifest.get("complete") is not True
            or set(manifest.get("files", {})) != {"evidence.json", "coverage.json"}):
        raise JamaError("Invalid or incomplete manifest")
    for name, expected in manifest["files"].items():
        if digest((directory / name).read_bytes()) != expected:
            raise JamaError("Integrity verification failed: " + name)
    evidence = json.loads((directory / "evidence.json").read_text(encoding="utf-8"))
    if evidence.get("format") != "srac-jama-evidence" or len(evidence["records"]) != manifest["recordCount"]:
        raise JamaError("Evidence format or count mismatch")
    return evidence


def compare_packages(before, after):
    old, new = verify_package(before), verify_package(after)
    if any(old[k] != new[k] for k in ("sourceInstance", "projectId", "mapping", "dataOrigin")):
        raise JamaError("Comparison requires the same instance, project, mapping and data origin")
    def index(package):
        return {r["objectId"]: {k: v for k, v in r.items()
                if k not in ("extractionTime", "baselineId")} for r in package["records"]}
    a, b = index(old), index(new)
    changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
    return {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()),
            "changed": changed, "beforeBaseline": old["baselineId"], "afterBaseline": new["baselineId"],
            "interpretation": "Observed evidence differences only; no inferred safety impact or approval."}
