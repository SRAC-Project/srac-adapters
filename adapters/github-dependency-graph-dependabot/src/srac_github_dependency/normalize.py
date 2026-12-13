"""Convert GitHub SPDX SBOM and Dependabot alerts into neutral SRAC evidence."""


def _purl(package: dict) -> str | None:
    for ref in package.get("externalRefs", []) or []:
        if ref.get("referenceType", "").lower() == "purl":
            return ref.get("referenceLocator")
    return None


def normalize_spdx(sbom: dict) -> tuple[list[dict], list[dict]]:
    packages = []
    for package in sbom.get("packages", []) or []:
        packages.append({
            "sourceId": package.get("SPDXID"),
            "name": package.get("name"),
            "version": package.get("versionInfo"),
            "purl": _purl(package),
            "downloadLocation": package.get("downloadLocation"),
            "licenseDeclared": package.get("licenseDeclared"),
            "licenseConcluded": package.get("licenseConcluded"),
            "supplier": package.get("supplier"),
            "sourceEvidence": "github-dependency-graph-sbom",
        })
    relationships = []
    for relation in sbom.get("relationships", []) or []:
        relationships.append({
            "type": relation.get("relationshipType"),
            "from": relation.get("spdxElementId"),
            "to": relation.get("relatedSpdxElement"),
        })
    return packages, relationships


def normalize_alert(alert: dict) -> dict:
    dependency = alert.get("dependency", {}) or {}
    package = dependency.get("package", {}) or {}
    advisory = alert.get("security_advisory", {}) or {}
    vulnerability = alert.get("security_vulnerability", {}) or {}
    cvss = advisory.get("cvss", {})
    return {
        "sourceId": alert.get("number"),
        "htmlUrl": alert.get("html_url"),
        "state": alert.get("state", "unknown"),
        "createdAt": alert.get("created_at"),
        "updatedAt": alert.get("updated_at"),
        "fixedAt": alert.get("fixed_at"),
        "dismissedAt": alert.get("dismissed_at"),
        "dismissedReason": alert.get("dismissed_reason"),
        "dismissedComment": alert.get("dismissed_comment"),
        "package": {
            "ecosystem": package.get("ecosystem"),
            "name": package.get("name"),
            "manifestPath": dependency.get("manifest_path"),
            "scope": dependency.get("scope"),
            "relationship": dependency.get("relationship"),
            "versionRequirement": dependency.get("version_requirement"),
        },
        "vulnerability": {
            "ghsaId": advisory.get("ghsa_id"),
            "cveId": advisory.get("cve_id"),
            "summary": advisory.get("summary"),
            "severity": advisory.get("severity"),
            "cvss": cvss.get("score") if isinstance(cvss, dict) else None,
            "vulnerableVersionRange": vulnerability.get("vulnerable_version_range"),
            "firstPatchedVersion": (vulnerability.get("first_patched_version") or {}).get("identifier"),
        },
        "sourceEvidence": "github-dependabot-alert",
        "safetyRelevance": "undetermined",
        "safetyDeterminationNote": "A vulnerability alert is not a safety-relevance determination.",
    }


def correlate_alerts(_packages: list[dict], alerts: list[dict]) -> list[dict]:
    """Keep alerts unlinked: alert payloads do not reliably identify an installed package version."""
    result = []
    for alert in alerts:
        item = normalize_alert(alert)
        item["matchedPackageSourceId"] = None
        item["matchStatus"] = "not-correlated"
        result.append(item)
    return result
