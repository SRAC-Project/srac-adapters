"""Evidence package writing, integrity verification, and coverage reporting."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def canonical_json(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_package(output: str | Path, evidence: dict, coverage: dict, raw: dict) -> Path:
    destination = Path(output).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FileExistsError(f"Output already exists; refusing to overwrite: {destination}")
    stage = Path(tempfile.mkdtemp(prefix=f".{destination.name}.staging-", dir=destination.parent))
    try:
        files: dict[str, bytes] = {
            "evidence.json": canonical_json(evidence),
            "coverage.json": canonical_json(coverage),
        }
        for name, payload in raw.items():
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Unsafe raw evidence filename: {name}")
            files[(Path("raw") / relative).as_posix()] = canonical_json(payload)
        for relative, content in files.items():
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        manifest = {
            "schemaVersion": "1.0",
            "packageType": "srac-github-dependency-evidence",
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "hashAlgorithm": "SHA-256",
            "files": {name: {"sha256": sha256(content), "sizeBytes": len(content)}
                      for name, content in sorted(files.items())},
            "integrityNote": "Hashes detect byte changes; this manifest is not digitally signed and does not establish authenticity.",
        }
        (stage / "manifest.json").write_bytes(canonical_json(manifest))
        os.replace(stage, destination)
        return destination
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def verify_package(path: str | Path) -> list[str]:
    root = Path(path)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return ["manifest.json is missing"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifest.json cannot be read: {exc}"]
    errors = []
    for relative, expected in manifest.get("files", {}).items():
        rel_path = Path(relative)
        if rel_path.is_absolute() or ".." in rel_path.parts:
            errors.append(f"unsafe manifest path: {relative}")
            continue
        candidate = root / rel_path
        if not candidate.is_file():
            errors.append(f"missing file: {relative}")
            continue
        content = candidate.read_bytes()
        if len(content) != expected.get("sizeBytes"):
            errors.append(f"size mismatch: {relative}")
        if sha256(content) != expected.get("sha256"):
            errors.append(f"SHA-256 mismatch: {relative}")
    return errors
