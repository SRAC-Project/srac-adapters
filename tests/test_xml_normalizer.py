import tempfile
import unittest
from pathlib import Path

from doors_srac_exporter.xml_normalizer import XmlNormalizationError, normalize_xml_files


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


if __name__ == "__main__":
    unittest.main()
