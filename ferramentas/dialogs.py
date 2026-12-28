"""Read and rebuild the standard and extended Win32 dialogs in CMMConfig."""
import struct


def dialog_template(data, edits=None):
    edits = edits or {}
    captions = {}
    result = bytearray()
    offset = 0

    def take(size):
        nonlocal offset
        if offset + size > len(data):
            raise ValueError("Truncated dialog template")
        result.extend(data[offset:offset + size])
        offset += size

    def field(key=None):
        nonlocal offset
        tag = struct.unpack_from("<H", data, offset)[0]
        if tag == 0xffff:
            take(4)
            return
        start = offset
        while struct.unpack_from("<H", data, offset)[0]:
            offset += 2
        text = data[start:offset].decode("utf-16le")
        offset += 2
        if key is not None and text:
            captions[key] = text
            text = edits.get(key, text)
        result.extend(text.encode("utf-16le") + bytes(2))

    extended = data.startswith(b"\x01\x00\xff\xff")
    style = struct.unpack_from("<I", data, 12 if extended else 0)[0]
    count = struct.unpack_from("<H", data, 16 if extended else 8)[0]
    take(26 if extended else 18)
    field()
    field()
    field("title")
    if style & 0x40:
        take(6 if extended else 2)
        field()
    for i in range(count):
        padding = -offset % 4
        if padding == -len(result) % 4:
            take(padding)
        else:
            offset += padding
            result.extend(bytes(-len(result) % 4))
        take(24 if extended else 18)
        field()
        field(str(i))
        size = struct.unpack_from("<H", data, offset)[0]
        if size:
            raise ValueError("Unexpected dialog creation data")
        take(2)
    if set(edits) - captions.keys():
        raise ValueError("Unknown dialog caption")
    take(len(data) - offset)
    return captions, bytes(result)
