# SRAC GitHub Dependency Graph and Dependabot Adapter

Read-only Python adapter that exports GitHub repository metadata, Dependency Graph SPDX SBOMs and Dependabot vulnerability alerts into an auditable SRAC evidence package. It can also import externally approved SRAC assertions and associate them with exact SBOM package identifiers. It does **not** decide safety relevance, safety criticality, risk class or ASIL.

Status: Phase 1 CLI and Phase 2 assertion-import profile implemented; offline synthetic demo and automated tests included. **Not yet validated against a live customer repository, GitHub Enterprise instance, or the governing SRAC canonical exchange contract.** The evidence and assertion-import formats are adapter-local versioned profiles.

## Install and test

Python 3.10 or newer; runtime uses only the Python standard library.

See the [privacy policy](PRIVACY.md) for the data the exporter reads and where it writes evidence.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
srac-github-dependency --help
```

## GitHub App authentication (optional)

For a managed organization deployment, register a GitHub App and install it only on
the repositories that should be assessed. The CLI can mint a short-lived installation
token at run time; no webhook server is required for this on-demand exporter.

Configure the App with these **read-only** repository permissions:

- Contents: read (repository metadata/commit context and SBOM generation).
- Dependabot alerts: read.
- Metadata: read (automatically included).

Do not grant contents write, administration write, Dependabot alerts write, or webhook
events for this CLI use case. Generate an App private key and keep it outside the
repository. Install the optional dependency and set the environment variables:

```sh
python -m pip install -e ".[app-auth]"
export GITHUB_APP_ID="your-app-id"
export GITHUB_APP_INSTALLATION_ID="your-installation-id"
export GITHUB_APP_PRIVATE_KEY_PATH="/secure/path/to/private-key.pem"
srac-github-dependency export --repository OWNER/REPO --output exports/owner-repo
```

An explicit `GITHUB_TOKEN` or `GH_TOKEN` takes precedence over App authentication.
The adapter signs a short-lived App JWT, exchanges it for an installation token, and
uses that token for read-only repository calls. The private key and generated token
are never written to the evidence package or logs. The installation-token exchange
is an authentication operation; it does not change repository data.

A GitHub App has not been registered, installed, or published by this repository.
The App owner must complete registration, permission approval, installation and
organization security review. Marketplace publication additionally requires an
operational support and privacy/security posture.

## Offline demonstration

Create a complete synthetic package without making any network calls:

```sh
srac-github-dependency demo --output exports/synthetic-demo
srac-github-dependency verify exports/synthetic-demo
```

All demonstration data is explicitly marked synthetic and must not be used as product, audit, regulatory or customer evidence.

## Authenticate for a real export

Set `GITHUB_TOKEN` or `GH_TOKEN` in the environment. Use a fine-grained token scoped to the target repository and grant only:

- Metadata: read (repository metadata).
- Contents: read (commit context and Dependency Graph SBOM).
- Dependabot alerts: read (alert retrieval).

GitHub documents Contents read for SBOM generation/retrieval and Dependabot alerts read for alert listing. GitHub currently notes that the Dependabot alerts REST API is in public preview and may change. Public repositories may permit some calls without authentication. Organization policy, repository visibility and GitHub Enterprise configuration can affect access. Never put tokens in command-line arguments, mappings, fixtures, logs or evidence.

## Export

```sh
srac-github-dependency export --repository OWNER/REPO --output exports/owner-repo
srac-github-dependency export --repository OWNER/REPO --ref 0123456789abcdef --output exports/owner-repo-commit
srac-github-dependency export --repository OWNER/REPO --no-alerts --output exports/sbom-only
srac-github-dependency export --repository OWNER/REPO --allow-partial --output exports/partial
srac-github-dependency verify exports/owner-repo
```

The adapter uses GitHub's asynchronous SBOM report workflow: request generation, then poll the returned report URL until SPDX JSON is available. The older synchronous SBOM endpoint is not used. Dependabot alerts are paginated using GitHub's response Link header. API calls use HTTPS, bounded retries for transient failures, and strip authorization/cookie headers on cross-origin redirects.

For GitHub Enterprise Server, set the API base URL and a REST API version supported by that server:

```sh
srac-github-dependency export --repository OWNER/REPO \
  --api-url https://github.example.com/api/v3 \
  --api-version 2022-11-28 \
  --output exports/owner-repo
