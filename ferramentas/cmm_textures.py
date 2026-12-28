"""Export and validate the observed UI texture families for manual localization."""
from __future__ import annotations

import io
import json
import re
import struct
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

from cmm_formats import sha256

UI_TEXTURE = re.compile(r"^(?:mmenu|questbook|inventory|stats|map|ui[-_]).*\.tga$", re.I)


def geometry(data):
    if len(data) < 18:
        raise ValueError("Truncated TGA")
    width, height, depth, descriptor = struct.unpack_from("<HHBB", data, 12)
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        if image.size != (width, height):
            raise ValueError("TGA dimensions disagree")
    return {
        "type": data[2], "width": width, "height": height,
        "depth": depth, "descriptor": descriptor,
        "color_map": data[1],
    }


def export_ui(root, destination):
    if destination.exists():
        raise ValueError("Texture export destination already exists")
    destination.mkdir()
    records = []
    with ZipFile(root / "Textures/textures.zip") as archive:
        for name in archive.namelist():
            if UI_TEXTURE.fullmatch(name):
                if Path(name).name != name:
                    raise ValueError(f"Unsafe texture name: {name}")
                data = archive.read(name)
                records.append({"name": name, "sha256": sha256(data), **geometry(data)})
                (destination / name).write_bytes(data)
    (destination / "textures.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    return records


def texture_replacements(root, directory):
    changes = {}
    with ZipFile(root / "Textures/textures.zip") as archive:
        allowed = {name for name in archive.namelist() if UI_TEXTURE.fullmatch(name)}
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.suffix.lower() != ".tga":
                continue
            if path.name not in allowed:
                raise ValueError(f"Unsupported UI texture: {path.name}")
            old = archive.read(path.name)
            new = path.read_bytes()
            if old == new:
                continue
            if geometry(old) != geometry(new):
                raise ValueError(f"TGA format, dimensions or orientation changed: {path.name}")
            changes[path.name] = new
    return changes
