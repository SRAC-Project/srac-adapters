"""Configurable, namespace-agnostic normalizer for DOORS Next Reportable REST XML.

Reportable REST result shapes depend on the selected resource/query. This module
therefore uses operator-supplied local-name paths instead of guessing field names.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from .exporter import ValidationError


class XmlNormalizationError(ValidationError):
    """Raised when XML cannot be safely mapped to the normalized SRAC input."""


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1].split(":", 1)[-1]


def _children(node: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in list(node) if name == "*" or _local_name(child.tag) == name]


def select_nodes(context: ET.Element, selector: str) -> list[ET.Element | str]:
    """Select nodes with namespace-agnostic paths (a/b, .//a/b, *, and @attr)."""
    if not selector or not isinstance(selector, str):
        return []
    selector = selector.strip()
    descendant = selector.startswith(".//")
    if descendant:
        selector = selector[3:]
    selector = selector.lstrip("./")
    parts = [part for part in selector.split("/") if part and part != "."]
    if not parts:
        return [context]
    current: list[ET.Element | str] = [context]
    for index, part in enumerate(parts):
        next_items: list[ET.Element | str] = []
        if part.startswith("@"):
            attr = part[1:]
            for item in current:
                if isinstance(item, ET.Element):
                    for key, value in item.attrib.items():
                        if _local_name(key) == attr:
                            next_items.append(value)
            current = next_items
            continue
        if descendant and index == 0:
            for item in current:
                if isinstance(item, ET.Element):
                    next_items.extend(
                        node for node in item.iter()
                        if node is not item and (part == "*" or _local_name(node.tag) == part)
                    )
        else:
            for item in current:
                if isinstance(item, ET.Element):
                    next_items.extend(_children(item, part))
        current = next_items
        descendant = False
    return current


def _value(context: ET.Element, selector: str | None) -> str | None:
    if not selector:
        return None
    matches = select_nodes(context, selector)
    if not matches:
        return None
    item = matches[0]
    if isinstance(item, str):
        return item.strip() or None
    # For an element selector, use its direct text; do not silently flatten rich text.
    return (item.text or "").strip() or None


def _parse(path: Path) -> ET.Element:
    data = path.read_bytes()
    if re.search(br"<!DOCTYPE|<!ENTITY", data, flags=re.IGNORECASE):
        raise XmlNormalizationError(f"DTD/entity declarations are not allowed: {path.name}")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise XmlNormalizationError(f"Invalid XML in {path.name}: {exc}") from exc


def normalize_xml_files(
    input_files: list[str | Path],
    mapping: dict[str, Any],
    expected_configuration_uri: str,
    endpoint: str,
) -> dict[str, Any]:
    """Convert raw XML pages to the existing normalized response shape.

    Mapping selectors are relative to each record, except configurationUri and
    configurationName, which are evaluated against each page document root.
    """
    record_path = mapping.get("recordPath")
    fields = mapping.get("fields")
    if not record_path or not isinstance(fields, dict):
        raise XmlNormalizationError("xmlMapping.recordPath and xmlMapping.fields are required")
    required_fields = ("id", "url", "safetyRelevance", "decisionStatus")
    missing = [name for name in required_fields if not fields.get(name)]
    if missing:
        raise XmlNormalizationError("Missing required XML field selectors: " + ", ".join(missing))
    config_uri_selector = mapping.get("configurationUri")
    if not config_uri_selector:
        raise XmlNormalizationError(
            "xmlMapping.configurationUri is required; configuration cannot be inferred"
        )

    artifacts: list[dict[str, Any]] = []
    config_uris: list[str] = []
    config_names: list[str] = []
    source_pages: list[dict[str, str]] = []

    for raw_path in input_files:
        path = Path(raw_path)
        root = _parse(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        source_pages.append({"file": path.name, "sha256": digest})
        config_uri = _value(root, config_uri_selector)
        if config_uri:
            config_uris.append(config_uri)
        config_name = _value(root, mapping.get("configurationName"))
        if config_name:
            config_names.append(config_name)

        for record in select_nodes(root, record_path):
            if not isinstance(record, ET.Element):
                continue
            artifact_id = _value(record, fields["id"])
            artifact_url = _value(record, fields["url"])
            outcome = _value(record, fields["safetyRelevance"])
            decision_status = _value(record, fields["decisionStatus"])
            if not all((artifact_id, artifact_url, outcome, decision_status)):
                raise XmlNormalizationError(
                    f"Record in {path.name} lacks mapped id, url, safetyRelevance, or decisionStatus"
                )
            attrs: dict[str, Any] = {
                "safetyRelevance": outcome,
                "decisionStatus": decision_status,
            }
            for source_key, target_key in (
                ("classificationScheme", "classificationScheme"),
                ("classificationValue", "classificationValue"),
                ("rationale", "rationale"),
            ):
                value = _value(record, fields.get(source_key))
                if value is not None:
                    attrs[target_key] = value

            artifact: dict[str, Any] = {
                "id": artifact_id,
                "url": artifact_url,
                "attributes": attrs,
            }
            for source_key, target_key in (("title", "title"), ("revision", "revision"),
                                           ("projectArea", "projectArea")):
                value = _value(record, fields.get(source_key))
                if value is not None:
                    artifact[target_key] = value

            review: dict[str, Any] = {}
            for source_key, target_key in (("reviewedBy", "reviewedBy"),
                                           ("reviewedAt", "reviewedAt")):
                value = _value(record, fields.get(source_key))
                if value is not None:
                    review[target_key] = value
            if review:
                artifact["review"] = review

            link_selector = mapping.get("links", {}).get("recordPath") if isinstance(mapping.get("links"), dict) else None
            if link_selector:
                link_fields = mapping["links"].get("fields", {})
                links = []
                for link_node in select_nodes(record, link_selector):
                    if isinstance(link_node, ET.Element):
                        link_type = _value(link_node, link_fields.get("type"))
                        link_url = _value(link_node, link_fields.get("url"))
                        if link_url:
                            links.append({"type": link_type or "related", "url": link_url})
                artifact["links"] = links
            else:
                artifact["links"] = []
            artifacts.append(artifact)

    if not artifacts:
        raise XmlNormalizationError("No artifact records matched xmlMapping.recordPath")
    if not config_uris:
        raise XmlNormalizationError(
            "No configuration URI found; map the actual response metadata before exporting"
        )
    unique_uris = sorted(set(config_uris))
    if len(unique_uris) != 1:
        raise XmlNormalizationError("XML pages contain conflicting configuration URIs")
    if unique_uris[0] != expected_configuration_uri:
        raise XmlNormalizationError(
            "Returned configuration URI does not match expectedConfigurationUri"
        )

    result: dict[str, Any] = {
        "coverpage": {
            "configuration": {
                "uri": unique_uris[0],
                **({"name": sorted(set(config_names))[0]} if config_names else {}),
            }
        },
        "artifacts": artifacts,
        "_capture": {"pages": source_pages, "recordCount": len(artifacts)},
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Normalize captured DOORS Next Reportable REST XML using explicit field mappings"
    )
    parser.add_argument("--config", required=True, help="JSON config containing xmlMapping and reportableRest")
    parser.add_argument("--input-dir", required=True, help="Directory containing page-*.xml and manifest.json")
    parser.add_argument("--output", required=True, help="Normalized response JSON output")
    args = parser.parse_args()
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        settings = config.get("liveReportableRest", {})
        endpoint = config.get("reportableRest", {}).get("endpoint") or settings.get("baseUrl", "")
        normalized = normalize_xml_files(
            sorted(Path(args.input_dir).glob("page-*.xml")),
            config.get("xmlMapping", {}),
            settings.get("expectedConfigurationUri") or config.get("reportableRest", {}).get("configuration", {}).get("uri", ""),
            endpoint,
        )
        Path(args.output).write_text(json.dumps(normalized, indent=2) + "\n", encoding="utf-8")
        print(f"Normalized {len(normalized['artifacts'])} artifact(s) to {args.output}")
        return 0
    except (OSError, json.JSONDecodeError, XmlNormalizationError) as error:
        parser.error(str(error))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
