"""Experimental PT-BR bitmap atlas expansion for the two observed fonts."""
from __future__ import annotations

import math
import re
import struct
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageDraw

from cmm_formats import ACCENTS, ENCODING


@dataclass
class Font:
    name: str
    cell_width: int
    cell_height: int
    columns: int
    rows: int
    codes: list[int]
    widths: list[int]
    original_lines: list[bytes]

    @classmethod
    def parse(cls, data):
        lines = data.split(b"\r\n")
        if lines[0] != b"FONT":
            raise ValueError("Invalid font header")
        name = lines[1].split()[0].decode("ascii")
        width, height, columns, rows, count = (int(line.split()[0]) for line in lines[2:7])
        codes = [int(line.split()[0]) for line in lines[7:7 + count]]
        widths = [int(line.split()[0]) for line in lines[7 + count:7 + count * 2]]
        if len(codes) != count or len(widths) != count or len(set(codes)) != count:
            raise ValueError("Invalid font mapping")
        if count > columns * rows or any(not 0 <= code <= 255 for code in codes):
            raise ValueError("Invalid font geometry/codes")
        return cls(name, width, height, columns, rows, codes, widths, lines)

    def expanded(self, extra_codes, extra_widths, columns=None):
        count = len(self.codes)
        total = count + len(extra_codes)
        header = list(self.original_lines[:7])
        columns = columns or self.columns
        rows = math.ceil(total / columns)
        header[4] = re.sub(rb"^\d+", str(columns).encode(), header[4])
        header[5] = re.sub(rb"^\d+", str(rows).encode(), header[5])
        header[6] = re.sub(rb"^\d+", str(total).encode(), header[6])
        return b"\r\n".join(
            header
            + self.original_lines[7:7 + count]
            + [str(code).encode() for code in extra_codes]
            + self.original_lines[7 + count:7 + count * 2]
            + [str(width).encode() + b"\t// PT-BR " + str(code).encode() for code, width in zip(extra_codes, extra_widths)]
            + self.original_lines[7 + count * 2:]
        )

    def box(self, index):
        x = index % self.columns * self.cell_width
        y = index // self.columns * self.cell_height
        return x, y, x + self.cell_width, y + self.cell_height


def decode_atlas(data):
    """Read the original 32-bit uncompressed, bottom-origin TGA, including alpha."""
    if len(data) < 44:
        raise ValueError("TGA is too short")
    header = data[:18]
    width, height, depth, descriptor = struct.unpack_from("<HHBB", header, 12)
    if header[:3] != b"\x00\x00\x02" or depth != 32 or descriptor & 0x30:
        raise ValueError("Unsupported atlas TGA variant")
    size = width * height * 4
    if 18 + size > len(data):
        raise ValueError("Truncated atlas TGA")
    pixels = Image.frombytes("RGBA", (width, height), data[18:18 + size], "raw", "BGRA", 0, -1)
    return header, pixels, data[18 + size:]


def encode_atlas(header, pixels, trailer):
    new_header = bytearray(header)
    old_width, old_height = struct.unpack_from("<HH", header, 12)
    struct.pack_into("<HH", new_header, 12, *pixels.size)
    # Existing extension/developer offsets must remain correct if dimensions grow.
    if pixels.size != (old_width, old_height):
        if len(trailer) != 26 or trailer[:8] != bytes(8):
            raise ValueError("Cannot relocate a TGA extension/developer area safely")
    raw = pixels.tobytes("raw", "BGRA", 0, -1)
    return bytes(new_header) + raw + trailer


