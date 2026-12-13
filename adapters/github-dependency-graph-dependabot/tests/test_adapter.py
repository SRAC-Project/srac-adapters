import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from srac_github_dependency.assertions import AssertionImportError, load_assertions
from srac_github_dependency.cli import demo, _parser, export
from srac_github_dependency.client import GitHubAPIError
from srac_github_dependency.component_evidence import load_component_observations
from srac_github_dependency.normalize import normalize_spdx, normalize_alert, correlate_alerts
from srac_github_dependency.package import verify_package, write_package


class NormalizeTests(unittest.TestCase):
    def test_spdx_packages_and_relationships(self):
        packages, relationships = normalize_spdx({
            "packages": [{
                "SPDXID": "SPDXRef-Package", "name": "requests", "versionInfo": "2.31.0",
                "externalRefs": [{"referenceType": "purl", "referenceLocator": "pkg:pypi/requests@2.31.0"}]
            }],
            "relationships": [{"relationshipType": "DEPENDS_ON", "spdxElementId": "root", "relatedSpdxElement": "SPDXRef-Package"}]
        })
        self.assertEqual(packages[0]["purl"], "pkg:pypi/requests@2.31.0")
        self.assertEqual(relationships[0]["type"], "DEPENDS_ON")

    def test_alert_is_not_safety_determination_and_preserves_epss(self):
        item = normalize_alert({
            "number": 7, "state": "open",
            "dependency": {"package": {"ecosystem": "npm", "name": "left-pad"}, "manifest_path": "package.json"},
            "security_advisory": {"ghsa_id": "GHSA-test", "severity": "high",
                                  "epss": {"percentage": 0.4},
                                  "cvss_severities": {"cvss_v4": {"score": 8.0}}},
            "security_vulnerability": {"vulnerable_version_range": "< 1.0.0"}
        })
        self.assertEqual(item["safetyRelevance"], "undetermined")
        self.assertEqual(item["vulnerability"]["ghsaId"], "GHSA-test")
        self.assertEqual(item["vulnerability"]["epss"]["percentage"], 0.4)
        self.assertEqual(item["vulnerability"]["cvssSeverities"]["cvss_v4"]["score"], 8.0)

    def test_alert_candidate_does_not_claim_version_match(self):
        packages = [{"sourceId": "SPDXRef-A", "name": "requests", "purl": "pkg:pypi/requests@2.31.0"}]
        alerts = [{
            "number": 1, "dependency": {"package": {"ecosystem": "pip", "name": "requests"}},
            "security_advisory": {}, "security_vulnerability": {}
        }]
        result = correlate_alerts(packages, alerts)[0]
        self.assertEqual(result["candidatePackageSourceIds"], ["SPDXRef-A"])
        self.assertEqual(result["matchStatus"], "candidate-only-version-not-verified")


class AssertionImportTests(unittest.TestCase):
    def _payload(self, status="approved"):
        provenance = {"system": "Polarion", "artifactId": "REQ-12", "revision": "B"}
        if status == "approved":
            provenance.update({"approvedBy": "reviewer-1", "approvedAt": "2026-12-01T10:00:00Z"})
        return {
            "profile": "srac-github-assertion-import/v1",
            "assertions": [{
                "assertionId": "SRAC-12", "subject": {"purl": "pkg:pypi/requests@2.31.0"},
                "determinationStatus": status,
                "safetyRelevance": "moderate" if status == "approved" else "undetermined",
                "rationale": "Reviewed engineering traceability.",
                "provenance": provenance,
            }]
        }

    def test_approved_assertion_is_associated_without_rewriting_source(self):
        packages = [{"sourceId": "SPDXRef-A", "purl": "pkg:pypi/requests@2.31.0"}]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "assertions.json"
            source.write_text(json.dumps(self._payload()), encoding="utf-8")
            items, summary = load_assertions(source, packages)
        self.assertEqual(items[0]["association"]["status"], "matched-exactly")
        self.assertTrue(items[0]["importedWithoutModification"])
        self.assertEqual(summary["approvedCount"], 1)

    def test_approved_assertion_requires_approval_provenance(self):
        payload = self._payload()
        del payload["assertions"][0]["provenance"]["approvedBy"]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "assertions.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(AssertionImportError):
                load_assertions(source, [])

    def test_unmatched_assertion_is_preserved_not_dropped(self):
        packages = [{"sourceId": "SPDXRef-A", "purl": "pkg:pypi/requests@2.31.0"}]
        payload = self._payload()
        payload["assertions"][0]["subject"]["purl"] = "pkg:npm/other@1.0"
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "assertions.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            items, summary = load_assertions(source, packages)
        self.assertEqual(items[0]["association"]["status"], "unmatched")
        self.assertEqual(summary["unmatchedCount"], 1)


