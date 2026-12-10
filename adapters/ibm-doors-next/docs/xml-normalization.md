# XML normalization for DOORS Next Reportable REST

This normalizer is deliberately **mapping-driven**. Reportable REST output
depends on the selected resource/query and deployment, so the exporter does not
pretend that one set of field names fits every DOORS Next installation.

## Workflow

1. Capture a bounded set of pages with `doors-srac-fetch`.
2. Copy `xml-mapping.example.json` to a private mapping file.
3. Inspect the actual XML pages and replace the example local-name selectors
   with paths that exist in your response.
4. Run `doors-srac-normalize-xml` to produce the normalized response JSON.
5. Run the existing `doors-srac-export` command with the product/component
   configuration. The existing exporter still validates the selected
   configuration URI and required decision fields.

Example:

```bash
doors-srac-normalize-xml --config xml-mapping.local.json --input-dir capture/ --output normalized.json
doors-srac-export --config config.local.json --input normalized.json --output srac-export.json
```

## Selector syntax

Selectors are namespace-agnostic and match XML local names:

- `artifact`: direct child named artifact
- `artifact/title`: direct child title beneath artifact
- `.//artifact`: descendant named artifact at any depth
- `@href`: attribute on the current element
- `artifact/@rdf:about` is written as `artifact/@about` (namespace prefixes are ignored)
- `*`: any direct child

For each record, map `id`, `url`, `safetyRelevance`, and `decisionStatus`.
Other fields are optional. Map configuration URI explicitly using
`configurationUri`; every page must report the same URI, and it must match
the operator-selected configuration. When you map `configurationName`, every
page must also report the same configuration name. Map evidence links under
`links`.

## Trust boundary

The normalizer requires `manifest.json` and checks that the capture is complete,
the files exactly match its page list, and each page's byte count and SHA-256
match the manifest. If capture hit the page limit before the last page, rerun
the capture into a fresh directory with a narrower query or a suitable page
limit. The normalized `_capture` object preserves verified source-page digests.

The XML parser does not infer approval from a status label, infer a
safety classification, or decide whether a record is authoritative. Values
are transported exactly as mapped. Missing required fields, missing
configuration metadata, conflicting page configurations, and configuration
mismatches fail closed.

The included unit-test XML is synthetic and exists only to test namespace
handling and mapping behavior. It is not represented as a captured IBM
response. The selectors in `xml-mapping.example.json` are illustrative and
must be adapted to the actual response before production use.
