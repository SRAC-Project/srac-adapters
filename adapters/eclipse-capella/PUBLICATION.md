# Capella publication readiness

The Eclipse adapter is SRAC's next publication target, with Capella as its first safety-engineering integration. Publication remains pending actual product validation.

## Verified baseline

The Tycho plug-in, feature and p2 build passed on JDK 17 at commit bd74465e72c9d0ca280d1a7362a5720835189b19:
https://github.com/SRAC-Project/srac-adapters/actions/runs/49364158547

Subsequent commits must pass their own CI. The workflow retains the installable p2 directory as a downloadable artifact. Extract the artifact before selecting Local in Help > Install New Software.

## Product acceptance record (pending)

Record tester, date, exact Capella distribution/version, OS, Java version, adapter commit and artifact SHA-256.

1. Install the extracted p2 repository into a disposable Capella installation, restart, and confirm the SRAC menu.
2. Open a sanitized sample model with system, logical and physical architectures. Select a semantic EObject in Model Explorer and export to a fresh directory.
3. Verify JSON parses, IDs and references match selected source elements, source URIs are preserved, and resource coverage reflects the active session.
4. Hash the evidence file with SHA-256 and compare its bytes and size to the adjacent <evidence filename>.manifest.json.
5. Exercise cross-resource unresolved proxies; ensure export does not load previously unloaded resources. Compare resource counts before and after.
6. Export using manifest.json as the chosen evidence filename; verify evidence and manifest remain distinct.
7. Exercise no selection, cancellation, an unwritable destination and the object limit. Record errors and partial coverage.
8. Confirm model files and dirty flags are unchanged. Diagram edit-part selection is not yet guaranteed; use Model Explorer for acceptance.
9. Uninstall and restart. Attach results and sanitized fixtures to the release review.

No actual Capella installation or model acceptance result has been recorded here.

## Public distribution

After acceptance, publish the complete generated p2 directory at a stable HTTPS URL. Preserve existing site content if GitHub Pages is already used. Check content.jar/content.xml (or compressed equivalents), artifacts metadata, features and plugins from a clean client, then repeat installation using the public URL. A workflow artifact is downloadable but is not a p2 hosting endpoint.

## Marketplace listing draft

Name: SRAC Capella Evidence Exporter

Description: Exports source-authored evidence from loaded Capella/EMF resources into an adapter-local JSON profile, including identifiers, attributes, relationships, resource URIs and extraction provenance. Produces an unsigned SHA-256 integrity manifest. Runs locally without telemetry or credentials.

Category: Modeling / systems engineering (select the available matching category at submission).

License: Apache-2.0.

Support and source: https://github.com/SRAC-Project/srac-adapters

Feature ID: org.srac.adapter.capella.feature

Update site URL and tested product versions: pending acceptance and hosting.

Boundaries: does not assign safety criticality or ASIL, create or approve safety determinations, or claim a complete/atomic model snapshot. No official Eclipse or Capella endorsement is claimed.

Submit the listing only after the hosted installation passes and the owner confirms public contact, branding and listing details. Authoritative SRAC schema mapping remains a separate conformance requirement.
