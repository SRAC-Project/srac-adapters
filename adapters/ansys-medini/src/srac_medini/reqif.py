"""Map explicit ReqIF decisions and preserve the evidence from which they came."""

import hashlib
import json
from datetime import datetime, timezone
from xml.etree import ElementTree as ET


REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
NS = {"r": REQIF_NS}
FIELD_NAMES = {"safetyRelevance", "safetyClass", "decisionStatus", "rationale", "componentId"}


class ReqifError(ValueError):
    """Invalid input or a mapping that does not match the export."""


class ReqifTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ReqifError("DOCTYPE declarations are unsupported in ReqIF input")


def _index(nodes, label):
    entries = {}
    for node in nodes:
        identifier = node.get("IDENTIFIER")
        if not identifier or identifier in entries:
            raise ReqifError(f"Missing or duplicate {label} identifier: {identifier!r}")
        entries[identifier] = node
    return entries


def _reference(node, path, label):
    matches = node.findall(path, NS)
    if len(matches) != 1 or not (matches[0].text or "").strip():
        raise ReqifError(f"Expected one {label} reference")
    return matches[0].text.strip()


def _read_mapping(data, object_attributes):
    try:
        mapping = json.loads(data)
    except ValueError as error:
        raise ReqifError(f"Invalid mapping JSON: {error}") from error
    types = mapping.get("objectTypes") if isinstance(mapping, dict) else None
    if not isinstance(types, dict):
        raise ReqifError("Mapping must contain an objectTypes object")
    for type_id, entry in types.items():
        if type_id not in object_attributes or not isinstance(entry, dict):
            raise ReqifError(f"Mapping refers to an unknown or invalid object type: {type_id}")
        if entry.get("role") not in ("safety-goal", "safety-requirement"):
            raise ReqifError(f"Invalid safety role for ReqIF type {type_id}")
        fields = entry.get("fields", {})
        if not isinstance(fields, dict) or any(
            name not in FIELD_NAMES or not isinstance(identifier, str)
            or identifier not in object_attributes[type_id]
            for name, identifier in fields.items()
        ):
            raise ReqifError(f"Invalid semantic field or attribute definition for ReqIF type {type_id}")
    return types


def _definitions(types):
    return {
        identifier: _index(node.findall("r:SPEC-ATTRIBUTES/r:*", NS), "attribute definition")
        for identifier, node in types.items()
    }


def _attributes(node, definitions, enum_values):
    attributes = {}
    for element in node.findall("r:VALUES/r:*", NS):
        element_name = element.tag.removeprefix(f"{{{REQIF_NS}}}")
        kind = element_name.removeprefix("ATTRIBUTE-VALUE-")
        definition_id = _reference(element, f"r:DEFINITION/r:ATTRIBUTE-DEFINITION-{kind}-REF", "attribute definition")
        definition = definitions.get(definition_id)
        if (definition is None or definition.tag != f"{{{REQIF_NS}}}ATTRIBUTE-DEFINITION-{kind}"
                or definition_id in attributes):
            raise ReqifError(f"Unknown, mismatched, or duplicate attribute definition: {definition_id}")
        value = element.get("THE-VALUE")
        if kind == "BOOLEAN":
            if value not in ("true", "false", "1", "0"):
                raise ReqifError(f"Invalid ReqIF Boolean for {definition_id}")
            value = value in ("true", "1")
        elif kind == "ENUMERATION":
            datatype_id = _reference(definition, "r:TYPE/r:DATATYPE-DEFINITION-ENUMERATION-REF", "enumeration type")
            if datatype_id not in enum_values:
                raise ReqifError(f"Unknown ReqIF enumeration type: {datatype_id}")
            options = enum_values[datatype_id]
            refs = element.findall("r:VALUES/r:ENUM-VALUE-REF", NS)
            value = []
            for ref in refs:
                enum_id = (ref.text or "").strip()
                if enum_id not in options:
                    raise ReqifError(f"Unknown ReqIF enumeration value: {enum_id}")
                value.append({"id": enum_id, "name": options[enum_id].get("LONG-NAME")})
        elif kind == "XHTML":
            markup = element.find("r:THE-VALUE", NS)
            if markup is None or len(markup) != 1:
                raise ReqifError(f"Expected one XHTML value for {definition_id}")
            value = ET.tostring(markup[0], encoding="unicode")
        elif value is None:
            raise ReqifError(f"Missing ReqIF value for {definition_id}")
        attributes[definition_id] = {"name": definition.get("LONG-NAME"), "type": kind, "value": value}
    return attributes


