"""Check staged game strings with native Windows APIs. Never execute the image."""
import argparse
import csv
import ctypes as ct
from pathlib import Path
from cmm import read_jsonl, verify_build, validate, outside_source
from cmm_fonts import Font


def estimate_lines(raw, widths):
    # Matches all twelve lines observed for ID 3151 in the D3D capture.
    lines = [b""]
    for word in raw.split():
        current = (lines[-1] + b" " + word).strip()
        if sum(widths[c] + 1 for c in current) > 470 and lines[-1]:
            lines.append(word)
        else:
            lines[-1] = current
    return lines


def check(source, catalog, build, report):
    validate(source, catalog)
    verify_build(build)
    report = outside_source(build, outside_source(source, report))
    rows = [x for x in read_jsonl(catalog)[1:]
            if x["path"] == "crusaders.exe" and 2990 <= x.get("resource_id", 0) <= 3252]
    font = Font.parse((build / "Media/Fonts/smallfont.txt").read_bytes())
    widths = dict(zip(font.codes, font.widths))
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    user = ct.WinDLL("user32", use_last_error=True)
    load = kernel.LoadLibraryExW
    load.argtypes = (ct.c_wchar_p, ct.c_void_p, ct.c_uint)
    load.restype = ct.c_void_p
    free = kernel.FreeLibrary
    free.argtypes = (ct.c_void_p,)
    for fn in (user.LoadStringA, user.LoadStringW):
        fn.argtypes = (ct.c_void_p, ct.c_uint, ct.c_void_p, ct.c_int)
    module = load(str((build / "crusaders.exe").resolve()), None, 0x22)
    if not module:
        raise ct.WinError(ct.get_last_error())
    out = []
    narratives = 0
    try:
        for row in rows:
            rid = row["resource_id"]
            original = row["source_en"]
            target = row["target_ptbr"]
            reserved = not original.strip() or original.strip() == "Blah"
            if reserved != (target is None):
                raise ValueError(f"Unexpected editorial state of {rid}")
            expected = original if reserved else target
            raw = expected.encode("cp1252")
            wide = ct.create_unicode_buffer(8192)
            ansi = ct.create_string_buffer(8192)
            if user.LoadStringW(module, rid, wide, len(wide)) != len(expected) or wide.value != expected:
                raise ValueError(f"LoadStringW mismatch at {rid}")
            if user.LoadStringA(module, rid, ansi, len(ansi)) != len(raw) or ansi.value != raw:
                raise ValueError(f"LoadStringA mismatch at {rid}, Windows ACP {kernel.GetACP()}")
            missing = set(raw) - widths.keys()
            if missing:
                raise ValueError(f"Glyphs missing at {rid}: {missing}")
            kind = "reserva" if reserved else "narrativa" if rid >= 3151 else "rótulo ou objetivo"
            narratives += kind == "narrativa"
            longest = max((sum(widths[c] for c in w) for w in raw.split()), default=0)
            lines = estimate_lines(raw, widths)
            out.append([rid, kind, len(original), len(raw), longest, "OK", "OK", "OK",
                        len(lines), "revisar" if len(lines) > 12 else "", original, expected])
    finally:
        free(module)
    if narratives != 61:
        raise ValueError(f"Unexpected narrative count {narratives}")
    with report.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["id","grupo","bytes_EN","bytes_final","maior_palavra_px","LoadStringW",
                         "LoadStringA","glifos_smallfont","linhas_estimadas","mais_de_12","original","resultado"])
        writer.writerows(out)
    print(f"{len(rows)} resources, {narratives} narratives, ACP {kernel.GetACP()}, "
          f"max bytes {max(r[3] for r in out)}, longest word {max(r[4] for r in out)} px")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "catalog", "build", "report"):
        p.add_argument(arg, type=Path)
    check(**vars(p.parse_args()))
