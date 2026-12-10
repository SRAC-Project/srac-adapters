import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from doors_srac_exporter.xml_normalizer import XmlNormalizationError, main, normalize_xml_files


XML = """<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:ds="http://jazz.net/xmlns/alm/rm/datasource/v0.1">
  <ds:configuration>
    <ds:uri>https://elm.example.test/gc/configuration/123</ds:uri>
    <ds:name>Baseline-1.4</ds:name>
  </ds:configuration>
  <ds:artifact>
    <ds:identifier>REQ-42</ds:identifier>
    <ds:resource>https://elm.example.test/rm/resources/REQ-42</ds:resource>
    <ds:title>Example requirement</ds:title>
    <ds:revision>42</ds:revision>
    <ds:safetyRelevance>SAFETY_RELATED</ds:safetyRelevance>
    <ds:decisionStatus>APPROVED</ds:decisionStatus>
    <ds:rationale>Reviewed safety relevance.</ds:rationale>
    <ds:reviewedBy>Reviewer A</ds:reviewedBy>
    <ds:reviewedAt>2026-10-24T16:00:00Z</ds:reviewedAt>
    <ds:links><ds:link><ds:type>tracedTo</ds:type><ds:url>https://elm.example.test/rm/resources/H-1</ds:url></ds:link></ds:links>
  </ds:artifact>
</rdf:RDF>
"""


