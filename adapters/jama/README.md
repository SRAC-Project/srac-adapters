# SRAC Adapter for Jama Connect

Read-only Python adapter following the evidence principles in
[SRAC Polarion](https://github.com/SRAC-Project/srac-polarion): source identity,
revision context separate from extraction time, explicit unknowns, coverage,
provenance, and SHA-256 integrity checks. It preserves configured source assertions;
it does not decide that an item or component is safety relevant.

Status: initial implementation with synthetic and mocked API tests. **Not yet
validated against a live Jama instance.** No official Jama listing or endorsement
is claimed. This is an adapter-local versioned JSON format, not a claim of validation
against a published common SRAC schema.

## Install and try without Jama

Python 3.10 or newer; runtime uses only the standard library. From this directory:

```sh
python -m pip install -e .
srac-jama demo --instance https://example.invalid --project 1 --mapping mapping.example.json --capture examples/synthetic-capture.json --output exports/demo
srac-jama verify exports/demo
python -m unittest discover -s tests -v
```

The demo makes no network calls. Every output identifies its origin as `synthetic`.
The generated package contains `evidence.json`, `coverage.json`, and `manifest.json`.
The manifest hashes the exact bytes of the other two files, including final newlines.
It is not signed; hashes do not establish authenticity or compliance.

## Export from Jama

Use an API-enabled account with read access to the approved project. Check the
licensing and API permissions with your Jama administrator; Jama currently documents
a Named Creator requirement. Obtain an OAuth bearer access token separately and set
`JAMA_ACCESS_TOKEN` in your environment. Never put credentials in mappings, source
URLs, fixtures, or Git. Refresh an expired token before starting a new export;
automatic token acquisition and renewal are not implemented.

```sh
srac-jama export --instance https://your-company.jamacloud.com --project 123 --mapping mapping.local.json --output exports/current
srac-jama export --instance https://your-company.jamacloud.com --project 123 --baseline 456 --mapping mapping.local.json --output exports/baseline-456
srac-jama verify exports/baseline-456
srac-jama compare exports/baseline-456 exports/current
```

Use the instance root URL (including a deployment context path if applicable),
without `/rest/v1`. API calls are GET only over HTTPS with certificate verification;
redirects are rejected. No source records, reviews, or baselines are created or changed.
An expired token or denied endpoint rejects the export. Transient 429/502/503/504
responses receive bounded retries. Pagination requires count-bearing Jama pageInfo
metadata and fails on missing, inconsistent, changing, or nonadvancing counts.
The configurable page size is at most 50.

## Configure your actual schema

`mapping.example.json` contains **fictional** item type IDs and field names.
Start with an empty mapping (`{"itemTypes": {}, "fields": {}}`) to inspect the
retrieved raw items and item type definitions, then configure the IDs and internal
field names from your own instance. Repeat the export with the approved mapping.
Only item types present in the selected export are discovered. No universal Jama
safety schema is assumed.

`itemTypes` maps numeric Jama type IDs to descriptive roles (Requirement, Hazard,
Risk, etc.). All visible items in the selected scope are retained, including
unmapped types. `fields` maps these optional semantic names to Jama field names:

| Semantic name | Meaning |
| --- | --- |
| safetyRelevance | Explicit source assertion; false is preserved as false |
| safetyClass | Source safety classification |
| riskClassification | Configured risk category or record field |
| componentId | Source component identifier or link value |
| approvalState | Ordinary source approval field, not a signature |

Missing, null, or unmapped values become `unknown`. Values, including picklist IDs,
are copied without interpretation. The raw record and item type definitions remain
available for audit. Approval identity, timing, signed review decisions, and
electronic signatures are not inferred from status or modified timestamps.

## Scope and limitations

Current mode retrieves project items and both upstream and downstream relationship
records per item. Baseline mode retrieves the selected baseline metadata,
versioned items, and **baseline versioned relationships** per item; it never falls
back to current links. Relationship responses remain in their original shape,
including available role, suspect, direction, and endpoint/version information.
Relationships may reference items outside the selected scope; those targets are
not recursively exported. The same relationship can appear under both endpoints.
Relationship type IDs are preserved; their definitions are not separately resolved.

The adapter preserves the returned `id`, `documentKey`, `version`, `modifiedDate`,
project, baseline, raw fields, and extraction timestamp separately. It requires
baseline/item project metadata to match the requested project. Instance versions
with different response envelopes must be evaluated before live use; unsupported
shapes fail instead of silently substituting current evidence. Current item type
definitions may differ from those in force at baseline creation.

An export covers what the API account can see. Current traversal is non-atomic,
so equal page counts do not prove that records remained unchanged during capture.
History, attachments, review decisions, and electronic signatures are not retrieved.
No baselines are enumerated in current mode; specify a baseline ID explicitly.
The coverage report records these gaps even when traversal succeeds.

Exports are staged and published as a new directory only after every required
request succeeds. An interrupted operation has no published complete package.
Existing directories are rejected, including prior exports. Temporary staging
directories may remain after forced process termination and are not valid exports.

Comparison verifies both packages, requires identical source instance, project,
mapping and data origin, and reports added, removed, and changed records. It ignores
extraction time and the selected baseline ID when comparing record content.
Differences include raw fields, versions, and relationships; relationship ordering
or differing endpoint shapes can also produce changes. Results describe observed
evidence changes, not a transitive safety impact assessment.

## Live validation still required

Validate with an approved test project containing a requirement, hazard, explicit
safety fields, their relationship, and preferably two baselines. Confirm item IDs,
versions, schema definitions, pagination, permissions, and historical link fidelity
against the instance Swagger documentation and UI. Test an expired token and a
denied relationship request. Keep customer evidence and credentials out of Git.

API references:

- [Jama baseline items and versioned relationships](https://support.jamasoftware.com/hc/en-us/articles/41820804985101-Retrieving-Baseline-Items-and-Relationships-via-the-Jama-API)
- [Jama REST client reference](https://jamasoftware-ps.github.io/py-jama-rest-client/py_jama_rest_client/client.html)
- [Jama OAuth authentication](https://support.jamasoftware.com/hc/en-us/articles/20466885006861-API-Authentication-Generating-an-OAuth-Bearer-Token-for-REST-API-Requests)

Publishing this adapter does not establish an official integration listing. Jama
development access, live validation, and any partnership submission remain separate
activities.
