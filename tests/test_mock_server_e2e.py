"""End-to-end tests against the local synthetic Jira REST API."""
import hashlib
import json
import threading
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from srac_jira.client import JiraClient
from srac_jira.exporter import export_evidence
from srac_jira.mock_server import create_server


def test_exporter_against_synthetic_jira_api(tmp_path: Path):
    server = create_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    base_url = f"http://{host}:{port}"
    try:
        client = JiraClient(
            base_url,
            "demo@example.invalid",
            "demo-token",
            timeout=5,
        )
        manifest = export_evidence(
            client,
            tmp_path,
            "project = SAFE ORDER BY key",
            approval_field_names=["customfield_10042"],
            include_changelog=True,
            page_size=1,
        )

        assert manifest["issue_count"] == 2
        assert [item["issue_key"] for item in manifest["issues"]] == ["SAFE-1", "SAFE-2"]

        first = json.loads((tmp_path / "SAFE-1.json").read_text())
        second = json.loads((tmp_path / "SAFE-2.json").read_text())
        assert first["record"]["approval_fields"]["customfield_10042"]["value"] == "Approved"
        assert len(first["record"]["changelog"]) == 2
        assert second["record"]["approval_fields"]["customfield_10042"] is None
        assert len(second["record"]["changelog"]) == 1
        assert first["evidence_notes"]["read_only"] is True

        manifest_bytes = json.dumps(
            manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        assert hashlib.sha256((tmp_path / "SAFE-1.json").read_bytes().rstrip(b"\n")).hexdigest() == manifest["issues"][0]["sha256"]
        assert (tmp_path / "manifest.json").read_bytes().rstrip(b"\n") == manifest_bytes

        # The synthetic API rejects writes; the exporter itself uses GET only.
        request = Request(
            base_url + "/rest/api/3/search/jql",
            data=b"{}",
            headers={"Authorization": "Basic ZGVtb0BleGFtcGxlLmludmFsaWQ6ZGVtby10b2tlbg=="},
            method="POST",
        )
        try:
            urlopen(request, timeout=5)
            assert False, "POST unexpectedly succeeded"
        except HTTPError as exc:
            assert exc.code == 405
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
