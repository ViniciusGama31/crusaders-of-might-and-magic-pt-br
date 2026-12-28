"""Lossless readers and checked writers for the observed Crusaders PC formats."""
from __future__ import annotations

import hashlib
import re
import struct
import zipfile
from collections import defaultdict
from pathlib import Path

import pefile
from dialogs import dialog_template

ENCODING = "cp1252"
ACCENTS = "ÁÀÂÃÉÊÍÓÔÕÚÜÇáàâãéêíóôõúüç"
GAME_EXE_HASH = "e23b778fb8e251786f35cefd4d785c025464af67fc8fce3e6c48baf768992e2c"
ANSI_SLOTS = {
    0xEF560: b"Drake the Crusader  ",
    0xEFE94: b"%s Selected",
    0xEFFE8: b"Next Page",
    0xEFFF4: b"Previous Page",
    0xF0004: b"%s x %d (%dgp)",
    0xF002C: b"%s (%dgp)",
    0xF00B8: b"%dgp",
    0xF0014: b"Currently selected item",
    0xF0038: b"%d Gold Pieces",
    0xF0048: b"Right Hand",
    0xF0054: b"Left Hand",
    0xF00C0: b"Quest Items",
    0xF2F68: b"Obsolete or possibly corrupt saved-game file.",
    0xF31DC: b"Are you sure you want to exit?",
    0xF008C: b"Got %s",
    0xF0094: b"Got a Gold Coin",
    0xF00A4: b"Got %d Gold Coins",
}
PRINTF = re.compile(r"%(?:%|(?:\d+\$)?[-+#0 ']*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|ll|[hlLzjtI])?[diuoxXfFeEgGaAcspn]|\d+(?!\d))")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_sound(root):
    with zipfile.ZipFile(root / "script/data.czx") as archive:
        names = archive.namelist()
        if names != ["Sound.ctx"]:
            raise ValueError(f"Unexpected data.czx members: {names!r}")
        return archive.read("Sound.ctx")


def record(kind, path, key, content, writable=True, **metadata):
    return {
        "id": f"{kind}:{path}:{key}",
        "kind": kind,
        "path": path,
        "key": key,
        "source_en": content,
        "target_ptbr": None,
        "writable": writable,
        **metadata,
    }


def sound_records(data):
    rows = []
    ids = set()
    for line in data.split(b"\r\n"):
        columns = line.split(b"\t")
        if not re.match(rb"^\d+\t", line):
            continue
        if len(columns) < 8:
            raise ValueError(f"Incomplete Sound.ctx row: {line!r}")
        key = int(columns[0])
        if key in ids:
            raise ValueError(f"Duplicate Sound.ctx ID {key}")
        ids.add(key)
        dialogue = columns[2] == b"1"
        if not columns[7] and not dialogue:
            continue
        rows.append(record(
            "sound", "script/data.czx", key, columns[7].decode(ENCODING),
            dialogue and bool(columns[7]), archive_member="Sound.ctx",
            audio=columns[1].decode(ENCODING),
            duration_raw=columns[5].decode(ENCODING),
            is_dialog=dialogue,
        ))
    return rows


def message_records(data):
    rows = []
    ids = set()
    for line in data.split(b"\r\n"):
        match = re.fullmatch(rb"(\d+)\)(.*)", line)
        if match is None:
            if line:
                raise ValueError(f"Malformed messages.ctx line: {line!r}")
            continue
        key = int(match[1])
        if key in ids:
            raise ValueError(f"Duplicate messages.ctx ID {key}")
        ids.add(key)
        value = match[2].decode(ENCODING)
        rows.append(record("message", "script/messages.ctx", key, value, key >= 3 and key != 17))
    return rows


def item_records(data):
    rows = []
    for line_number, line in enumerate(data.split(b"\r\n"), 1):
        explicit = re.match(rb'^\s*Name\s*=\s*"([^"]*)"', line, re.I)
        declared = re.match(rb'^\s*item\s+(?:"([^"]+)"|([^\s:{]+))', line, re.I)
        if explicit:
            rows.append(record("item-name", "script/items.ctx", line_number, explicit[1].decode(ENCODING)))
        elif declared:
            name = (declared[1] or declared[2]).decode(ENCODING)
            rows.append(record("item-key", "script/items.ctx", line_number, name, False))
    return rows


