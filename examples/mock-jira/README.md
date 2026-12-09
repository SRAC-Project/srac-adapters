# Offline Jira validation

This example runs a local, fictional Jira Cloud REST API so the exporter can be
exercised without an Atlassian tenant or API token.

## Terminal 1: start the synthetic API

From the repository root:

```bash
python -m srac_jira.mock_server
```

The server binds to `127.0.0.1:8765` by default and serves two fictional issues,
approval-field values, two pages of search results, and paginated changelog data.
It accepts only authenticated GET requests. POST, PUT, PATCH, and DELETE return
HTTP 405. Do not expose this development server to a network.

Default local-only credentials:

- Email: `demo@example.invalid`
- Token: `demo-token`

These are test credentials, not real Jira credentials.

## Terminal 2: run the real exporter against the synthetic API

```bash
export JIRA_BASE_URL="http://127.0.0.1:8765"
export JIRA_EMAIL="demo@example.invalid"
export JIRA_API_TOKEN="demo-token"
export JIRA_JQL="project = SAFE ORDER BY key"
export JIRA_APPROVAL_FIELDS="customfield_10042"
python -m srac_jira.cli --output ./synthetic-export --include-changelog
```

Expected result: two JSON issue records and a SHA-256 manifest in
`synthetic-export/`. All records and people in this example are fictional.

## Automated end-to-end test

```bash
pip install -e ".[dev]"
pytest -q
```

The test starts the synthetic API on an ephemeral loopback port, invokes the
same `JiraClient` and `export_evidence` code used by the command-line exporter,
and verifies pagination, changelog retrieval, approval-field handling, hashes,
manifest integrity, and write-method rejection.

## What this does not prove

This validates client/exporter behavior against a controlled Jira-shaped API.
It does not prove Atlassian tenant authentication, tenant-specific custom-field
configuration, permission behavior, or live Jira Cloud compatibility. Those
still require a real Jira Cloud environment.
