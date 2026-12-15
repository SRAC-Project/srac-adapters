# SRAC adapters

Adapters for exchanging engineering evidence with Safety Relevance Assertion Capability (SRAC).

- [IBM DOORS Next](adapters/ibm-doors-next/) exports evidence from explicitly selected DOORS Next configurations.
- [Polarion](https://github.com/SRAC-Project/srac-polarion) exports selected work item evidence. Its evaluation kit is linked from [Polarion Extensions](https://extensions.polarion.com/extensions/512-polarion-evidence-exporter-for-srac-evaluation).
- [Jira Cloud](adapters/jira/) exports issue-level engineering and governance evidence.
- [Jama Connect](adapters/jama/) exports project or baseline evidence, preserving configured assertions and provenance.
- [Ansys medini analyze](adapters/ansys-medini/) converts ReqIF exports of safety goals and requirements into SRAC evidence.
- [Eclipse Capella](adapters/eclipse-capella/) provides a read-only EMF evidence exporter for Capella's loaded model resource set.
- [GitHub Dependency Graph and Dependabot](adapters/github-dependency-graph-dependabot/) exports repository dependency SBOM and vulnerability-alert evidence. It does not determine safety relevance.
