# Eclipse Capella SRAC adapter

A small Eclipse workbench plug-in that exports the currently loaded Capella/EMF model resource set as a read-only SRAC evidence package. Capella is the first safety-engineering integration for the SRAC adapter family.

**Status:** initial installable plug-in source and Tycho p2 build project. The exporter is deliberately metamodel-neutral: it preserves source EClass names, IDs, attributes, references, resource URIs and extraction provenance. It does not infer safety relevance, assign ASIL, perform hazard analysis, or create/approve safety decisions.

## What it does

1. In Capella, open the project/model and select a semantic model element in the Model Explorer or a diagram.
2. Choose **SRAC > Export SRAC evidence from Capella…**.
3. Choose an output JSON file. The exporter writes evidence JSON and a SHA-256 manifest alongside it, named `<evidence filename>.manifest.json`.
4. The selected element identifies the model/resource set to export. All resources already loaded in that resource set are traversed once.

The export is a snapshot of resources loaded in the active session, not a guaranteed complete or atomic snapshot of every model fragment on disk. The coverage record makes this limitation explicit. Save the model in Capella before export if you need the current in-memory state represented.

## Build

Requirements: JDK 17, Maven 3.9+, network access to the Eclipse 2023-03 p2 repository.

From this directory run `mvn -B clean verify`. The p2 repository is assembled under `repository/target/repository`. Install it into a compatible Eclipse/Capella product using **Help > Install New Software…** and the repository directory or its hosted URL.

This project targets the Eclipse 2023-03 platform used by Capella 7.0. Compatibility with other Capella releases must be checked against the target product's installed bundle versions before publication. No official Capella endorsement or Marketplace listing is claimed.

## Runtime requirements and permissions

- Read access to the active Eclipse workbench selection and loaded EMF resources.
- No network access, telemetry, background service, credentials, or external API calls.
- No writes to the Capella model or project. Only the user-selected export files are created.
- The adapter does not access files outside the active EMF resource set.

## Evidence contract

This first version uses the adapter-local profile `srac-capella-evidence/v1`; it is not a declaration of conformance to a published canonical SRAC schema. Values are transported as authored in the source model. Safety semantics must be mapped and approved by the responsible engineering authority in a later, explicitly configured mapping profile.

The exporter retains raw attribute values and reference endpoints. Non-finite floating-point values are represented by the JSON strings `NaN`, `Infinity` or `-Infinity`. The manifest is published after the evidence. Consumers must verify its digest and byte count before using the evidence. It does not treat a feature name such as `safetyLevel`, `ASIL`, `criticality`, `approval` or `status` as authoritative without an approved mapping. A source model's existence, classification or traceability link is not itself an approved SRAC determination.

## Before production use

- Validate on a sanitized Capella 7.x sample model, including system, logical and physical architecture elements and cross-resource references.
- Confirm the loaded resource-set boundary and compare exported counts/IDs with Capella's model browser.
- Verify behavior on the specific Capella version and distribution targeted by the customer.
- Add an approved mapping profile for the customer's Capella viewpoints and safety workflow; do not ship guessed mappings.
- Map the adapter-local profile to the authoritative SRAC exchange API/schema and run conformance tests.
- Review exported metadata for customer confidentiality before sharing it.

## Development

The plug-in uses generic EMF APIs rather than linking to internal Capella implementation bundles. This reduces version coupling and lets the same exporter run in Capella's Eclipse workbench when the standard EMF bundles are present. The user-facing command requires a selected EMF object; non-model selections produce a clear error.

## License

Apache-2.0. See [LICENSE](LICENSE).


## Publication preparation

See [PUBLICATION.md](PUBLICATION.md) for the actual Capella acceptance procedure, distribution steps and Marketplace listing draft. CI runs an EMF regression test for unresolved references and manifest integrity, then retains the installable p2 repository as an Actions artifact. Extract that artifact before installing from a local directory. CI is not an actual Capella product installation test.
