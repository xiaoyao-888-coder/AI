"""Verify the exact released source/data/video bytes using only the Python standard library."""
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = json.loads((root / "SOURCE_MANIFEST.json").read_text(encoding="utf-8-sig"))
    if manifest.get("schema_version") != 1 or manifest.get("hash_algorithm") != "SHA-256":
        raise SystemExit("Unsupported manifest format")
    records = manifest["files"]
    errors, seen, total, checked = [], set(), 0, 0
    for record in records:
        name = record["path"]
        rel = PurePosixPath(name)
        if rel.is_absolute() or ".." in rel.parts or "\\" in name or ":" in name or not rel.parts:
            errors.append({"path": name, "error": "unsafe relative path"})
            continue
        if name in seen or name == "SOURCE_MANIFEST.json":
            errors.append({"path": name, "error": "duplicate or self-referential entry"})
            continue
        seen.add(name)
        target = root.joinpath(*rel.parts)
        if not target.resolve().is_relative_to(root) or target.is_symlink():
            errors.append({"path": name, "error": "path escapes the release"})
            continue
        if not re.fullmatch(r"[0-9a-f]{64}", record["sha256"]):
            errors.append({"path": name, "error": "invalid SHA256"})
            continue
        try:
            size = target.stat().st_size
            digest = hashlib.sha256()
            with target.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
        except OSError as error:
            errors.append({"path": name, "error": error.__class__.__name__})
            continue
        checked += 1
        total += size
        if size != record["size_bytes"] or digest.hexdigest() != record["sha256"]:
            errors.append({"path": name, "error": "size or SHA256 differs"})
    if len(records) != manifest["file_count"] or total != manifest["total_bytes"]:
        errors.append({"path": "SOURCE_MANIFEST.json", "error": "aggregate count or size differs"})
    receipt = {"passed": not errors, "files_checked": checked, "total_bytes": total,
               "scope": "manifest files only; local runtime files are not included", "errors": errors}
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