```

Check the target GHES release's API support before use; availability of the asynchronous SBOM and Dependabot endpoints varies by GitHub product/version.

By default, an unavailable requested evidence source fails the export and no package
is published. Use `--allow-partial` when you explicitly want a package that records
unavailable sources and the associated API error; its coverage status is `partial`.
A missing alert endpoint or unavailable Dependency Graph must never be interpreted as
an empty alert list or an empty dependency graph.

The optional `--ref` records commit context; it does not pin the repository-level SBOM or alert snapshot to that commit. The adapter records default-branch head SHA before and after collection and marks the package `inconsistent` if the observed head changes during capture. A stable head still does not prove that the SBOM or alerts are commit-pinned.

## Import an externally approved SRAC assertion

An authorized engineering/safety system remains the source of truth for safety relevance. Export its approved assertion in the adapter-local profile described by [the JSON Schema](schemas/srac-github-assertion-import.schema.json), then pass it to the exporter:

```sh
srac-github-dependency export --repository OWNER/REPO --assertions assertions.json --output exports/owner-repo-with-assertions
```

Example assertion:

```json
{
  "profile": "srac-github-assertion-import/v1",
  "assertions": [{
    "assertionId": "SRAC-REQ-1042",
    "subject": {"purl": "pkg:pypi/requests@2.31.0"},
    "determinationStatus": "approved",
    "safetyRelevance": "moderate",
    "rationale": "Approved assessment based on the linked safety requirement and impact analysis.",
    "evidenceReferences": ["POL-REQ-1042", "HAZ-17"],
    "provenance": {
      "system": "Polarion",
      "artifactId": "POL-REQ-1042",
      "revision": "B",
      "approvedBy": "reviewer-identity",
      "approvedAt": "2026-12-01T10:00:00Z"
    }
  }]
}
```

Supported determination states are `approved`, `pending-review` and `undetermined`; relevance values are `none`, `low`, `moderate`, `high`, `critical` and `undetermined`. Approved assertions must include approver identity and timestamp. Association uses exact PURL or SPDX source ID. Unmatched, ambiguous and conflicting identifiers are retained and reported; the adapter never silently drops them or guesses a match. An alert's package name can identify candidate SBOM packages, but it does not prove the vulnerable version is installed.

**Interoperability boundary:** this import profile is an implementation bridge, not a declaration that this JSON shape is the published canonical SRAC API/schema. Before production use, map the profile to the authoritative SRAC exchange contract and validate it with the SRAC API owner. The adapter imports assertions without creating, changing or approving them. It preserves the raw input file and provenance in the evidence package.

## Import external component observations (for example, SCANOSS)

A scanner can provide component/file-level observations in the adapter-local
normalized profile documented by [the JSON Schema](schemas/srac-component-observation-import.schema.json).
Pass the normalized export alongside the GitHub evidence and optional SRAC assertions:

```sh
srac-github-dependency export --repository OWNER/REPO \
  --component-evidence scanoss-observations.json \
  --assertions approved-srac-assertions.json \
  --output exports/owner-repo-cross-source
```

Each observation carries an exact component PURL, source file path, scanner/source
identity, artifact and revision provenance, and optional match confidence. The
adapter associates observations with the SBOM only by exact PURL. Unmatched and
ambiguous observations remain in the package with explicit status. A file match or
scanner confidence is software-identification evidence; it does not make a component
safety relevant.

This is a normalized exchange bridge, **not a claim that the file is a native SCANOSS
export or a supported SCANOSS API integration**. A production SCANOSS connector must
map the vendor's actual output and preserve its original payload, identifiers and
revision semantics before using this profile.

## Evidence package

A successful export creates a new directory and refuses to overwrite an existing one:

- `evidence.json` — normalized repository, dependencies, relationships, alerts and imported assertions.
- `coverage.json` — source coverage, counts, consistency indicators and known limitations.
- `manifest.json` — SHA-256 and byte length for every other package file.
- `raw/repository-metadata.json` — original repository metadata.
- `raw/dependency-sbom.spdx.json` — original SPDX SBOM, when requested.
- `raw/dependabot-alerts.json` — original Dependabot alert responses, when requested.
- `raw/srac-assertions-input.json` — original assertion import, when supplied.
- Raw commit-context responses, when requested or available.

Files are serialized deterministically with UTF-8 and a final newline. The `raw/` directory retains the complete parsed source JSON objects without field normalization, but canonical serialization means these files are not byte-for-byte captures of the HTTP wire responses. The manifest hashes the exact bytes stored in the package. The package is staged and published only after successful collection. Verification checks hashes, file sizes, symlinks and unmanifested files. Hashes detect byte changes; the manifest is not signed and does not prove origin, authenticity, completeness or regulatory compliance.

## Critical evidence boundaries

1. A Dependabot alert is vulnerability evidence, not a safety-relevance assertion.
2. This adapter never assigns safety relevance, safety criticality, risk class or ASIL.
3. GitHub alert-to-SBOM association is a package-identity candidate only; version applicability is not inferred.
4. An optional `--ref` records commit context only. Repository-level SBOM and Dependabot responses are not claimed to be pinned to that commit.
5. GitHub's Dependency Graph SBOM represents dependencies known to the graph. It may not describe every build, release, container, firmware image or deployment.
6. Data visibility depends on token permissions and repository settings. Skipped or unavailable sources must not be interpreted as evidence of absence.
7. Imported SRAC assertions remain attributable to the originating system; this adapter does not author or approve them.
8. No repository contents, dependency manifests, alerts or safety decisions are created, edited, dismissed or deleted by the adapter.

## API references

- [GitHub SBOM REST API](https://docs.github.com/en/rest/dependency-graph/sboms)
- [GitHub Dependabot alerts REST API](https://docs.github.com/en/rest/dependabot/alerts)
- [GitHub Dependency Graph REST API](https://docs.github.com/en/rest/dependency-graph)

## Remaining production gates

- Live validation on an approved GitHub repository with an enabled Dependency Graph and Dependabot alerts.
- GitHub Enterprise Server compatibility testing against the target version and API base URL.
- Contract mapping and conformance testing against the authoritative SRAC assertion exchange API/schema.
- Security review, GitHub App registration and installation-flow testing before any Marketplace submission.
- Operational testing for large repositories, rate limits, report expiry, and partial/unavailable source coverage.

No official GitHub Marketplace listing, GitHub endorsement, customer deployment or live validation is claimed by this implementation.
