"""Read-only live retrieval from IBM DOORS Next Reportable REST.

Raw XML is captured without guessing deployment-specific field names. A
verified normalizer must map the capture before SRAC generation.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urljoin
from xml.etree import ElementTree as ET


CAPTURE_FORMAT = "doors-next-srac-raw-capture/0.1"


class LiveFetchError(ValueError):
    """Invalid or unsafe live retrieval configuration."""


def _required(mapping: dict[str, Any], key: str) -> Any:
    value = mapping.get(key)
    if value is None or value == "":
        raise LiveFetchError(f"Missing required liveReportableRest setting: {key}")
    return value


def validate_live_config(config: dict[str, Any]) -> dict[str, Any]:
    settings = config.get("liveReportableRest")
    if not isinstance(settings, dict):
        raise LiveFetchError("Missing liveReportableRest object")
    base_url = str(_required(settings, "baseUrl")).rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and settings.get("allowInsecureHttp") is True
    ):
        raise LiveFetchError("baseUrl must use HTTPS (HTTP requires allowInsecureHttp=true)")
    if not parsed.netloc or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise LiveFetchError("baseUrl must be an origin only, without path, query, or fragment")
    request_path = str(_required(settings, "requestPath"))
    if not request_path.startswith("/") or request_path.startswith("//"):
        raise LiveFetchError("requestPath must be an absolute path relative to the RM application")
    if re.search(r"(?i)(password|token|authorization)=", request_path):
        raise LiveFetchError("Do not put credentials or tokens in requestPath")
    expected_uri = str(_required(settings, "expectedConfigurationUri"))
    if urlparse(expected_uri).scheme not in ("http", "https"):
        raise LiveFetchError("expectedConfigurationUri must be an HTTP(S) URI")
    pages = int(settings.get("maxPages", 5))
    delay = float(settings.get("pageDelaySeconds", 1.0))
    if pages < 1 or pages > 100:
        raise LiveFetchError("maxPages must be between 1 and 100")
    if delay < 0 or delay > 60:
        raise LiveFetchError("pageDelaySeconds must be between 0 and 60")
    return {
        **settings,
        "baseUrl": base_url,
        "requestPath": request_path,
        "expectedConfigurationUri": expected_uri,
        "maxPages": pages,
        "pageDelaySeconds": delay,
        "verifyTls": settings.get("verifyTls", True) is not False,
        "jtsContext": settings.get("jtsContext", "jts"),
        "rmContext": settings.get("rmContext", "rm"),
        "usernameEnv": settings.get("usernameEnv", "ELM_USERNAME"),
        "passwordEnv": settings.get("passwordEnv", "ELM_PASSWORD"),
    }


def _next_href(xml_bytes: bytes) -> str | None:
    try:
        return ET.fromstring(xml_bytes).attrib.get("href")
    except ET.ParseError as exc:
        raise LiveFetchError(f"Reportable REST returned invalid XML: {exc}") from exc


def fetch_live(config: dict[str, Any], output_dir: str | Path) -> dict[str, Any]:
    """Fetch bounded raw XML pages using elmclient; performs GET requests only."""
    settings = validate_live_config(config)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise LiveFetchError("Capture output directory must be empty; use a fresh directory for each run")
    try:
        import elmclient.server as elmserver
    except ImportError as exc:
        raise LiveFetchError("Install live support with: pip install '.[elm]'") from exc

    username = os.environ.get(settings["usernameEnv"]) or input(
        f"ELM username ({settings['usernameEnv']}): "
    )
    password = os.environ.get(settings["passwordEnv"]) or getpass.getpass(
        f"ELM password ({settings['passwordEnv']}): "
    )
    if not username or not password:
        raise LiveFetchError("ELM username and password are required")

    server = elmserver.JazzTeamServer(
        settings["baseUrl"], username, password,
        verifysslcerts=settings["verifyTls"],
        jtsappstring=f"jts:{settings['jtsContext']}",
        appstring="rm", cachingcontrol=2,
    )
    rm_app = server.find_app(f"rm:{settings['rmContext']}", ok_to_create=True)
    if not getattr(rm_app, "supports_reportable_rest", False):
        raise LiveFetchError("Configured RM application does not report Reportable REST support")

    first_url = rm_app.reluri(rm_app.reportablerest_baseurl + settings["requestPath"])
    pages: list[dict[str, Any]] = []
    # elmclient may return an application-relative URI; normalize it before
    # applying the cross-origin paging guard.
    next_url: str | None = urljoin(settings["baseUrl"] + "/", str(first_url))

    for number in range(1, settings["maxPages"] + 1):
        if not next_url:
            break
        if urlparse(next_url).netloc != urlparse(settings["baseUrl"]).netloc:
            raise LiveFetchError("Paging link changed host; refusing cross-origin request")
        result = rm_app.execute_get_xml(
            next_url, cacheable=False,
            remove_headers=["net.jazz.jfs.owning-context"],
            intent="Read-only SRAC evidence extraction",
        )
        xml_bytes = ET.tostring(result.getroot(), encoding="utf-8", xml_declaration=True)
        filename = f"page-{number:03d}.xml"
        with (destination / filename).open("xb") as page_file:
            page_file.write(xml_bytes)
        pages.append({
            "file": filename,
            "sha256": hashlib.sha256(xml_bytes).hexdigest(),
            "bytes": len(xml_bytes),
            "requestUrl": next_url,
        })
        href = _next_href(xml_bytes)
        next_url = urljoin(next_url, href) if href else None
        if next_url and number < settings["maxPages"]:
            time.sleep(settings["pageDelaySeconds"])

    if not pages:
        raise LiveFetchError("Reportable REST returned no pages")
    manifest = {
        "format": CAPTURE_FORMAT,
        "capturedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "sourceSystem": "IBM Engineering Requirements Management DOORS Next",
        "interface": "Reportable REST",
        "baseUrl": settings["baseUrl"],
        "requestPath": settings["requestPath"],
        "expectedConfigurationUri": settings["expectedConfigurationUri"],
        "configurationVerification": "PENDING_RESPONSE_MAPPING",
        "readOnly": True,
        "maxPages": settings["maxPages"],
        "pagesRetrieved": len(pages),
        "truncatedAtPageLimit": bool(next_url),
        "pages": pages,
        "notes": [
            "Raw XML is preserved; deployment-specific fields are not inferred.",
            "Operator-selected configuration must be verified against returned response metadata before SRAC generation.",
            "This capture is not itself an SRAC interchange document.",
        ],
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Capture bounded, read-only DOORS Next Reportable REST XML"
    )
    parser.add_argument("--config", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    try:
        config = json.loads(Path(args.config).read_text(encoding="utf-8"))
        manifest = fetch_live(config, args.output_dir)
    except (OSError, json.JSONDecodeError, LiveFetchError) as error:
        parser.error(str(error))
    print(f"Captured {manifest['pagesRetrieved']} page(s) to {args.output_dir}")
    print("Configuration verification remains pending until response mapping.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