def export_evidence(source_path, mapping_path, source_kind):
    """Read only local files and return an adapter-local evidence document."""
    if source_kind not in ("synthetic", "medini-export"):
        raise ReqifError("Source kind must be synthetic or medini-export")
    source_bytes = source_path.read_bytes()
    mapping_bytes = mapping_path.read_bytes()
    try:
        root = ET.fromstring(source_bytes, parser=ET.XMLParser(target=ReqifTreeBuilder()))
    except ReqifError:
        raise
    except (ET.ParseError, LookupError, ValueError) as error:
        raise ReqifError(f"Invalid ReqIF XML: {error}") from error
    if root.tag != f"{{{REQIF_NS}}}REQ-IF":
        raise ReqifError("Expected an OMG ReqIF XML document")
    header = root.find("r:THE-HEADER/r:REQ-IF-HEADER", NS)
    content = root.find("r:CORE-CONTENT/r:REQ-IF-CONTENT", NS)
    if header is None or content is None or not header.get("IDENTIFIER"):
        raise ReqifError("Missing ReqIF header identifier or core content")

    object_types = _index(content.findall("r:SPEC-TYPES/r:SPEC-OBJECT-TYPE", NS), "object type")
    relation_types = _index(content.findall("r:SPEC-TYPES/r:SPEC-RELATION-TYPE", NS), "relationship type")
    object_attributes, relation_attributes = _definitions(object_types), _definitions(relation_types)
    enum_types = _index(content.findall("r:DATATYPES/r:DATATYPE-DEFINITION-ENUMERATION", NS), "enumeration type")
    enum_values = {
        identifier: _index(node.findall("r:SPECIFIED-VALUES/r:ENUM-VALUE", NS), "enumeration value")
        for identifier, node in enum_types.items()
    }
    type_mapping = _read_mapping(mapping_bytes, object_attributes)
    objects = _index(content.findall("r:SPEC-OBJECTS/r:SPEC-OBJECT", NS), "object")
    if not objects:
        raise ReqifError("ReqIF contains no specification objects")

    items = []
    for identifier, node in objects.items():
        type_id = _reference(node, "r:TYPE/r:SPEC-OBJECT-TYPE-REF", "object type")
        if type_id not in object_types:
            raise ReqifError(f"Unknown ReqIF object type: {type_id}")
        mapping = type_mapping.get(type_id, {})
        attrs = _attributes(node, object_attributes[type_id], enum_values)
        mapped = {}
        for name, definition_id in mapping.get("fields", {}).items():
            evidence = {"definitionId": definition_id, "state": "unknown"}
            if definition_id in attrs:
                evidence.update(state="recorded", value=attrs[definition_id]["value"])
            mapped[name] = evidence
        items.append({
            "id": identifier, "name": node.get("LONG-NAME"), "lastChange": node.get("LAST-CHANGE"),
            "typeId": type_id, "role": mapping.get("role", "unmapped"),
            "attributes": attrs, "safetyFields": mapped,
        })

    relationships = []
    for identifier, node in _index(content.findall("r:SPEC-RELATIONS/r:SPEC-RELATION", NS), "relationship").items():
        type_id = _reference(node, "r:TYPE/r:SPEC-RELATION-TYPE-REF", "relationship type")
        if type_id not in relation_types:
            raise ReqifError(f"Unknown ReqIF relationship type: {type_id}")
        source = _reference(node, "r:SOURCE/r:SPEC-OBJECT-REF", "relationship source")
        target = _reference(node, "r:TARGET/r:SPEC-OBJECT-REF", "relationship target")
        missing = list(dict.fromkeys(end for end in (source, target) if end not in objects))
        relationships.append({
            "id": identifier, "typeId": type_id, "typeName": relation_types[type_id].get("LONG-NAME"),
            "name": node.get("LONG-NAME"), "lastChange": node.get("LAST-CHANGE"),
            "sourceId": source, "targetId": target, "unresolvedObjectIds": missing,
            "attributes": _attributes(node, relation_attributes[type_id], enum_values),
        })

    return {
        "format": "srac-medini-evidence/0.1",
        "extractedAt": datetime.now(timezone.utc).isoformat(),
        "source": {
            "kind": source_kind, "file": source_path.name, "format": "ReqIF",
            "sha256": hashlib.sha256(source_bytes).hexdigest(),
            "headerId": header.get("IDENTIFIER"), "title": header.findtext("r:TITLE", namespaces=NS),
            "createdAt": header.findtext("r:CREATION-TIME", namespaces=NS),
            "toolId": header.findtext("r:SOURCE-TOOL-ID", namespaces=NS),
            "reqifVersion": header.findtext("r:REQ-IF-VERSION", namespaces=NS),
        },
        "mapping": {"file": mapping_path.name, "sha256": hashlib.sha256(mapping_bytes).hexdigest()},
        "items": items,
        "relationships": relationships,
    }
