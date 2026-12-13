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
            if relative.is_absolute() or ".." in relative.parts or not name:
                raise ValueError(f"Unsafe raw evidence filename: {name}")
            package_name = (Path("raw") / relative).as_posix()
            if package_name in files or package_name == "manifest.json":
                raise ValueError(f"Duplicate package path: {package_name}")
            files[package_name] = canonical_json(payload)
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
    if root.is_symlink() or not root.is_dir():
        return ["package path is not a regular directory"]
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        return ["manifest.json is missing or is not a regular file"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifest.json cannot be read: {exc}"]
    if not isinstance(manifest, dict) or manifest.get("hashAlgorithm") != "SHA-256":
        return ["manifest has an unsupported or missing hashAlgorithm"]
    declared = manifest.get("files")
    if not isinstance(declared, dict):
        return ["manifest.files must be an object"]
    errors = []
    expected_paths = set(declared)
    for relative, expected in declared.items():
        rel_path = Path(relative)
        if rel_path.is_absolute() or ".." in rel_path.parts or not relative:
            errors.append(f"unsafe manifest path: {relative}")
            continue
        candidate = root / rel_path
        try:
            if candidate.is_symlink() or not candidate.resolve().is_relative_to(root.resolve()):
                errors.append(f"unsafe symlink or escaped path: {relative}")
                continue
        except OSError:
            errors.append(f"cannot resolve package path: {relative}")
            continue
        if not candidate.is_file():
            errors.append(f"missing file: {relative}")
            continue
        if not isinstance(expected, dict) or not isinstance(expected.get("sizeBytes"), int) or not isinstance(expected.get("sha256"), str):
            errors.append(f"invalid manifest entry: {relative}")
            continue
        content = candidate.read_bytes()
        if len(content) != expected["sizeBytes"]:
            errors.append(f"size mismatch: {relative}")
        if sha256(content) != expected["sha256"]:
            errors.append(f"SHA-256 mismatch: {relative}")
    actual_paths = set()
    for candidate in root.rglob("*"):
        relative = candidate.relative_to(root).as_posix()
        if candidate.is_symlink():
            errors.append(f"symlink is not allowed in package: {relative}")
        elif candidate.is_file() and relative != "manifest.json":
            actual_paths.add(relative)
    for extra in sorted(actual_paths - expected_paths):
        errors.append(f"unmanifested file: {extra}")
    for missing in sorted(expected_paths - actual_paths):
        if not any(missing in error for error in errors):
            errors.append(f"missing manifest file: {missing}")
    return errors
