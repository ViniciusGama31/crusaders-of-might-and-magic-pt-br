"""Merge reviewed-by-ID PT-BR text files into a new validated catalog."""
import argparse
import json
from pathlib import Path
from cmm import FORMAT_VERSION, fingerprints, write_jsonl, validate, outside_source
from cmm_formats import extract_records

TEXT = Path(__file__).resolve().parents[1] / "ptbr"
FILES = {"interface": "pe-string:crusaders.exe:1033", "diario": "pe-string:crusaders.exe:1033",
         "mensagens": "message:script/messages.ctx", "falas": "sound:script/data.czx",
         "itens": "item-name:script/items.ctx", "diretos": "ansi:crusaders.exe",
         "janelas": "dialog:CMMConfig.exe", "config": "pe-string:CMMConfig.exe:1033"}


def merge(root, destination):
    destination = outside_source(root, destination)
    source = fingerprints(root)
    entries = extract_records(root)
    table = {row["id"]: row for row in entries}
    files = {**FILES, **{p.stem: FILES["falas"] for p in sorted(TEXT.glob("falas_*.txt"))}}
    for name, prefix in files.items():
        path = TEXT / (name + ".txt")
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, text = line.split(" ", 1)
            row = table[f"{prefix}:{key}"]
            if not row["writable"] or row["target_ptbr"] is not None:
                raise ValueError(row["id"])
            text = text.replace("\\n", "\n").rstrip()
            if row.get("resource_id") == 3099:
                text += " "
            row["target_ptbr"] = text
    missing = [x["key"] for x in entries if x["kind"]=="sound" and x["writable"] and not x["target_ptbr"]]
    if missing:
        raise ValueError(f"Missing captions: {missing}")
    write_jsonl(destination, [{"format": FORMAT_VERSION, "source_sha256": source}, *entries])
    changed = validate(root, destination)
    print(json.dumps({"entries": len(entries), "assigned": sum(x["target_ptbr"] is not None for x in entries),
                      "changed": len(changed)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    merge(args.source, args.catalog)