def accented_glyph(tile, letter):
    base, accent = unicodedata.normalize("NFD", letter)
    width, height = tile.size
    bounds = tile.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError(f"Empty glyph for {base!r}")
    x1, y1, x2, y2 = bounds
    size = max(1, height // 16)
    gap = max(1, size)
    reserve = 4 * size + gap
    glyph = Image.new("RGBA", tile.size)
    visible = tile.crop(bounds)
    below = accent == "\u0327"
    max_height = height - reserve
    if visible.height > max_height:
        visible = visible.resize((visible.width, max_height), Image.Resampling.LANCZOS)
    if below:
        y = min(y1, height - reserve - visible.height)
    else:
        y = max(reserve, min(y1, height - visible.height))
    glyph.alpha_composite(visible, (x1, y))
    draw = ImageDraw.Draw(glyph)
    center = (x1 + x2 - 1) // 2
    color = (255, 255, 255, 255)
    if below:
        top = y + visible.height
        draw.line([(center, top), (center - size, top + size), (center + size, top + 2 * size),
                   (center, top + 3 * size), (center - size, top + 3 * size)], fill=color, width=size)
    else:
        bottom = y - gap
        top = bottom - 2 * size
        paths = {
            "\u0300": [(center - size, top), (center + size, bottom)],
            "\u0301": [(center + size, top), (center - size, bottom)],
            "\u0302": [(center - 2 * size, bottom), (center, top), (center + 2 * size, bottom)],
            "\u0303": [(center - 2 * size, bottom), (center - size, top), (center + size, bottom), (center + 2 * size, top)],
        }
        if accent == "\u0308":
            for x in (center - 2 * size, center + size):
                draw.rectangle((x, top, x + size - 1, top + size), fill=color)
        else:
            draw.line(paths[accent], fill=color, width=size)
    return glyph


def expand_font(font_data, atlas_data):
    font = Font.parse(font_data)
    header, original, trailer = decode_atlas(atlas_data)
    if original.width != font.columns * font.cell_width:
        raise ValueError("Font/atlas columns disagree")
    extra = [character for character in ACCENTS if character.encode(ENCODING)[0] not in font.codes]
    codes = [character.encode(ENCODING)[0] for character in extra]
    bases = [unicodedata.normalize("NFD", character)[0] for character in extra]
    widths = [font.widths[font.codes.index(ord(base))] for base in bases]
    needed_height = math.ceil((len(font.codes) + len(codes)) / font.columns) * font.cell_height
    height = max(original.height, 1 << (needed_height - 1).bit_length())
    columns = font.columns
    width = original.width
    if height > original.height:
        # The software renderer mis-samples rectangular enlarged atlases.
        # Keep the expanded image square while retaining the 32-pixel cells.
        width = height
        columns = width // font.cell_width
    description = font.expanded(codes, widths, columns)
    result = Font.parse(description)
    enlarged = Image.new("RGBA", (width, height))
    if columns == font.columns:
        enlarged.paste(original, (0, 0))
    else:
        for i in range(len(font.codes)):
            enlarged.paste(original.crop(font.box(i)), result.box(i)[:2])
    for i, (character, base) in enumerate(zip(extra, bases)):
        tile = original.crop(font.box(font.codes.index(ord(base))))
        box = result.box(len(font.codes) + i)
        enlarged.paste(accented_glyph(tile, character), box[:2])
    atlas = encode_atlas(header, enlarged, trailer)
    _, decoded, _ = decode_atlas(atlas)
    for i in range(len(font.codes)):
        if original.crop(font.box(i)).tobytes() != decoded.crop(result.box(i)).tobytes():
            raise ValueError("An original mapped glyph changed")
    if not all(character.encode(ENCODING)[0] in result.codes for character in ACCENTS):
        raise ValueError("Incomplete PT-BR mapping")
    for code in codes:
        if not decoded.crop(result.box(result.codes.index(code))).getchannel("A").getbbox():
            raise ValueError(f"Empty added glyph {code}")
    return description, atlas


def build_font_files(root: Path, stage: Path):
    images = {}
    texture_archive = root / "Textures/textures.zip"
    with ZipFile(texture_archive) as source:
        for name in ("smallfont", "largefont"):
            relative = Path("Media/Fonts") / f"{name}.txt"
            text, image = expand_font((root / relative).read_bytes(), source.read(f"{name}.tga"))
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(text)
            images[f"{name}.tga"] = image
    return images
