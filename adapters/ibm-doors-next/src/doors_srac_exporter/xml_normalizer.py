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
from .live_reportable_rest import CAPTURE_FORMAT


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
    return _text(matches[0])


def _text(item: ET.Element | str) -> str | None:
    if isinstance(item, str):
        return item.strip() or None
    # For an element selector, use its direct text; do not silently flatten rich text.
    return (item.text or "").strip() or None


def _configuration_value(root: ET.Element, selector: str, label: str, filename: str) -> str:
    values = {_text(item) for item in select_nodes(root, selector)}
    if not values or None in values:
        raise XmlNormalizationError(f"Missing {label} in {filename}")
    if len(values) != 1:
        raise XmlNormalizationError(f"Conflicting {label} values in {filename}")
    return values.pop()


def _capture_pages(directory: Path, expected_configuration_uri: str) -> dict[str, tuple[int, str]]:
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise XmlNormalizationError(f"Cannot read capture manifest.json: {error}") from error
    if not isinstance(manifest, dict) or manifest.get("format") != CAPTURE_FORMAT:
        raise XmlNormalizationError("Unsupported capture manifest format")
    if manifest.get("truncatedAtPageLimit") is not False:
        raise XmlNormalizationError("Capture manifest does not identify a complete, untruncated capture")
    if not expected_configuration_uri or manifest.get("expectedConfigurationUri") != expected_configuration_uri:
        raise XmlNormalizationError("Capture manifest configuration URI does not match the selected configuration")

    pages = manifest.get("pages")
    page_count = manifest.get("pagesRetrieved")
    if not isinstance(pages, list) or not pages or type(page_count) is not int or page_count != len(pages):
        raise XmlNormalizationError("Capture manifest page count does not match its page list")

    verified_entries: dict[str, tuple[int, str]] = {}
    for number, page in enumerate(pages, start=1):
        filename = f"page-{number:03d}.xml"
        if not isinstance(page, dict) or page.get("file") != filename:
            raise XmlNormalizationError(f"Capture manifest must list {filename} in capture order")
        size, digest = page.get("bytes"), page.get("sha256")
        if (
            type(size) is not int or size < 1
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
        ):
            raise XmlNormalizationError(f"Invalid byte count or SHA-256 in capture manifest for {filename}")
        verified_entries[filename] = (size, digest)

    actual_files = {path.name for path in directory.glob("page-*.xml")}
    if actual_files != verified_entries.keys():
        missing = sorted(verified_entries.keys() - actual_files)
        unexpected = sorted(actual_files - verified_entries.keys())
        raise XmlNormalizationError(
            f"Capture files do not match manifest (missing: {missing}; unexpected: {unexpected})"
        )
    return verified_entries


def _parse(data: bytes, filename: str) -> ET.Element:
    if re.search(br"<!DOCTYPE|<!ENTITY", data, flags=re.IGNORECASE):
        raise XmlNormalizationError(f"DTD/entity declarations are not allowed: {filename}")
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise XmlNormalizationError(f"Invalid XML in {filename}: {exc}") from exc


def normalize_xml_files(
    input_files: list[str | Path],
    mapping: dict[str, Any],
    expected_configuration_uri: str,
    endpoint: str,
    *,
    manifest_pages: dict[str, tuple[int, str]] | None = None,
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
    config_name_selector = mapping.get("configurationName")
    configuration_name: str | None = None
    source_pages: list[dict[str, str]] = []

    for number, raw_path in enumerate(input_files, start=1):
        path = Path(raw_path)
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if manifest_pages is not None and manifest_pages.get(path.name) != (len(data), digest):
            raise XmlNormalizationError(f"Byte count or SHA-256 does not match capture manifest for {path.name}")
        root = _parse(data, path.name)
        if manifest_pages is not None and number == len(input_files) and root.get("href"):
            raise XmlNormalizationError(f"Capture is incomplete: {path.name} still links to a next page")
        source_pages.append({"file": path.name, "sha256": digest})
        config_uri = _configuration_value(root, config_uri_selector, "configuration URI", path.name)
        if config_uri != expected_configuration_uri:
            raise XmlNormalizationError(f"Configuration URI in {path.name} does not match expectedConfigurationUri")
        if config_name_selector:
            page_name = _configuration_value(root, config_name_selector, "configuration name", path.name)
            if configuration_name is not None and page_name != configuration_name:
                raise XmlNormalizationError(f"Configuration name in {path.name} does not match previous pages")
            configuration_name = page_name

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
    result: dict[str, Any] = {
        "coverpage": {
            "configuration": {
                "uri": expected_configuration_uri,
                **({"name": configuration_name} if configuration_name else {}),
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
    parser.add_argument("--config", required=True, help="JSON configuration with XML mapping and selected configuration URI")
    parser.add_argument("--input-dir", required=True, help="Directory containing page-*.xml and manifest.json")
    parser.add_argument("--output", required=True, help="Normalized response JSON output")
    args = parser.parse_args()
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        settings = config.get("liveReportableRest", {})
        reportable_rest = config.get("reportableRest", {})
        endpoint = reportable_rest.get("endpoint") or settings.get("baseUrl", "")
        configuration_uri = (
            settings.get("expectedConfigurationUri") or reportable_rest.get("configuration", {}).get("uri", "")
        )
        directory = Path(args.input_dir)
        manifest_pages = _capture_pages(directory, configuration_uri)
        normalized = normalize_xml_files(
            [directory / filename for filename in manifest_pages],
            config.get("xmlMapping", {}),
            configuration_uri,
            endpoint,
            manifest_pages=manifest_pages,
        )
        Path(args.output).write_text(json.dumps(normalized, indent=2) + "\n", encoding="utf-8")
        print(f"Normalized {len(normalized['artifacts'])} artifact(s) to {args.output}")
        return 0
    except (OSError, json.JSONDecodeError, XmlNormalizationError) as error:
        parser.error(str(error))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
