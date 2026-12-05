# DOORS Next SRAC Exporter

A read-only reference exporter for converting selected IBM Engineering
Requirements Management / DOORS Next lifecycle records into a portable
Safety Relevance Assertion Capability (SRAC) interchange document.

DOORS Next remains authoritative. The exporter does not write to DOORS Next,
infer safety relevance, assign ASIL, perform hazard analysis, or approve a
safety decision. It transports already-authored lifecycle information and
binds it to an explicit product and software-component identity.

## Architecture

The workflow has three stages:

1. **Live raw capture:** bounded, read-only Reportable REST retrieval using the
   community-maintained IBM ELM Python Client. Raw XML pages and SHA-256 hashes
   are preserved. This is not an IBM-supported or IBM-endorsed integration.
2. **Configurable XML normalization:** a namespace-agnostic, mapping-driven
   parser converts captured XML into the normalized JSON shape. Field and
   configuration selectors must be mapped against the actual deployment
   response; unknown fields are never guessed.
3. **SRAC conversion:** the existing exporter validates the explicitly
   selected configuration, product/component identity, safety-relevance
   outcome, decision status, and evidence provenance before producing SRAC.

See [XML normalization](docs/xml-normalization.md) and
[live capture](docs/live-reportable-rest.md).

## Offline demonstrator

Run the normalized fixture workflow:

```powershell
python -m doors_srac_exporter --config config.example.json --input fixtures/reportable-rest-response.json --output srac-export.json
python -m doors_srac_exporter --validate srac-export.json
```

## Live workflow

Install the optional ELM client dependency:

```bash
python -m pip install -e ".[elm]"
```

Set credentials in environment variables, copy `live.example.json` to a
private local file, and configure a deployment-verified request path and
selected configuration URI:

```bash
doors-srac-fetch --config live.local.json --output-dir capture/
```

Then adapt `xml-mapping.example.json` to the actual XML response and run:

```bash
doors-srac-normalize-xml --config xml-mapping.local.json --input-dir capture/ --output normalized.json
doors-srac-export --config config.local.json --input normalized.json --output srac-export.json
```

The normalizer fails closed when configuration metadata is absent, conflicts
across pages, or does not match the operator-selected configuration. Required
artifact selectors are explicit. The included XML unit-test fixture is
synthetic and is not represented as an IBM-captured response.

## Tests

```bash
python -m unittest discover -s tests -v
```

## Security and deployment notes

- Use an organization-approved, least-privilege read-only identity.
- Never commit credentials, tokens, or real lifecycle records.
- Keep TLS verification enabled.
- Scope Reportable REST requests narrowly and limit page counts; broad exports
  can impose significant load on an ELM server.
- Verify that the query is pinned to the intended stream or baseline.
- Source URLs and evidence links remain subject to DOORS Next access controls.

## Status

This is a reference implementation, not an IBM product integration. The
capture adapter and configurable XML parser are implemented, but the mapping
file must be tailored to a real deployment and validated against its actual
response before production use. Approval/reviewer fields are transported only
when explicitly mapped; their semantics and authority must be verified by the
deployment owner.
