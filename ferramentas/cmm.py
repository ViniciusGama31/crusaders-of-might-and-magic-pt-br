"""Read-only extraction and staged localization builds for Crusaders PC."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from cmm_formats import (
    extract_records, read_sound, rewrite_items, rewrite_messages, rewrite_sound,
    rewrite_zip, sha256, stage_pe, validate_target,
)
from cmm_fonts import build_font_files
from cmm_textures import export_ui, texture_replacements

FORMAT_VERSION = 3
INPUTS = (
    "script/data.czx", "script/messages.ctx", "script/items.ctx",
    "crusaders.exe", "CMMConfig.exe",
    "Media/Fonts/smallfont.txt", "Media/Fonts/largefont.txt",
    "Textures/textures.zip",
)


def outside_source(root, destination):
    root = root.resolve()
    destination = destination.resolve()
    if destination == root or root in destination.parents or destination in root.parents:
        raise ValueError("Output must be separate from the game source directory")
    return destination


def fingerprints(root):
    return {name: sha256((root / name).read_bytes()) for name in INPUTS}


def write_jsonl(path, records):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        for entry in records:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_jsonl(path):
    with path.open(encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f if line.strip()]


def extract(root, destination):
    destination = outside_source(root, destination)
    if destination.exists():
        raise ValueError("Extraction output already exists")
    entries = extract_records(root)
    header = {"format": FORMAT_VERSION, "source_sha256": fingerprints(root)}
    write_jsonl(destination, [header, *entries])
    return entries


def validate(root, catalog):
    contents = read_jsonl(catalog)
    if not contents or contents[0].get("format") not in (1, 2, FORMAT_VERSION):
        raise ValueError("Unknown catalog format")
    if contents[0].get("source_sha256") != fingerprints(root):
        raise ValueError("Catalog hashes do not match the input version")
    actual = {entry["id"]: entry for entry in extract_records(root)}
    if contents[0]["format"] == 1:
        actual = {key: entry for key, entry in actual.items()
                  if entry["kind"] != "dialog" and
                  (entry["kind"] != "ansi" or entry["offset"] in (0xF008C, 0xF0094, 0xF00A4))}
    elif contents[0]["format"] == 2:
        actual = {key: entry for key, entry in actual.items()
                  if entry["kind"] != "ansi" or entry["offset"] not in (0xF0004, 0xF002C, 0xF00B8)}
    seen = set()
    changes = []
    errors = []
    for row in contents[1:]:
        identifier = row.get("id")
        if identifier in seen:
            errors.append(f"Duplicate ID {identifier}")
            continue
        seen.add(identifier)
        original = actual.get(identifier)
        if original is None:
            errors.append(f"Unknown ID {identifier}")
            continue
        if {k: v for k, v in row.items() if k != "target_ptbr"} != {
            k: v for k, v in original.items() if k != "target_ptbr"
        }:
            errors.append(f"Source or metadata was edited: {identifier}")
            continue
        try:
            value = row.get("target_ptbr")
            validate_target(original, value)
            if value is not None and value != original["source_en"]:
                changes.append({**original, "target_ptbr": value})
        except (ValueError, UnicodeError) as exc:
            errors.append(f"{identifier}: {exc}")
    if seen != actual.keys():
        errors.append(f"Missing IDs ({len(actual.keys() - seen)}): {sorted(actual.keys() - seen)[:10]}")
    if errors:
        raise ValueError("\n".join(errors))
    return changes


def build(root, catalog, destination, fonts=False, textures=None, item_labels=False):
    destination = outside_source(root, destination)
    if destination.exists():
        raise ValueError("Build destination already exists")
    changes = validate(root, catalog)
    grouped = defaultdict(list)
    for entry in changes:
        grouped[entry["path"]].append(entry)
    if not fonts and any(any(ord(c) >= 128 for c in row["target_ptbr"]) for row in changes):
        raise ValueError("Accented targets require --experimental-fonts until glyph support is verified")

    label_audit = []
    if item_labels:
        if not fonts:
            raise ValueError("Item labels require PT-BR fonts")
        grouped.setdefault("script/items.ctx", [])
    with tempfile.TemporaryDirectory(prefix=".cmm-stage-", dir=destination.parent) as temporary:
        stage = Path(temporary) / "output"
        stage.mkdir()
        for path, entries in grouped.items():
            output = stage / path
            output.parent.mkdir(parents=True, exist_ok=True)
            if path == "script/data.czx":
                rewrite_zip(root / path, output, {"Sound.ctx": rewrite_sound(read_sound(root), entries)})
            elif path == "script/messages.ctx":
                output.write_bytes(rewrite_messages((root / path).read_bytes(), entries))
            elif path == "script/items.ctx":
                original = (root / path).read_bytes()
                items = rewrite_items(original, entries)
                if item_labels:
                    from item_labels import localize
                    items, label_audit = localize(original, items)
                output.write_bytes(items)
            elif path in {"crusaders.exe", "CMMConfig.exe"}:
                stage_pe(root / path, output, entries)
            else:
                raise ValueError(f"Unexpected build target: {path}")
        image_changes = texture_replacements(root, textures) if textures is not None else {}
        if fonts:
            image_changes.update(build_font_files(root, stage))
        if image_changes:
            texture_output = stage / "Textures/textures.zip"
            texture_output.parent.mkdir(parents=True, exist_ok=True)
            rewrite_zip(root / "Textures/textures.zip", texture_output, image_changes)
        manifest = {
            "format": FORMAT_VERSION,
            "experimental_fonts": fonts,
            "square_large_atlas": fonts,
            "source_sha256": fingerprints(root),
            "outputs": {
                p.relative_to(stage).as_posix(): sha256(p.read_bytes())
                for p in sorted(stage.rglob("*")) if p.is_file()
            },
            "changed_ids": [entry["id"] for entry in changes],
            "changed_textures": sorted(image_changes),
            "item_labels": label_audit,
            "runtime_verified": False,
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if manifest["source_sha256"] != fingerprints(root):
            raise ValueError("Source changed during build")
        os.replace(stage, destination)
    return manifest


def verify_build(destination):
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    actual = {
        p.relative_to(destination).as_posix(): sha256(p.read_bytes())
        for p in destination.rglob("*") if p.is_file() and p != destination / "manifest.json"
    }
    if actual != manifest["outputs"]:
        raise ValueError("Output files/hash mismatch")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    extracting = commands.add_parser("extract", help="Extract a UTF-8 JSONL catalog; source is read-only")
    extracting.add_argument("source", type=Path)
    extracting.add_argument("catalog", type=Path)
    checking = commands.add_parser("validate", help="Check source hashes, IDs, targets and placeholders")
    checking.add_argument("source", type=Path)
    checking.add_argument("catalog", type=Path)
    building = commands.add_parser("build", help="Produce only altered files in a new staging directory")
    building.add_argument("source", type=Path)
    building.add_argument("catalog", type=Path)
    building.add_argument("destination", type=Path)
    building.add_argument("--experimental-fonts", action="store_true")
    building.add_argument("--item-labels", action="store_true")
    building.add_argument("--textures", type=Path, help="Directory of edited TGA UI textures")
    exporting = commands.add_parser("export-ui", help="Export candidate UI text textures for graphic editing")
    exporting.add_argument("source", type=Path)
    exporting.add_argument("destination", type=Path)
    verify = commands.add_parser("verify", help="Check the exact staged file set and hashes")
    verify.add_argument("destination", type=Path)
    args = parser.parse_args()

    try:
        if args.command == "extract":
            entries = extract(args.source, args.catalog)
            print(json.dumps({"entries": len(entries), "kinds": Counter(e["kind"] for e in entries)}, indent=2))
        elif args.command == "validate":
            print(f"Validated: {len(validate(args.source, args.catalog))} changed entries")
        elif args.command == "build":
            result = build(args.source, args.catalog, args.destination, args.experimental_fonts, args.textures, args.item_labels)
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.command == "export-ui":
            records = export_ui(args.source, outside_source(args.source, args.destination))
            print(f"Exported {len(records)} candidate UI textures")
        else:
            result = verify_build(args.destination)
            print(f"Verified {len(result['outputs'])} output files")
    except (ValueError, OSError, UnicodeError) as exc:
        parser.exit(1, f"ERROR: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
