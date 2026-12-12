import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from srac_jama.cli import main
from srac_jama.client import JamaClient, JamaError
from srac_jama.exporter import (build_package, collect, compare_packages, verify_package,
                                write_package)

ROOT = Path(__file__).resolve().parents[1]


def page(rows, start=0, total=None):
    return {"data": rows, "meta": {"pageInfo": {"startIndex": start,
            "resultCount": len(rows), "totalResults": len(rows) if total is None else total}}}


class FakeAPI:
    def __init__(self, baseline=False):
        self.capture = json.loads((ROOT / "examples/synthetic-capture.json").read_text())
        self.calls = []
        self.baseline = baseline

    def one(self, path):
        self.calls.append(path)
        if path == "projects/1":
            return self.capture["project"]
        if path == "baselines/7":
            return {"id": 7, "project": 1}
        if path.startswith("itemtypes/"):
            return {"id": int(path.split("/")[1]), "fields": []}
        raise AssertionError(path)

    def all(self, path, params=None):
        self.calls.append(path)
        if path in ("items", "baselines/7/versioneditems"):
            return self.capture["items"]
        if self.baseline:
            if not path.endswith("/versionedrelationships"):
                raise AssertionError("Current relationship call in baseline export")
            return [{"id": 501, "fromItem": 102, "toItem": 101}]
        return []


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.client = JamaClient("https://example.invalid", "SECRET")

    def test_pagination(self):
        with patch.object(self.client, "get", side_effect=[page([{"id": 1}], total=2),
                                                          page([{"id": 2}], 1, 2)]) as get:
            self.assertEqual(len(self.client.all("items")), 2)
            self.assertEqual(get.call_args.args[1]["startAt"], 1)

    def test_bad_pagination_rejected(self):
        for payload in ({"data": []}, page([], total=1), page([{}], 1, 2),
                        page([{}], total=0), page(["invalid"])):
            with self.subTest(payload=payload), patch.object(self.client, "get", return_value=payload):
                with self.assertRaises(JamaError):
                    self.client.all("items")

    def test_changing_total_rejected(self):
        with patch.object(self.client, "get", side_effect=[page([{}], total=2), page([{}], 1, 3)]):
            with self.assertRaises(JamaError):
                self.client.all("items")

    def test_https_and_credentials(self):
        for url in ("http://host", "https://u:p@host", "https://host/?secret=x", "https://host/../else"):
            with self.subTest(url=url), self.assertRaises(JamaError):
                JamaClient(url, "TOKEN")
        with self.assertRaises(JamaError):
            JamaClient("https://host", None)

    def test_get_only(self):
        response = io.BytesIO(json.dumps(page([])).encode())
        with patch.object(self.client._opener, "open", return_value=response) as opened:
            self.client.all("items", {"project": "1"})
            req = opened.call_args.args[0]
            self.assertEqual(req.method, "GET")
            self.assertIsNone(req.data)
            self.assertIn("project=1", req.full_url)

    def test_retries_and_redacted_errors(self):
        err = HTTPError("https://host", 503, "SECRET", {}, None)
        with patch.object(self.client._opener, "open", side_effect=[err, io.BytesIO(b'{"data":{}}')]), \
                patch("srac_jama.client.time.sleep"):
            self.assertEqual(self.client.one("projects/1"), {})
        for error in (HTTPError("url", 401, "SECRET", {}, None), URLError("SECRET")):
            with patch.object(self.client._opener, "open", side_effect=error):
                with self.assertRaises(JamaError) as raised:
                    self.client.one("items")
                self.assertNotIn("SECRET", str(raised.exception))

    def test_redirect_not_followed(self):
        from srac_jama.client import NoRedirect
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil"))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.capture = FakeAPI().capture
        self.mapping = json.loads((ROOT / "mapping.example.json").read_text())

    def build(self, capture=None, **kwargs):
        return build_package(capture or self.capture, "https://example.invalid", "1", self.mapping,
                             origin="synthetic", **kwargs)

    def test_source_assertions_and_unknowns(self):
        records = json.loads(self.build()["evidence.json"])["records"]
        self.assertIs(records[0]["assertions"]["safetyRelevance"]["value"], False)
        self.assertEqual(records[0]["assertions"]["safetyRelevance"]["status"], "recorded")
        self.assertEqual(records[0]["assertions"]["approvalState"]["status"], "unknown")
        self.assertFalse(records[0]["assertions"]["safetyClass"]["independentlyVerified"])
        manifest = json.loads(self.build()["manifest.json"])
        self.assertFalse(manifest["liveExtractionPerformed"])

    def test_baseline_calls_are_historical(self):
        client = FakeAPI(baseline=True)
        capture = collect(client, "1", "7")
        package = self.build(capture, baseline_id="7")
        self.assertIn("baselines/7/versioneditems/101/versionedrelationships", client.calls)
        self.assertNotIn("items/101/upstreamrelationships", client.calls)
        self.assertEqual(json.loads(package["evidence.json"])["records"][0]["relationshipContext"], "baseline")

    def test_current_calls_both_directions(self):
        client = FakeAPI()
        collect(client, "1")
        self.assertIn("items/101/upstreamrelationships", client.calls)
        self.assertIn("items/101/downstreamrelationships", client.calls)

    def test_scope_and_missing_relationships_rejected(self):
        for mutate in (lambda c: c["items"].append(copy.deepcopy(c["items"][0])),
                       lambda c: c["items"][0].update(project=999),
                       lambda c: c["relationships"].pop("101"),
                       lambda c: c["relationships"].update({"999": []})):
            capture = copy.deepcopy(self.capture)
            mutate(capture)
            with self.assertRaises(JamaError):
                self.build(capture)

    def test_baseline_mismatch(self):
        with self.assertRaises(JamaError):
            self.build(baseline_id="7")

    def test_integrity_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "export"
            write_package(output, self.build())
            self.assertEqual(len(verify_package(output)["records"]), 2)
            with self.assertRaises(JamaError):
                write_package(output, self.build())
            with (output / "evidence.json").open("ab") as stream:
                stream.write(b" ")
            with self.assertRaises(JamaError):
                verify_package(output)

    def test_failed_capture_leaves_no_package(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict("os.environ", {"JAMA_ACCESS_TOKEN": "TOKEN"}), \
                patch("srac_jama.cli.collect", side_effect=JamaError("Interrupted")):
            target = Path(temp) / "export"
            rc = main(["export", "--instance", "https://example.invalid", "--project", "1",
                       "--mapping", str(ROOT / "mapping.example.json"), "--output", str(target)])
            self.assertEqual(rc, 1)
            self.assertFalse(target.exists())

    def test_compare_ignores_export_time_but_detects_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            before, after, changed = [Path(temp) / p for p in ("before", "after", "changed")]
            write_package(before, self.build(extracted_at="2026-01-01T00:00:00Z"))
            write_package(after, self.build(extracted_at="2026-01-02T00:00:00Z"))
            self.assertEqual(compare_packages(before, after)["changed"], [])
            capture = copy.deepcopy(self.capture)
            capture["items"][0]["fields"]["safety_relevance"] = True
            capture["items"].pop()
            capture["relationships"].pop("102")
            write_package(changed, self.build(capture))
            report = compare_packages(before, changed)
            self.assertEqual(report["changed"], ["101"])
            self.assertEqual(report["removed"], ["102"])

    def test_demo_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "demo"
            self.assertEqual(main(["demo", "--instance", "https://example.invalid", "--project", "1",
                                  "--mapping", str(ROOT / "mapping.example.json"), "--capture",
                                  str(ROOT / "examples/synthetic-capture.json"), "--output", str(output)]), 0)
            self.assertEqual(main(["verify", str(output)]), 0)


if __name__ == "__main__":
    unittest.main()
