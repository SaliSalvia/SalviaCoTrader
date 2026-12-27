#!/usr/bin/env python3
"""Release version consistency gate (stdlib only).

Checks that the Android app versionName/versionCode and the backend/engine
versions agree, and (for a tag build) that the git tag is exactly ``v<versionName>``.

Usage:
    python3 scripts/check_versions.py
    python3 scripts/check_versions.py --tag v2.3.0
    python3 scripts/check_versions.py --print-version --tag v2.3.0
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_VERSION_NAME_RE = re.compile(r'^\s*versionName\s*=\s*"([^"]+)"', re.MULTILINE)
_VERSION_CODE_RE = re.compile(r'^\s*versionCode\s*=\s*(\d+)', re.MULTILINE)
_APP_VERSION_RE = re.compile(r'^\s*app_version:\s*str\s*=\s*"([^"]+)"', re.MULTILINE)
_ENGINE_VERSION_RE = re.compile(r'^ENGINE_VERSION\s*=\s*"([^"]+)"', re.MULTILINE)
_KOTLIN_ENGINE_DEFAULT_RE = re.compile(r'val engineVersion: String = "([^"]+)"')


def _first(pattern: re.Pattern, text: str, label: str, errors: list) -> str:
    match = pattern.search(text)
    if not match:
        errors.append(f"{label}: not found")
        return ""
    return match.group(1)


def collect_versions(root: Path = ROOT):
    """Return (versions dict, list of human-readable errors)."""
    errors: list = []
    try:
        gradle = (root / "app/build.gradle.kts").read_text(encoding="utf-8")
        config = (root / "backend/app/config.py").read_text(encoding="utf-8")
        schemas = (root / "backend/app/schemas.py").read_text(encoding="utf-8")
        api_client = (root / "app/src/main/java/com/example/data/remote/BourseApiClient.kt").read_text(encoding="utf-8")
        models = (root / "app/src/main/java/com/example/data/model/BourseModels.kt").read_text(encoding="utf-8")
    except OSError as exc:
        return {}, [f"cannot read version files: {exc}"]

    version_name = _first(_VERSION_NAME_RE, gradle, "app/build.gradle.kts versionName", errors)
    version_code_raw = _first(_VERSION_CODE_RE, gradle, "app/build.gradle.kts versionCode", errors)
    app_version = _first(_APP_VERSION_RE, config, "backend/app/config.py app_version", errors)
    engine_version = _first(_ENGINE_VERSION_RE, schemas, "backend/app/schemas.py ENGINE_VERSION", errors)
    kotlin_defaults = {
        "BourseApiClient.kt": _KOTLIN_ENGINE_DEFAULT_RE.findall(api_client),
        "BourseModels.kt": _KOTLIN_ENGINE_DEFAULT_RE.findall(models),
    }
    versions = {
        "version_name": version_name,
        "version_code": int(version_code_raw) if version_code_raw.isdigit() else 0,
        "app_version": app_version,
        "engine_version": engine_version,
        "kotlin_defaults": kotlin_defaults,
    }

    if version_name and not re.fullmatch(r"\d+\.\d+\.\d+", version_name):
        errors.append(f"versionName must be X.Y.Z, got {version_name!r}")
    if version_code_raw and not (version_code_raw.isdigit() and int(version_code_raw) > 0):
        errors.append(f"versionCode must be a positive integer, got {version_code_raw!r}")
    if version_name and app_version != version_name:
        errors.append(f"backend app_version ({app_version}) != Android versionName ({version_name})")
    if version_name and engine_version != version_name:
        errors.append(f"backend ENGINE_VERSION ({engine_version}) != Android versionName ({version_name})")
    for filename, values in kotlin_defaults.items():
        if not values:
            errors.append(f"{filename}: engineVersion default not found")
        for value in values:
            if version_name and value != version_name:
                errors.append(f"{filename}: engineVersion default ({value}) != Android versionName ({version_name})")
    return versions, errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check SalviaCoTrader version consistency.")
    parser.add_argument("--root", default=str(ROOT), help="Repository root (default: parent of scripts/)")
    parser.add_argument("--tag", default="", help="Release tag to validate (must equal v<versionName>)")
    parser.add_argument("--print-version", action="store_true", help="Print only versionName on success")
    args = parser.parse_args(argv)

    versions, errors = collect_versions(Path(args.root))
    version_name = versions.get("version_name", "")
    tag = args.tag.strip()
    if tag:
        expected_tag = f"v{version_name}"
        if tag != expected_tag:
            errors.append(f"git tag {tag!r} != {expected_tag!r} (bump versions in app/backend before tagging)")

    if errors:
        for err in errors:
            print(f"VERSION_CHECK FAILED: {err}", file=sys.stderr)
        return 1
    if args.print_version:
        print(version_name)
        return 0
    print(
        f"VERSION_CHECK OK: versionName={version_name} versionCode={versions['version_code']} "
        f"backend={versions['app_version']} engine={versions['engine_version']}"
        + (f" tag={tag}" if tag else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
