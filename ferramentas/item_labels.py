"""Localize display fields without changing a single declaration or reference."""
import re
from pathlib import Path
from cmm_formats import ENCODING, item_records, validate_target, sha256

EXPECTED = "f4c92e81f65d047af6d89b5bc5f7ca7aec16090d0be639aaaf3a72e2746dc39a"
GLOSSARY = Path(__file__).resolve().parents[1] / "ptbr/nomes.tsv"
LABEL = re.compile(rb'^\s*Name\s*=\s*"([^"]*)"\s*;',re.I)


def protected(data):
    return b"\r\n".join(line for line in data.split(b"\r\n") if not LABEL.match(line))


def localize(original, translated, glossary=GLOSSARY):
    if sha256(original) != EXPECTED or protected(original) != protected(translated):
        raise ValueError("Unexpected item logic or game version")
    names = [s.split("\t") for s in glossary.read_text("utf-8-sig").splitlines()]
    lines = translated.split(b"\r\n")
    keys = [x for x in item_records(original) if x["kind"] == "item-key"]
    if len(keys) != 156 or len(names) != len(keys):
        raise ValueError("Expected 156 items and display names")
    audit = []
    for i,(row,(key,text)) in enumerate(zip(keys,names)):
        opening = row["key"]
        limit = keys[i+1]["key"]-1 if i+1<len(keys) else len(lines)
        if row["source_en"] != key or lines[opening].strip() != b"{":
            raise ValueError(f"Unexpected item at line {opening}")
        closing = [n for n in range(opening+1,limit) if re.match(rb'^\s*}',lines[n])]
        if len(closing) != 1:
            raise ValueError(f"Unexpected closing brace for {key}")
        matches = [LABEL.match(line) for line in lines[opening+1:closing[0]] if LABEL.match(line)]
        if len(matches)>1:
            raise ValueError(f"Duplicate display field for {key}")
        if matches:
            text = matches[0][1].decode(ENCODING)
        # 30 is a conservative budget derived from the longest English key.
        if not text.strip() or len(text.encode(ENCODING)) > 30 or any(c in text for c in '"\\%;{}\r\n\t'):
            raise ValueError(f"Unsafe display field {key}: {text}")
        validate_target({"kind":"item-name","source_en":"","writable":True},text)
        audit.append({"line":opening,"key":key,"display":text,"existing":bool(matches)})
    for row in reversed(audit):
        if not row["existing"]:
            lines.insert(row["line"]+1, b'\tName\t= "'+row["display"].encode(ENCODING)+b'";')
    data = b"\r\n".join(lines)
    display = [x["source_en"] for x in item_records(data) if x["kind"]=="item-name"]
    if (protected(data) != protected(original) or sum(x["existing"] for x in audit)!=5
            or display != [x["display"] for x in audit]):
        raise ValueError("Display label verification failed")
    return data, audit
