import hashlib
import tempfile
import unittest
from functools import partial
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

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


@unittest.skipUnless(find_spec("elmclient"), "Install the elm extra to test the ELM XML parser")
class ElmClientCaptureTests(unittest.TestCase):
    def test_captures_elm_xml_with_comments_and_processing_instructions(self):
        from elmclient.httpops import HttpOperations_Mixin

        base_url = "https://elm.example.com"
        endpoint = f"{base_url}/rm/publish/resources"
        settings = {"liveReportableRest": {
            "baseUrl": base_url,
            "requestPath": "/resources?coverpage=true",
            "expectedConfigurationUri": f"{base_url}/gc/configuration/123",
            "pageDelaySeconds": 0,
            "usernameEnv": "ELM_TEST_USER",
            "passwordEnv": "ELM_TEST_PASSWORD",
        }}
        first_response = (
            b'<ds:results xmlns:ds="urn:doors-test" href="?page=2">'
            b'<!-- report comment --><?report source="reportable-rest"?>'
            b'<ds:artifact>REQ-1</ds:artifact></ds:results>'
        )
        second_response = b'<ds:results xmlns:ds="urn:doors-test"><ds:artifact>REQ-2</ds:artifact></ds:results>'
        request_factory = Mock(side_effect=[
            Mock(execute=Mock(return_value=SimpleNamespace(content=response)))
            for response in (first_response, second_response)
        ])
        rm_app = SimpleNamespace(
            supports_reportable_rest=True,
            reportablerest_baseurl="publish",
            reluri=lambda uri: f"{base_url}/rm/{uri}",
            _get_get_request=request_factory,
        )
        rm_app.execute_get_xml = partial(HttpOperations_Mixin.execute_get_xml, rm_app)
        server = SimpleNamespace(find_app=Mock(return_value=rm_app))

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("elmclient.server.JazzTeamServer", return_value=server),
            patch.dict("os.environ", {"ELM_TEST_USER": "fixture", "ELM_TEST_PASSWORD": "fixture"}),
        ):
            manifest = fetch_live(settings, directory)
            self.assertEqual(manifest["pagesRetrieved"], 2)
            self.assertFalse(manifest["truncatedAtPageLimit"])
            first_page = (Path(directory) / "page-001.xml").read_bytes()
            self.assertIn(b'<!-- report comment -->', first_page)
            self.assertIn(b'<?report source="reportable-rest"?>', first_page)
            self.assertIn(b'xmlns:ds="urn:doors-test"', first_page)
            self.assertEqual(manifest["pages"][0]["bytes"], len(first_page))
            self.assertEqual(manifest["pages"][0]["sha256"], hashlib.sha256(first_page).hexdigest())

        self.assertEqual(
            [call.kwargs["reluri"] for call in request_factory.call_args_list],
            [f"{endpoint}?coverpage=true", f"{endpoint}?page=2"],
        )


if __name__ == "__main__":
    unittest.main()
