import json
import tempfile
import unittest
from pathlib import Path

from srac_github_dependency.normalize import normalize_spdx, normalize_alert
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

    def test_alert_is_not_safety_determination(self):
        item = normalize_alert({
            "number": 7, "state": "open",
            "dependency": {"package": {"ecosystem": "npm", "name": "left-pad"}, "manifest_path": "package.json"},
            "security_advisory": {"ghsa_id": "GHSA-test", "severity": "high"},
            "security_vulnerability": {"vulnerable_version_range": "< 1.0.0"}
        })
        self.assertEqual(item["safetyRelevance"], "undetermined")
        self.assertEqual(item["vulnerability"]["ghsaId"], "GHSA-test")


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


if __name__ == "__main__":
    unittest.main()
