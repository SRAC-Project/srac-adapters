"""Convert GitHub SPDX SBOM and Dependabot alerts into neutral SRAC evidence."""
from __future__ import annotations

from urllib.parse import unquote


def _purl(package: dict) -> str | None:
    for ref in package.get("externalRefs", []) or []:
        if (ref.get("referenceType") or "").lower() == "purl":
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


def _purl_identity(purl: str | None) -> tuple[str | None, str | None]:
    if not purl or not purl.startswith("pkg:"):
        return None, None
    body = purl[4:].split("#", 1)[0].split("?", 1)[0]
    package_type, separator, remainder = body.partition("/")
    if not separator:
        return package_type.lower(), None
    name = remainder.rsplit("@", 1)[0].rstrip("/")
    return package_type.lower(), unquote(name).lower()


def normalize_alert(alert: dict) -> dict:
    dependency = alert.get("dependency", {}) or {}
    package = dependency.get("package", {}) or {}
    advisory = alert.get("security_advisory", {}) or {}
    vulnerability = alert.get("security_vulnerability", {}) or {}
    cvss = advisory.get("cvss") or {}
    cvss_severities = advisory.get("cvss_severities", {}) or {}
    epss = advisory.get("epss", {}) or {}
    advisory_vulnerabilities = []
    for entry in advisory.get("vulnerabilities", []) or []:
        entry_package = entry.get("package", {}) or {}
        patched = entry.get("first_patched_version") or {}
        advisory_vulnerabilities.append({
            "ecosystem": entry_package.get("ecosystem"),
            "name": entry_package.get("name"),
            "severity": entry.get("severity"),
            "vulnerableVersionRange": entry.get("vulnerable_version_range"),
            "firstPatchedVersion": patched.get("identifier"),
        })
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
        "dismissedBy": (alert.get("dismissed_by") or {}).get("login"),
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
            "description": advisory.get("description"),
            "severity": advisory.get("severity") or vulnerability.get("severity"),
            "cvss": cvss.get("score") if isinstance(cvss, dict) else None,
            "cvssVector": cvss.get("vector_string") if isinstance(cvss, dict) else None,
            "cvssSeverities": cvss_severities,
            "epss": epss,
            "identifiers": advisory.get("identifiers", []),
            "cwes": advisory.get("cwes", []),
            "references": advisory.get("references", []),
            "publishedAt": advisory.get("published_at"),
            "withdrawnAt": advisory.get("withdrawn_at"),
            "vulnerableVersionRange": vulnerability.get("vulnerable_version_range"),
            "firstPatchedVersion": (vulnerability.get("first_patched_version") or {}).get("identifier"),
            "advisoryVulnerabilities": advisory_vulnerabilities,
        },
        "sourceEvidence": "github-dependabot-alert",
        "safetyRelevance": "undetermined",
        "safetyDeterminationNote": "A vulnerability alert is not a safety-relevance determination.",
    }


_ECOSYSTEM_TO_PURL = {
    "npm": "npm", "pip": "pypi", "python": "pypi", "rubygems": "gem",
    "maven": "maven", "nuget": "nuget", "go": "golang", "rust": "cargo",
    "cargo": "cargo", "composer": "composer", "pub": "pub",
}


def correlate_alerts(packages: list[dict], alerts: list[dict]) -> list[dict]:
    """Suggest package-identity candidates without claiming the installed version is vulnerable."""
    result = []
    for alert in alerts:
        item = normalize_alert(alert)
        alert_package = item["package"]
        ecosystem = _ECOSYSTEM_TO_PURL.get((alert_package.get("ecosystem") or "").lower())
        name = (alert_package.get("name") or "").lower()
        candidates = []
        for package in packages:
            purl_type, purl_name = _purl_identity(package.get("purl"))
            package_name = (package.get("name") or "").lower()
            identity_matches = name and (package_name == name or (purl_name and purl_name.split("/")[-1] == name))
            ecosystem_matches = not ecosystem or not purl_type or purl_type == ecosystem
            if identity_matches and ecosystem_matches:
                candidates.append(package)
        item["candidatePackageSourceIds"] = [p.get("sourceId") for p in candidates]
        if len(candidates) == 1:
            item["matchStatus"] = "candidate-only-version-not-verified"
        elif len(candidates) > 1:
            item["matchStatus"] = "ambiguous-package-candidates"
        else:
            item["matchStatus"] = "no-package-candidate"
        item["matchLimitation"] = "Dependabot alert package identity does not prove that a matching vulnerable version is present in the captured SBOM."
        result.append(item)
    return result
