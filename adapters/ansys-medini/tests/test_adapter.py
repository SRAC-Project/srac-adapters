import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from srac_medini.reqif import ReqifError, export_evidence


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "synthetic.reqif"
MAPPING = ROOT / "mapping.example.json"


class AdapterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def source_with_replacement(self, original, replacement):
        source = self.work / "updated.reqif"
        source.write_text(FIXTURE.read_text(encoding="utf-8").replace(original, replacement), encoding="utf-8")
        return source

    def test_exports_source_ids_assertions_and_provenance(self):
        result = export_evidence(FIXTURE, MAPPING, "synthetic")
        goal, requirement = result["items"]
        self.assertEqual((goal["id"], goal["role"]), ("_goal_1", "safety-goal"))
        self.assertEqual((requirement["id"], requirement["role"]), ("_requirement_1", "safety-requirement"))
        self.assertEqual(goal["safetyFields"]["safetyClass"]["value"], [{"id": "_asil_b", "name": "ASIL B"}])
        self.assertEqual(requirement["safetyFields"]["safetyRelevance"]["state"], "recorded")
        self.assertIs(requirement["safetyFields"]["safetyRelevance"]["value"], False)
        self.assertEqual(requirement["safetyFields"]["decisionStatus"],
                         {"definitionId": "_req_review", "state": "unknown"})
        self.assertIn("diagnostic log", requirement["attributes"]["_req_text"]["value"])
        self.assertEqual(requirement["lastChange"], "2026-12-01T12:15:00Z")
        self.assertEqual(result["source"]["kind"], "synthetic")
        self.assertEqual(result["source"]["sha256"], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual(result["mapping"]["sha256"], hashlib.sha256(MAPPING.read_bytes()).hexdigest())
        trace, = result["relationships"]
        self.assertEqual((trace["id"], trace["sourceId"], trace["targetId"]),
                         ("_trace_1", "_requirement_1", "_goal_1"))
        self.assertEqual(trace["unresolvedObjectIds"], [])

    def test_preserves_unresolved_relationship_target(self):
        source = self.source_with_replacement("_goal_1</SPEC-OBJECT-REF>", "_outside</SPEC-OBJECT-REF>")
        trace, = export_evidence(source, MAPPING, "synthetic")["relationships"]
        self.assertEqual(trace["targetId"], "_outside")
        self.assertEqual(trace["unresolvedObjectIds"], ["_outside"])

    def test_can_inspect_an_unmapped_export(self):
        mapping = self.work / "empty.json"
        mapping.write_text('{"objectTypes": {}}', encoding="utf-8")
        result = export_evidence(FIXTURE, mapping, "synthetic")
        self.assertEqual([item["role"] for item in result["items"]], ["unmapped", "unmapped"])
        self.assertEqual(result["items"][0]["safetyFields"], {})
        self.assertIn("_goal_asil", result["items"][0]["attributes"])

    def test_rejects_mapping_to_a_definition_on_a_different_type(self):
        mapping = self.work / "invalid.json"
        mapping.write_text(MAPPING.read_text(encoding="utf-8").replace("_goal_asil", "_req_relevance"), encoding="utf-8")
        with self.assertRaisesRegex(ReqifError, "Invalid semantic field or attribute definition"):
            export_evidence(FIXTURE, mapping, "synthetic")

    def test_rejects_duplicate_item_ids(self):
        source = self.source_with_replacement('IDENTIFIER="_requirement_1"', 'IDENTIFIER="_goal_1"')
        with self.assertRaisesRegex(ReqifError, "duplicate object identifier"):
            export_evidence(source, MAPPING, "synthetic")

    def test_rejects_a_missing_enumeration_option(self):
        source = self.source_with_replacement("_asil_b</ENUM-VALUE-REF>", "_unknown</ENUM-VALUE-REF>")
        with self.assertRaisesRegex(ReqifError, "Unknown ReqIF enumeration value"):
            export_evidence(source, MAPPING, "synthetic")

    def test_rejects_doctype_declarations(self):
        source = self.source_with_replacement("<REQ-IF xmlns=", "<!DOCTYPE REQ-IF>\n<REQ-IF xmlns=")
        with self.assertRaisesRegex(ReqifError, "DOCTYPE"):
            export_evidence(source, MAPPING, "synthetic")

    def test_cli_writes_new_evidence_without_overwriting(self):
        output = self.work / "evidence.json"
        command = [sys.executable, "-m", "srac_medini", "--input", str(FIXTURE), "--mapping", str(MAPPING),
                   "--source-kind", "synthetic", "--output", str(output)]
        first = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(first.returncode, 0, first.stderr)
        original = output.read_bytes()
        self.assertEqual(json.loads(original)["source"]["kind"], "synthetic")
        second = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(second.returncode, 2, second.stderr)
        self.assertEqual(output.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