def resource_blocks(path):
    """Return every PE resource payload, keyed by (type, name, language)."""
    pe = pefile.PE(str(path), fast_load=True)
    try:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        resources = {}
        for kind in pe.DIRECTORY_ENTRY_RESOURCE.entries:
            for name in kind.directory.entries:
                for language in name.directory.entries:
                    key = tuple(str(e.name) if e.name is not None else e.id for e in (kind, name, language))
                    leaf = language.data.struct
                    resources[key] = pe.get_data(leaf.OffsetToData, leaf.Size)
        return resources
    finally:
        pe.close()


def decode_string_block(data):
    values = []
    offset = 0
    for _ in range(16):
        if offset + 2 > len(data):
            raise ValueError("Truncated RT_STRING block")
        length = struct.unpack_from("<H", data, offset)[0]
        offset += 2
        end = offset + length * 2
        if end > len(data):
            raise ValueError("Truncated RT_STRING value")
        values.append(data[offset:end].decode("utf-16le"))
        offset = end
    if offset != len(data):
        raise ValueError("Unexpected RT_STRING block trailer")
    return values


def encode_string_block(values):
    if len(values) != 16:
        raise ValueError("RT_STRING blocks require 16 slots")
    parts = []
    for value in values:
        encoded = value.encode("utf-16le")
        units = len(encoded) // 2
        if units > 65535:
            raise ValueError("RT_STRING limit exceeded")
        parts.append(struct.pack("<H", units) + encoded)
    return b"".join(parts)


def pe_records(root, filename):
    rows = []
    for (kind, block, language), data in sorted(resource_blocks(root / filename).items(), key=lambda pair: str(pair[0])):
        if kind == 5 and filename == "CMMConfig.exe":
            for control, caption in dialog_template(data)[0].items():
                rows.append(record("dialog", filename, f"{language}:{block}:{control}", caption,
                                   block=block, language=language, index=control))
        if kind != 6:
            continue
        for index, value in enumerate(decode_string_block(data)):
            if value:
                string_id = (block - 1) * 16 + index
                rows.append(record(
                    "pe-string", filename, f"{language}:{string_id}", value,
                    bool(value.strip()), resource_id=string_id, language=language,
                    block=block, index=index,
                ))
    return rows


def ansi_records(root):
    data = (root / "crusaders.exe").read_bytes()
    if sha256(data) != GAME_EXE_HASH:
        return []
    rows = []
    for offset, expected in ANSI_SLOTS.items():
        if data[offset:offset + len(expected) + 1] != expected + b"\0":
            raise ValueError(f"Unexpected ANSI bytes at {offset:#x}")
        rows.append(record(
            "ansi", "crusaders.exe", f"{offset:08x}", expected.decode(ENCODING),
            offset=offset, max_bytes=len(expected),
        ))
    return rows


def extract_records(root):
    return (
        sound_records(read_sound(root))
        + message_records((root / "script/messages.ctx").read_bytes())
        + item_records((root / "script/items.ctx").read_bytes())
        + pe_records(root, "crusaders.exe")
        + pe_records(root, "CMMConfig.exe")
        + ansi_records(root)
    )


