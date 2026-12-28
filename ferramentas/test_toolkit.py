"""Regression checks against the observed GOG assets and an optional staged build."""
from __future__ import annotations

import argparse
import tempfile
import unittest
import zipfile
from pathlib import Path

import pefile

from cmm import FORMAT_VERSION, fingerprints, read_jsonl, validate, verify_build, write_jsonl
from dialogs import dialog_template
from cmm_formats import (
    ACCENTS, ENCODING, decode_string_block, encode_string_block, extract_records,
    read_sound, resource_blocks, rewrite_items, rewrite_messages, rewrite_sound,
    stage_pe, validate_target,
)
from cmm_fonts import Font, decode_atlas, expand_font
from cmm_textures import export_ui, texture_replacements


class GOGTests(unittest.TestCase):
    root: Path
    staged: Path | None
    probe: Path | None

    @classmethod
    def setUpClass(cls):
        cls.before = fingerprints(cls.root)
        cls.records = extract_records(cls.root)
        cls.entries = {row["id"]: row for row in cls.records}

    @classmethod
    def tearDownClass(cls):
        if fingerprints(cls.root) != cls.before:
            raise AssertionError("Source changed during tests")

    def test_catalog_coverage(self):
        self.assertEqual(len(self.records), len(self.entries))
        self.assertEqual(sum(row["kind"] == "sound" and row["is_dialog"] for row in self.records), 860)
        self.assertEqual(sum(row["kind"] == "message" for row in self.records), 27)
        self.assertEqual(sum(row["kind"] == "item-key" for row in self.records), 156)
        self.assertEqual(sum(row["kind"] == "item-name" for row in self.records), 5)
        self.assertEqual(sum(row["kind"] == "pe-string" and row["path"] == "crusaders.exe" for row in self.records), 377)

    def test_untouched_text_round_trip(self):
        sound = read_sound(self.root)
        messages = (self.root / "script/messages.ctx").read_bytes()
        items = (self.root / "script/items.ctx").read_bytes()
        self.assertEqual(rewrite_sound(sound, []), sound)
        self.assertEqual(rewrite_messages(messages, []), messages)
        self.assertEqual(rewrite_items(items, []), items)

    def test_utf16_resource_round_trip(self):
        for name in ("crusaders.exe", "CMMConfig.exe"):
            for (kind, _, _), payload in resource_blocks(self.root / name).items():
                if kind == 6:
                    self.assertEqual(encode_string_block(decode_string_block(payload)), payload)

    def test_reject_bad_targets(self):
        ansi = self.entries["ansi:crusaders.exe:000f008c"]
        for target in ("Texto sem substituição", "%d", "x" * 30 + "%s", "É\n%s", "🙂 %s"):
            with self.subTest(target=target), self.assertRaises((ValueError, UnicodeError)):
                validate_target(ansi, target)
        validate_target(ansi, "É %s")
        message = self.entries["message:script/messages.ctx:13"]
        for target in ("texto\tindevido", "", "texto\x00indevido"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate_target(message, target)
        key = next(row for row in self.records if row["kind"] == "item-key")
        with self.assertRaises(ValueError):
            validate_target(key, "Nome alterado")

    def test_catalog_integrity(self):
        header = {"format": FORMAT_VERSION, "source_sha256": self.before}
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            valid = path / "valid.jsonl"
            write_jsonl(valid, [header, *self.records])
            self.assertEqual(validate(self.root, valid), [])
            cases = {
                "duplicate": [header, *self.records, self.records[0]],
                "missing": [header, *self.records[1:]],
                "metadata": [header, {**self.records[0], "source_en": "incorrect"}, *self.records[1:]],
                "hash": [{"format": 1, "source_sha256": {}}, *self.records],
            }
            for label, contents in cases.items():
                with self.subTest(label=label):
                    destination = path / f"{label}.jsonl"
                    write_jsonl(destination, contents)
                    with self.assertRaises(ValueError):
                        validate(self.root, destination)

    def test_font_expansion(self):
        with zipfile.ZipFile(self.root / "Textures/textures.zip") as archive:
            for name in ("smallfont", "largefont"):
                with self.subTest(font=name):
                    data = (self.root / f"Media/Fonts/{name}.txt").read_bytes()
                    texture = archive.read(f"{name}.tga")
                    text, atlas = expand_font(data, texture)
                    old, new = Font.parse(data), Font.parse(text)
                    _, original, _ = decode_atlas(texture)
                    _, image, _ = decode_atlas(atlas)
                    self.assertEqual(new.codes[:len(old.codes)], old.codes)
                    self.assertEqual(new.widths[:len(old.widths)], old.widths)
                    self.assertEqual(len(new.codes), len(old.codes) + len(ACCENTS))
                    for character in ACCENTS:
                        idx = new.codes.index(character.encode(ENCODING)[0])
                        self.assertIsNotNone(image.crop(new.box(idx)).getchannel("A").getbbox())
                    for i in range(len(old.codes)):
                        self.assertEqual(original.crop(old.box(i)).tobytes(), image.crop(new.box(i)).tobytes())
                    self.assertEqual(image.width, image.height)

    def test_pe_growing_resources_preserve_imports(self):
        with tempfile.TemporaryDirectory() as temporary:
            original = self.root / "crusaders.exe"
            destination = Path(temporary) / "test.exe"
            entries = [
                {**self.entries["pe-string:crusaders.exe:1033:1900"], "target_ptbr": "AÇÃO"},
                {**self.entries["pe-string:crusaders.exe:1033:3153"], "target_ptbr": "Diário " + ACCENTS * 10},
                {**self.entries["ansi:crusaders.exe:000f008c"], "target_ptbr": "É %s"},
            ]
            stage_pe(original, destination, entries)
            old, new = pefile.PE(str(original)), pefile.PE(str(destination))
            try:
                self.assertGreater(len(new.__data__), len(old.__data__))
                self.assertEqual(len(old.DIRECTORY_ENTRY_IMPORT), len(new.DIRECTORY_ENTRY_IMPORT))
                for old_section, new_section in zip(old.sections, new.sections):
                    self.assertEqual(old_section.VirtualAddress, new_section.VirtualAddress)
                    if old_section.Name.startswith((b".text", b".rdata")):
                        self.assertEqual(old_section.get_data(), new_section.get_data())
                original_import = old.OPTIONAL_HEADER.DATA_DIRECTORY[1]
                patched_import = new.OPTIONAL_HEADER.DATA_DIRECTORY[1]
                self.assertEqual(original_import.VirtualAddress, patched_import.VirtualAddress)
                self.assertEqual(old.get_data(original_import.VirtualAddress, original_import.Size),
                                 new.get_data(patched_import.VirtualAddress, patched_import.Size))
            finally:
                old.close()
                new.close()

    def test_ui_texture_export_and_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "ui"
            records = export_ui(self.root, directory)
            self.assertTrue(records)
            self.assertEqual(texture_replacements(self.root, directory), {})
            path = directory / "mmenuA.tga"
            data = bytearray(path.read_bytes())
            data[18] ^= 1
            path.write_bytes(data)
            self.assertEqual(texture_replacements(self.root, directory), {path.name: bytes(data)})
            data[12] ^= 1
            path.write_bytes(data)
            with self.assertRaises((ValueError, OSError)):
                texture_replacements(self.root, directory)

    def test_display_field_roundtrip(self):
        from item_labels import localize, protected
        original = (self.root/"script/items.ctx").read_bytes()
        translated, audit = localize(original,original)
        self.assertEqual(len(audit),156)
        self.assertEqual(sum(x["existing"] for x in audit),5)
        self.assertEqual(protected(original),protected(translated))
        self.assertIn(b'Name\t= "Machado";',translated)
        self.assertEqual(translated.count(b'Name\t= "Machado";'),1)
        with self.assertRaises(ValueError):
            localize(original,translated)

    def test_reject_item_injection(self):
        from item_labels import GLOSSARY,localize
        original = (self.root/"script/items.ctx").read_bytes()
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"test.tsv"
            for bad in ('x"; Price=1;', 'X'*31, r'\n', 'invalid%p',''):
                f.write_text(GLOSSARY.read_text("utf8").replace("Axe\tMachado\n","Axe\t"+bad+"\n",1), encoding="utf8")
                with self.assertRaises(ValueError):
                    localize(original,original,f)
        with self.assertRaises(ValueError):
            localize(original,original.replace(b'Price',b'Other',1))

    def test_staged_build(self):
        if self.staged is None or self.probe is None:
            self.skipTest("No staged build supplied")
        result = verify_build(self.staged)
        entries = validate(self.root, self.probe)
        self.assertEqual(set(result["changed_ids"]), {row["id"] for row in entries})
        image = (self.staged / "crusaders.exe").read_bytes()
        for entry in entries:
            if entry["kind"] == "ansi":
                off = entry["offset"]
                n = entry["max_bytes"] + 1
                self.assertEqual(image[off:off+n], entry["target_ptbr"].encode("cp1252").ljust(n, b"\0"))
        old = read_sound(self.root)
        new = read_sound(self.staged)
        self.assertEqual(new, rewrite_sound(old, entries))
        for a, b in zip(old.split(b"\r\n"), new.split(b"\r\n")):
            self.assertEqual(a.count(b"\t"), b.count(b"\t"))
            self.assertEqual(a.split(b"\t")[:7], b.split(b"\t")[:7])
        self.assertEqual((self.staged / "script/messages.ctx").read_bytes(),
                         rewrite_messages((self.root / "script/messages.ctx").read_bytes(), entries))
        original_items = (self.root / "script/items.ctx").read_bytes()
        expected_items = rewrite_items(original_items, entries)
        if result.get("item_labels"):
            from item_labels import localize, protected
            expected_items, audit = localize(original_items,expected_items)
            self.assertEqual(audit,result["item_labels"])
            self.assertEqual(protected(original_items),protected(expected_items))
        self.assertEqual((self.staged / "script/items.ctx").read_bytes(),expected_items)
        for file in ("crusaders.exe", "CMMConfig.exe"):
            expected = resource_blocks(self.root / file)
            changed = [row for row in entries if row["kind"] == "pe-string" and row["path"] == file]
            for row in changed:
                key = (6, row["block"], row["language"])
                values = decode_string_block(expected[key])
                values[row["index"]] = row["target_ptbr"]
                expected[key] = encode_string_block(values)
            for row in entries:
                if row["kind"] == "dialog" and row["path"] == file:
                    key = (5, row["block"], row["language"])
                    expected[key] = dialog_template(expected[key], {row["index"]: row["target_ptbr"]})[1]
            self.assertEqual(resource_blocks(self.staged / file), expected)
        with zipfile.ZipFile(self.root / "Textures/textures.zip") as old_zip, zipfile.ZipFile(self.staged / "Textures/textures.zip") as new_zip:
            self.assertEqual(old_zip.namelist(), new_zip.namelist())
            self.assertIsNone(new_zip.testzip())
            for name in old_zip.namelist():
                if name not in result["changed_textures"]:
                    self.assertEqual(old_zip.read(name), new_zip.read(name), name)
                elif name not in ("smallfont.tga", "largefont.tga"):
                    from cmm_textures import geometry, UI_TEXTURE
                    self.assertTrue(UI_TEXTURE.fullmatch(name))
                    self.assertEqual(geometry(old_zip.read(name)),geometry(new_zip.read(name)))
                    self.assertNotEqual(old_zip.read(name), new_zip.read(name))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--build", type=Path)
    parser.add_argument("--probe", type=Path)
    args = parser.parse_args()
    GOGTests.root = args.source
    GOGTests.staged = args.build
    GOGTests.probe = args.probe
    unittest.main(argv=["test_toolkit", "-v"])


if __name__ == "__main__":
    main()
