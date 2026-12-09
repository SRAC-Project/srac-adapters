# SRAC Jira Evidence Exporter

A free, open-source, **read-only** Jira Cloud exporter that packages issue-level engineering and governance evidence for Safety Relevance Assertion Capability (SRAC) evaluation.

Jira remains the system of record. This tool does not create, edit, transition, comment on, or otherwise modify Jira issues.

## What it exports

- Jira issue identity: immutable numeric issue ID, issue key, REST self link, project key and project ID.
- Configurable issue context: summary, description, type, status, priority, labels, components, versions, relationships, people fields and timestamps.
- Configurable approval/review fields (supply Jira field IDs, such as `customfield_10042`).
- Optional issue changelog, including author, timestamp and field changes.
- One canonical JSON evidence file per issue, plus a manifest containing SHA-256 hashes.

**Evidence boundary:** Jira's `updated` timestamp and changelog are revision context, not a universal immutable revision/baseline identifier. Approval fields are exported verbatim; their existence does not prove that a safety determination was approved. SRAC assertions and safety classifications remain outside Jira unless explicitly modeled there.

## Requirements

- Python 3.10+
- Jira Cloud account with Browse Projects permission for target issues
- Jira API token and read access to required issue fields/changelog

## Install

```bash
git clone https://github.com/SRAC-Project/srac-jira.git
cd srac-jira
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate
pip install -e .
```

## Configure and run

Create an Atlassian API token and set environment variables. Never commit credentials.

```bash
export JIRA_BASE_URL="https://your-company.atlassian.net"
export JIRA_EMAIL="you@example.com"
export JIRA_API_TOKEN="YOUR_TOKEN"
export JIRA_JQL='project = SAFE ORDER BY key'
export JIRA_APPROVAL_FIELDS='customfield_10042,customfield_10043'
python -m srac_jira.cli --output ./exports
```

To include issue changelog history:

```bash
python -m srac_jira.cli --output ./exports --include-changelog
```

Alternatively run `srac-jira-export --jql 'project = SAFE'`. Tune `JIRA_PAGE_SIZE` and `JIRA_TIMEOUT` through environment variables.

## Output

```text
exports/
  SAFE-1.json
  SAFE-2.json
  manifest.json
```

Each issue file contains source identity, returned Jira fields, configured approval fields, optional changelog, and evidence-boundary notes. The manifest lists filenames and SHA-256 digests. Hashes cover canonical JSON bytes without the final newline.

## Security and limitations

- API token uses HTTP Basic authentication over HTTPS; keep it in an environment variables or secret manager.
- Use a least-privilege Jira account with read access only.
- Export files may contain personal or confidential project information; apply organizational retention and access controls.
- The exporter issues only HTTP GET requests. It never writes to Jira.
- Search uses `/rest/api/3/search/jql` with continuation-token pagination. Changelog retrieval uses Jira's issue changelog endpoint.
- Changelog completeness depends on permissions and Jira API behavior. Validate critical evidence against authoritative records.
- The package is not a signed attestation. For chain-of-custody, archive the export and manifest immutably and sign the manifest in your release process.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

## License

Apache-2.0. See [LICENSE](LICENSE).
