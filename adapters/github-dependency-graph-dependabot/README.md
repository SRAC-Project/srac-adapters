# SRAC GitHub Dependency Graph and Dependabot Adapter

Read-only Python exporter for repository metadata, GitHub Dependency Graph SPDX SBOMs,
and Dependabot vulnerability alerts. It preserves raw GitHub responses and emits a
hash-verified evidence package. It does **not** decide safety relevance, safety
criticality, or ASIL.

Status: Phase 1 CLI implementation. **Not yet validated against a live customer
repository or GitHub Enterprise deployment.** The JSON output is adapter-local
schema version 1.0; it is not represented as a published SRAC canonical schema.

## Install

Python 3.10 or newer; runtime uses only the Python standard library.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
srac-github-dependency --help
```

## Authenticate

Set `GITHUB_TOKEN` or `GH_TOKEN` in the environment. A fine-grained token should
have only the permissions needed for the selected operations:

- Repository metadata: Metadata read.
- Default-branch and optional requested-ref commit context, plus Dependency Graph SBOM generation and retrieval: Contents read.
- Dependabot alerts: Dependabot alerts read.

Public repositories may allow some requests without authentication. Organization
policy, repository visibility, and GitHub Enterprise configuration can affect access.
Never put tokens in command-line arguments, mappings, fixtures, logs, or evidence.

## Export

```sh
srac-github-dependency export --repository OWNER/REPO --output exports/owner-repo
srac-github-dependency export --repository OWNER/REPO --ref 0123456789abcdef --output exports/owner-repo-commit
srac-github-dependency export --repository OWNER/REPO --no-alerts --output exports/sbom-only
srac-github-dependency verify exports/owner-repo
```

The adapter uses GitHub's asynchronous SBOM report workflow: request generation,
then poll the returned report URL until the SPDX JSON is available. The older
synchronous SBOM endpoint is intentionally not used. Dependabot alerts are paginated.
API calls use HTTPS and bounded retries for transient failures.

## Evidence package

A successful export creates a new directory and refuses to overwrite an existing one:

- `evidence.json` — normalized repository, dependency, relationship and alert evidence.
- `coverage.json` — source coverage, record counts and known limitations.
- `manifest.json` — SHA-256 and byte length for every other package file.
- `raw/repository-metadata.json` — original repository metadata response.
- `raw/dependency-sbom.spdx.json` — original SPDX SBOM, when requested.
- `raw/dependabot-alerts.json` — original alert responses, when requested.

Files are serialized deterministically with UTF-8 and a final newline. The package is
staged and published as a directory only after successful collection. Hashes detect
subsequent byte changes; the manifest is not signed and does not prove origin,
authenticity, completeness, or regulatory compliance.

## Critical evidence boundaries

1. A Dependabot alert is vulnerability evidence, not a safety-relevance assertion.
2. This adapter never assigns safety relevance, safety criticality, risk class, or ASIL.
3. An optional `--ref` records commit context only. GitHub's repository-level SBOM
   and Dependabot alert responses are not claimed to be pinned to that commit.
4. The Dependency Graph SBOM represents dependencies known to GitHub's graph. It
   may not describe every build, release, container, firmware image, or deployment.
5. Data visibility depends on token permissions and repository settings. Skipped or
   unavailable sources must not be interpreted as evidence of absence.
6. No repository contents, dependency manifests, alerts, or safety decisions are
   created, edited, dismissed, or deleted by this adapter.

## API references

- [GitHub SBOM REST API](https://docs.github.com/en/rest/dependency-graph/sboms)
- [GitHub Dependabot alerts REST API](https://docs.github.com/en/rest/dependabot/alerts)
- [GitHub Dependency Graph REST API](https://docs.github.com/en/rest/dependency-graph)

## Roadmap

- Phase 1: CLI export, normalization, coverage, package integrity and tests.
- Phase 2: SRAC assertion association and cross-adapter evidence exchange after the
  canonical SRAC evidence schema and assertion API are confirmed.
- Phase 3: GitHub App/Marketplace packaging only after security review and live
  repository validation.

No official GitHub Marketplace listing, GitHub endorsement, or live validation is
claimed by this initial implementation.