class ComponentEvidenceTests(unittest.TestCase):
    def test_component_observation_matches_exact_purl(self):
        packages = [{"sourceId": "SPDXRef-1", "purl": "pkg:pypi/requests@2.31.0"}]
        payload = {
            "profile": "srac-component-observation-import/v1",
            "observations": [{
                "observationId": "SCAN-1",
                "componentPurl": "pkg:pypi/requests@2.31.0",
                "filePath": "src/client.py",
                "provenance": {"system": "SCANOSS", "artifactId": "repo-1", "revision": "abc123"},
                "confidence": 0.99
            }]
        }
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "scanoss.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            observations, summary, raw = load_component_observations(source, packages)
        self.assertEqual(observations[0]["association"]["status"], "matched-exactly")
        self.assertEqual(observations[0]["association"]["dependencySourceIds"], ["SPDXRef-1"])
        self.assertEqual(summary["matchedCount"], 1)
        self.assertEqual(raw, payload)

    def test_component_observation_rejects_invalid_confidence(self):
        payload = {
            "profile": "srac-component-observation-import/v1",
            "observations": [{
                "observationId": "SCAN-1", "componentPurl": "pkg:pypi/requests@2.31.0",
                "filePath": "src/client.py", "confidence": 1.2,
                "provenance": {"system": "SCANOSS", "artifactId": "repo-1", "revision": "abc123"}
            }]
        }
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "scanoss.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            from srac_github_dependency.component_evidence import ComponentEvidenceImportError
            with self.assertRaises(ComponentEvidenceImportError):
                load_component_observations(source, [])

    
class PartialExportTests(unittest.TestCase):
    def test_allow_partial_records_unavailable_sources(self):
        class FakeClient:
            def __init__(self, **kwargs):
                pass

            def repository(self, owner, repo):
                return {"full_name": "acme/demo", "id": 7, "default_branch": "main", "html_url": "https://github.com/acme/demo"}

            def get_json(self, path):
                raise GitHubAPIError("simulated missing commit read permission")

            def sbom(self, owner, repo):
                raise GitHubAPIError("simulated Dependency Graph unavailable")

            def dependabot_alerts(self, owner, repo, state):
                return []

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "partial"
            args = _parser().parse_args([
                "export", "--repository", "acme/demo", "--output", str(output), "--allow-partial"
            ])
            with patch("srac_github_dependency.cli.GitHubClient", FakeClient):
                export(args)
            coverage = json.loads((output / "coverage.json").read_text(encoding="utf-8"))
        self.assertEqual(coverage["status"], "partial")
        self.assertEqual(coverage["sources"]["dependencyGraphSbom"], "unavailable")
        self.assertEqual(coverage["sources"]["dependabotAlerts"], "complete")
        self.assertEqual(len(coverage["errors"]), 3)


class ProfileFileTests(unittest.TestCase):
    def test_assertion_schema_and_example_are_valid_json(self):
        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "schemas" / "srac-github-assertion-import.schema.json").read_text(encoding="utf-8"))
        example = json.loads((root / "examples" / "srac-assertions.example.json").read_text(encoding="utf-8"))
        component_schema = json.loads((root / "schemas" / "srac-component-observation-import.schema.json").read_text(encoding="utf-8"))
        component_example = json.loads((root / "examples" / "component-observations.example.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["profile"]["const"], example["profile"])
        self.assertEqual(len(example["assertions"]), 1)
        self.assertEqual(component_schema["properties"]["profile"]["const"], component_example["profile"])
        self.assertEqual(len(component_example["observations"]), 1)


class PackageTests(unittest.TestCase):
    def test_write_and_verify_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "capture"
            write_package(output, {"schemaVersion": "1.0"}, {"status": "complete"}, {"raw.json": {"ok": True}})
            self.assertEqual(verify_package(output), [])
            (output / "evidence.json").write_text("{}", encoding="utf-8")
            self.assertTrue(any("mismatch" in error for error in verify_package(output)))

    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "capture"
            output.mkdir()
            with self.assertRaises(FileExistsError):
                write_package(output, {}, {}, {})

    def test_unmanifested_file_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "capture"
            write_package(output, {}, {}, {})
            (output / "unexpected.txt").write_text("untracked", encoding="utf-8")
            self.assertTrue(any("unmanifested" in error for error in verify_package(output)))

    def test_offline_demo_package_verifies_and_is_labeled_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = demo(str(Path(tmp) / "demo"))
            self.assertEqual(verify_package(output), [])
            evidence = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
            self.assertEqual(evidence["source"]["system"], "synthetic")
            self.assertEqual(evidence["safetyAssertions"][0]["association"]["status"], "matched-exactly")
            self.assertEqual(evidence["componentObservations"][0]["association"]["status"], "matched-exactly")


if __name__ == "__main__":
    unittest.main()
