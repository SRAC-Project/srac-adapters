# Capella publication verification

Publisher names: Sudip Datta and Devashri Datta.

## Automated product installation passed

On December 14, 2026, the feature was installed using the p2 director into the official Capella 7.0.1.202503211540 Linux x86_64 distribution with Java 17. The installed adapter version was 0.1.0.202612142212.

Verification run: https://github.com/SRAC-Project/srac-adapters/actions/runs/49405884448

The check launched a verification application in the actual Capella runtime and confirmed:
- Feature installation and exporter class loading.
- SRAC command and menu contribution registration.
- Loading the published Capella 7.0.0 In-Flight Entertainment model without resource errors.
- Exported SystemEngineering, SystemAnalysis, LogicalArchitecture and PhysicalArchitecture evidence.
- Evidence JSON parsing, SHA-256 and byte-size agreement with its separate manifest.
- No additional resources loaded during export and unchanged sample files.

The run artifacts contain installation results, installed roots, evidence, manifest and download hashes. The verification application is excluded from the distributable feature.

Scope: automated installation and runtime export. Interactive native save-dialog behavior, diagram selection, uninstall/reinstall and customer-specific safety mappings are not covered. Only Linux with the named Capella distribution is claimed as tested.

## Public update site

https://srac-project.github.io/srac-adapters/eclipse-capella/

Versioned location: https://srac-project.github.io/srac-adapters/eclipse-capella/0.1.0/

Hosted on the repository's gh-pages branch, with HTTPS enforced. Install with Help > Install New Software, select SRAC Capella Evidence Exporter and restart. The distribution feature ID is org.srac.adapter.capella.feature; its p2 installation unit is org.srac.adapter.capella.feature.feature.group.

CI includes a separate installation check against the public URL. Consult the latest run for that check's result.

## Marketplace metadata

Solution: SRAC Capella Evidence Exporter
Publisher: Sudip Datta and Devashri Datta
Status: Alpha
License: Apache-2.0
Category: Modeling
Market: Tools
Java: 17 minimum
Eclipse platform: 2023-03
Tested product: Capella 7.0.1 on Linux/GTK

Marketplace submission and moderation state must be verified from the submission receipt; preparing this file alone does not constitute submission.

## Evidence boundaries

The adapter does not assign ASIL or safety criticality, create or approve safety determinations, or modify Capella models. It exports loaded resources only, without a complete or atomic model snapshot claim. The adapter-local profile does not claim canonical SRAC exchange conformance. Unsigned hashes establish integrity, not authenticity. No official Eclipse or Capella endorsement is claimed.