def validate_target(entry, target):
    if target is None or target == entry["source_en"]:
        return
    if not isinstance(target, str):
        raise ValueError("Target must be a string or null")
    if not entry["writable"]:
        raise ValueError("Entry is read-only")
    if "\x00" in target or "\r" in target:
        raise ValueError("NUL and CR are forbidden inside a target")
    if not target.strip():
        raise ValueError("A visible translation cannot be empty")
    if entry["kind"] in {"sound", "message", "item-name", "ansi"} and ("\t" in target or "\n" in target):
        raise ValueError("Tabs and newlines would change the record layout")
    if entry["kind"] == "item-name" and ('"' in target or "\\" in target):
        raise ValueError("Quoted Name fields cannot contain quotes or backslashes")
    encoded = target.encode(ENCODING, errors="strict")
    # Sources can contain legacy punctuation, but a new target must use the
    # currently supported experimental Portuguese glyph repertoire.
    unsupported = set(target) - set(ACCENTS) - {chr(i) for i in range(32, 127)} - {"\n", "\t"}
    if unsupported:
        raise ValueError(f"Characters outside the supported test repertoire: {sorted(unsupported)!r}")
    if PRINTF.findall(entry["source_en"]) != PRINTF.findall(target):
        raise ValueError("Format placeholders changed")
    if entry["kind"] == "ansi" and len(encoded) > entry["max_bytes"]:
        raise ValueError(f"ANSI slot capacity is {entry['max_bytes']} bytes")


def replacement_map(entries, kind):
    return {entry["key"]: entry["target_ptbr"] for entry in entries if entry["kind"] == kind}


def rewrite_sound(data, entries):
    changes = replacement_map(entries, "sound")
    lines = data.split(b"\r\n")
    for i, line in enumerate(lines):
        if re.match(rb"^\d+\t", line):
            fields = line.split(b"\t")
            key = int(fields[0])
            if key in changes:
                fields[7] = changes[key].encode(ENCODING)
                lines[i] = b"\t".join(fields)
    return b"\r\n".join(lines)


def rewrite_messages(data, entries):
    changes = replacement_map(entries, "message")
    lines = data.split(b"\r\n")
    for i, line in enumerate(lines):
        match = re.fullmatch(rb"(\d+)\)(.*)", line)
        if match and int(match[1]) in changes:
            lines[i] = match[1] + b")" + changes[int(match[1])].encode(ENCODING)
    return b"\r\n".join(lines)


def rewrite_items(data, entries):
    changes = replacement_map(entries, "item-name")
    lines = data.split(b"\r\n")
    for line_number, value in changes.items():
        line = lines[line_number - 1]
        match = re.match(rb'^\s*Name\s*=\s*"([^"]*)"', line, re.I)
        if match is None:
            raise ValueError(f"Name field missing on line {line_number}")
        lines[line_number - 1] = line[:match.start(1)] + value.encode(ENCODING) + line[match.end(1):]
    return b"\r\n".join(lines)


def rewrite_zip(source, destination, changes):
    """Retain entry order, names, metadata, compression method and all unedited payloads."""
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(destination, "w", allowZip64=False) as new:
        unknown = set(changes) - set(old.namelist())
        if unknown:
            raise ValueError(f"ZIP members not found: {unknown}")
        new.comment = old.comment
        for info in old.infolist():
            data = changes[info.filename] if info.filename in changes else old.read(info)
            new.writestr(info, data)
    with zipfile.ZipFile(destination) as result, zipfile.ZipFile(source) as original:
        if result.testzip() is not None:
            raise ValueError(f"Invalid ZIP output: {destination}")
        if result.namelist() != original.namelist():
            raise ValueError("ZIP entry order changed")
        for info in original.infolist():
            expected = changes[info.filename] if info.filename in changes else original.read(info)
            if result.read(info.filename) != expected:
                raise ValueError(f"ZIP payload mismatch: {info.filename}")


def aligned(value, alignment):
    return (value + alignment - 1) // alignment * alignment