class XmlNormalizerTests(unittest.TestCase):
    def setUp(self):
        self.mapping = {
            "recordPath": ".//artifact",
            "configurationUri": ".//configuration/uri",
            "configurationName": ".//configuration/name",
            "fields": {
                "id": "identifier", "url": "resource", "title": "title",
                "revision": "revision", "safetyRelevance": "safetyRelevance",
                "decisionStatus": "decisionStatus", "rationale": "rationale",
                "reviewedBy": "reviewedBy", "reviewedAt": "reviewedAt",
            },
            "links": {
                "recordPath": "links/link",
                "fields": {"type": "type", "url": "url"},
            },
        }
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "page-001.xml"
        self.path.write_text(XML, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_normalizes_namespaced_xml_and_provenance(self):
        result = normalize_xml_files(
            [self.path], self.mapping,
            "https://elm.example.test/gc/configuration/123",
            "https://elm.example.test/rm/publish/resources/*",
        )
        self.assertEqual(result["coverpage"]["configuration"]["name"], "Baseline-1.4")
        artifact = result["artifacts"][0]
        self.assertEqual(artifact["id"], "REQ-42")
        self.assertEqual(artifact["attributes"]["decisionStatus"], "APPROVED")
        self.assertEqual(artifact["review"]["reviewedBy"], "Reviewer A")
        self.assertEqual(artifact["links"][0]["type"], "tracedTo")
        self.assertEqual(result["_capture"]["recordCount"], 1)

    def test_rejects_configuration_mismatch(self):
        with self.assertRaises(XmlNormalizationError):
            normalize_xml_files(
                [self.path], self.mapping,
                "https://elm.example.test/gc/configuration/other", "endpoint",
            )

    def test_rejects_missing_configuration_mapping(self):
        mapping = dict(self.mapping)
        mapping.pop("configurationUri")
        with self.assertRaises(XmlNormalizationError):
            normalize_xml_files([self.path], mapping, "expected", "endpoint")

    def test_rejects_unmapped_required_fields(self):
        mapping = dict(self.mapping)
        mapping["fields"] = dict(self.mapping["fields"])
        mapping["fields"].pop("decisionStatus")
        with self.assertRaises(XmlNormalizationError):
            normalize_xml_files([self.path], mapping, "expected", "endpoint")

    def test_rejects_dtd_and_entities(self):
        self.path.write_text('<!DOCTYPE x [<!ENTITY e "bad">]><x>&e;</x>', encoding="utf-8")
        with self.assertRaises(XmlNormalizationError):
            normalize_xml_files([self.path], self.mapping, "expected", "endpoint")


class CaptureManifestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.first = self.directory / "page-001.xml"
        self.second = self.directory / "page-002.xml"
        self.first.write_bytes(XML.replace("<rdf:RDF ", '<rdf:RDF href="?page=2" ', 1).encode())
        self.second.write_bytes(XML.replace("REQ-42", "REQ-43").encode())
        self.manifest_path = self.directory / "manifest.json"
        self.config = self.directory / "config.json"
        self.output = self.directory / "normalized.json"
        example = Path(__file__).resolve().parents[1] / "xml-mapping.example.json"
        config = json.loads(example.read_text(encoding="utf-8"))
        self.expected_uri = "https://elm.example.test/gc/configuration/123"
        config["liveReportableRest"]["expectedConfigurationUri"] = self.expected_uri
        self.config.write_text(json.dumps(config), encoding="utf-8")

    def write_manifest(self, **overrides):
        pages = []
        for path in (self.first, self.second):
            data = path.read_bytes()
            pages.append({"file": path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        manifest = {
            "format": "doors-next-srac-raw-capture/0.1",
            "expectedConfigurationUri": self.expected_uri,
            "pagesRetrieved": 2,
            "truncatedAtPageLimit": False,
            "pages": pages,
            **overrides,
        }
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    def run_cli(self):
        args = ["doors-srac-normalize-xml", "--config", str(self.config), "--input-dir",
                str(self.directory), "--output", str(self.output)]
        with patch("sys.argv", args), redirect_stdout(io.StringIO()):
            return main()

    def assert_rejected(self, message):
        with redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
            self.run_cli()
        self.assertEqual(error.exception.code, 2)
        self.assertIn(message, stderr.getvalue())
        self.assertFalse(self.output.exists())

    def test_normalizes_complete_verified_capture(self):
        self.write_manifest()
        self.assertEqual(self.run_cli(), 0)
        normalized = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual([artifact["id"] for artifact in normalized["artifacts"]], ["REQ-42", "REQ-43"])
        self.assertEqual(normalized["coverpage"]["configuration"]["uri"], self.expected_uri)
        self.assertEqual([page["file"] for page in normalized["_capture"]["pages"]],
                         [self.first.name, self.second.name])

    def test_rejects_missing_manifest(self):
        self.assert_rejected("Cannot read capture manifest.json")

    def test_configuration_name_mapping_remains_optional(self):
        config = json.loads(self.config.read_text(encoding="utf-8"))
        del config["xmlMapping"]["configurationName"]
        self.config.write_text(json.dumps(config), encoding="utf-8")
        self.second.write_bytes(self.second.read_bytes().replace(b"<ds:name>Baseline-1.4</ds:name>", b""))
        self.write_manifest()
        self.assertEqual(self.run_cli(), 0)
        normalized = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(normalized["coverpage"]["configuration"], {"uri": self.expected_uri})

    def test_rejects_inconsistent_manifest_metadata(self):
        cases = (
            ({"truncatedAtPageLimit": True}, "complete, untruncated"),
            ({"pagesRetrieved": 1}, "page count"),
            ({"expectedConfigurationUri": self.expected_uri + "-other"}, "manifest configuration URI"),
            ({"format": "unknown"}, "Unsupported capture manifest format"),
        )
        for overrides, message in cases:
            with self.subTest(overrides=overrides):
                self.write_manifest(**overrides)
                self.assert_rejected(message)

    def test_rejects_leftover_page_outside_manifest(self):
        self.write_manifest()
        (self.directory / "page-003.xml").write_bytes(self.second.read_bytes())
        self.assert_rejected("unexpected: ['page-003.xml']")

    def test_rejects_missing_listed_page(self):
        self.write_manifest()
        self.second.unlink()
        self.assert_rejected("missing: ['page-002.xml']")

    def test_rejects_changed_page_even_with_same_byte_count(self):
        self.write_manifest()
        self.second.write_bytes(self.second.read_bytes().replace(b"REQ-43", b"REQ-44"))
        self.assert_rejected("SHA-256 does not match capture manifest for page-002.xml")

    def test_rejects_page_size_mismatch(self):
        self.write_manifest()
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["pages"][1]["bytes"] += 1
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.assert_rejected("Byte count or SHA-256 does not match capture manifest for page-002.xml")

    def test_rejects_terminal_page_with_continuation(self):
        page = self.second.read_bytes().replace(b"<rdf:RDF ", b'<rdf:RDF href="?page=3" ', 1)
        self.second.write_bytes(page)
        self.write_manifest()
        self.assert_rejected("page-002.xml still links to a next page")

    def test_rejects_missing_or_mismatched_page_configuration(self):
        original = self.second.read_bytes()
        cases = (
            (f"<ds:uri>{self.expected_uri}</ds:uri>".encode(), b"", "Missing configuration URI"),
            (self.expected_uri.encode(), f"{self.expected_uri}-other".encode(), "does not match expectedConfigurationUri"),
            (b"<ds:name>Baseline-1.4</ds:name>", b"", "Missing configuration name"),
            (b"Baseline-1.4", b"Baseline-1.5", "does not match previous pages"),
        )
        for before, after, message in cases:
            with self.subTest(message=message):
                self.second.write_bytes(original.replace(before, after))
                self.write_manifest()
                self.assert_rejected(message)


if __name__ == "__main__":
    unittest.main()
