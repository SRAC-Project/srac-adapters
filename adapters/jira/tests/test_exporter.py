import json

from srac_jira.exporter import build_issue_evidence, canonical_json, sha256_bytes


def test_issue_evidence_preserves_identity_and_approval_fields():
    issue = {
        "id": "10001",
        "key": "SAFE-7",
        "self": "https://example.atlassian.net/rest/api/3/issue/10001",
        "fields": {
            "project": {"id": "100", "key": "SAFE"},
            "updated": "2026-12-01T10:00:00.000+0000",
            "customfield_10042": {"value": "Approved"},
        },
    }
    evidence = build_issue_evidence(issue, ["customfield_10042"], [])
    assert evidence["source"]["issue_id"] == "10001"
    assert evidence["source"]["issue_key"] == "SAFE-7"
    assert evidence["record"]["approval_fields"]["customfield_10042"]["value"] == "Approved"
    assert evidence["evidence_notes"]["read_only"] is True


def test_canonical_json_is_stable_and_hash_is_sha256():
    a = canonical_json({"b": 2, "a": 1})
    b = canonical_json({"a": 1, "b": 2})
    assert a == b
    assert len(sha256_bytes(a)) == 64
    assert json.loads(a) == {"a": 1, "b": 2}