def stage_pe(source, destination, entries):
    """Append replacement RT_STRING blocks, preserving the original PE sections.

    Crusaders has its import directory in the last .rsrc section, beyond the
    resource directory size. Generic resource editors can discard that area.
    Extend the final section without moving any existing RVA or payload.
    """
    original = source.read_bytes()
    data = bytearray(original)
    expected = resource_blocks(source)
    updates = defaultdict(dict)
    for entry in entries:
        if entry["kind"] in {"pe-string", "dialog"}:
            key = (5 if entry["kind"] == "dialog" else 6, entry["block"], entry["language"])
            updates[key][entry["index"]] = entry["target_ptbr"]
    pe = pefile.PE(data=original)
    allowed = []

    def replace(offset, replacement):
        allowed.append((offset, offset + len(replacement)))
        data[offset:offset + len(replacement)] = replacement

    def set_uint32(obj, field, value):
        replace(obj.get_field_absolute_offset(field), struct.pack("<I", value))

    try:
        if updates:
            section = pe.sections[-1]
            optional = pe.OPTIONAL_HEADER
            directory = optional.DATA_DIRECTORY[2]
            if (
                section.Name.rstrip(b"\0") != b".rsrc"
                or section.PointerToRawData + section.SizeOfRawData != len(original)
                or directory.VirtualAddress != section.VirtualAddress
                or section.Misc_VirtualSize > section.SizeOfRawData
                or optional.DATA_DIRECTORY[4].Size
            ):
                raise ValueError("PE layout is outside the supported final-resource-section profile")
            leaves = {}
            for kind in pe.DIRECTORY_ENTRY_RESOURCE.entries:
                if kind.id in (5, 6):
                    for block in kind.directory.entries:
                        for language in block.directory.entries:
                            leaves[(kind.id, block.id, language.id)] = language.data.struct
            for key, replacements in sorted(updates.items()):
                if key[0] == 5:
                    captions, payload = dialog_template(expected[key], replacements)
                    if dialog_template(payload)[0] != {**captions, **replacements}:
                        raise ValueError("Dialog captions failed round-trip verification")
                else:
                    values = decode_string_block(expected[key])
                    for index, value in replacements.items():
                        values[index] = value
                    payload = encode_string_block(values)
                expected[key] = payload
                offset = aligned(len(data), 4)
                data.extend(bytes(offset - len(data)))
                data.extend(payload)
                leaf = leaves[key]
                set_uint32(leaf, "OffsetToData", section.VirtualAddress + offset - section.PointerToRawData)
                set_uint32(leaf, "Size", len(payload))
            virtual_size = len(data) - section.PointerToRawData
            raw_size = aligned(virtual_size, optional.FileAlignment)
            data.extend(bytes(raw_size - virtual_size))
            set_uint32(section, "Misc_VirtualSize", virtual_size)
            set_uint32(section, "SizeOfRawData", raw_size)
            set_uint32(directory, "Size", virtual_size)
            set_uint32(optional, "SizeOfImage", aligned(section.VirtualAddress + virtual_size, optional.SectionAlignment))
            set_uint32(optional, "SizeOfInitializedData", optional.SizeOfInitializedData + raw_size - section.SizeOfRawData)
            if optional.CheckSum:
                raise ValueError("Signed/checksummed PE outside the supported profile")
        for entry in entries:
            if entry["kind"] != "ansi":
                continue
            offset = entry["offset"]
            old = entry["source_en"].encode(ENCODING)
            new = entry["target_ptbr"].encode(ENCODING)
            if data[offset:offset + len(old) + 1] != old + b"\0":
                raise ValueError(f"Unexpected ANSI bytes at {offset:#x}")
            replace(offset, new.ljust(len(old), b"\0"))
        verified = bytearray(data[:len(original)])
        for start, end in allowed:
            verified[start:end] = original[start:end]
        if verified != original:
            raise ValueError("Unexpected changes to original PE bytes")
        destination.write_bytes(data)
        if resource_blocks(destination) != expected:
            raise ValueError("Unexpected change in PE resources")
        patched = pefile.PE(str(destination))
        try:
            def imports(binary):
                return [
                    (item.dll, [(symbol.name, symbol.ordinal, symbol.address) for symbol in item.imports])
                    for item in binary.DIRECTORY_ENTRY_IMPORT
                ]
            if imports(pe) != imports(patched):
                raise ValueError("PE import table changed")
            if pe.OPTIONAL_HEADER.AddressOfEntryPoint != patched.OPTIONAL_HEADER.AddressOfEntryPoint:
                raise ValueError("PE entry point changed")
        finally:
            patched.close()
    finally:
        pe.close()
