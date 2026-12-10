import tempfile
import unittest
from pathlib import Path

from doors_srac_exporter.live_reportable_rest import LiveFetchError, fetch_live, validate_live_config


class LiveConfigTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "liveReportableRest": {
                "baseUrl": "https://elm.example.com",
                "requestPath": "/publish/resources/*?projectURI=project",
                "expectedConfigurationUri": "https://elm.example.com/gc/configuration/123",
            }
        }

    def test_accepts_https_and_explicit_configuration(self):
        settings = validate_live_config(self.config)
        self.assertEqual(settings["maxPages"], 5)
        self.assertTrue(settings["verifyTls"])

    def test_rejects_http_by_default(self):
        self.config["liveReportableRest"]["baseUrl"] = "http://elm.example.com"
        with self.assertRaises(LiveFetchError):
            validate_live_config(self.config)

    def test_allows_http_only_when_explicitly_enabled(self):
        settings = self.config["liveReportableRest"]
        settings["baseUrl"] = "http://elm.example.com"
        settings["allowInsecureHttp"] = True
        validate_live_config(self.config)

    def test_rejects_credentials_in_request_path(self):
        self.config["liveReportableRest"]["requestPath"] += "&token=secret"
        with self.assertRaises(LiveFetchError):
            validate_live_config(self.config)

    def test_rejects_unbounded_page_count(self):
        self.config["liveReportableRest"]["maxPages"] = 1000
        with self.assertRaises(LiveFetchError):
            validate_live_config(self.config)

    def test_requires_configuration_uri(self):
        del self.config["liveReportableRest"]["expectedConfigurationUri"]
        with self.assertRaises(LiveFetchError):
            validate_live_config(self.config)

    def test_capture_requires_empty_output_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            existing_page = Path(directory) / "page-001.xml"
            existing_page.write_bytes(b"previous capture")
            with self.assertRaisesRegex(LiveFetchError, "output directory must be empty"):
                fetch_live(self.config, directory)
            self.assertEqual(existing_page.read_bytes(), b"previous capture")


if __name__ == "__main__":
    unittest.main()
