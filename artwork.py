"""Listing artwork is reviewed separately from executable package bytes."""
import base64
import json
import struct
import zlib

from review import require, sha

ICON = "icon.png"
ICON_LIMIT = 64 * 1024
PACK_LIMIT = 2 * 1024 * 1024


def validate_png(data):
    """Accept a static RGBA tile, with no profiles, text, animation or extra data."""
    require(len(data) <= ICON_LIMIT and data.startswith(b"\x89PNG\r\n\x1a\n"), "Invalid icon PNG")
    offset, compressed = 8, bytearray()
    while True:
        require(offset + 12 <= len(data), "Incomplete icon PNG")
        size, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        require(end + 4 <= len(data) and zlib.crc32(data[offset + 4:end]) ==
                int.from_bytes(data[end:end + 4]), "Invalid icon checksum")
        value = data[offset + 8:end]
        if offset == 8:
            require(kind == b"IHDR" and value == struct.pack(">IIBBBBB", 128, 128, 8, 6, 0, 0, 0),
                    "Expected a non-interlaced 128 × 128 RGBA icon")
        elif kind == b"IDAT":
            compressed.extend(value)
        else:
            require(kind == b"IEND" and not size and end + 4 == len(data),
                    "Unexpected icon chunk or trailing data")
            break
        offset = end + 4
    decoder = zlib.decompressobj()
    stride = 1 + 128 * 4
    try:
        pixels = decoder.decompress(compressed, 128 * stride + 1)
    except zlib.error as error:
        raise ValueError("Invalid icon compression") from error
    require(decoder.eof and not decoder.unused_data and len(pixels) == 128 * stride
            and all(f <= 4 for f in pixels[::stride]), "Invalid icon pixels")


def encode(catalog, icons):
    """The detached payload binds artwork to the exact signed catalog bytes."""
    payload = {"schema": 1, "catalog_sha256": sha(catalog),
               "icons": {name: base64.b64encode(data).decode("ascii") for name, data in icons.items()}}
    data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    require(len(data) + 64 <= PACK_LIMIT, "Icon pack exceeds the Desktop limit")
    return data


def decode(catalog, signed, pins, verify):
    require(64 < len(signed) <= PACK_LIMIT, "Invalid icon pack size")
    body = signed[64:]
    verify(body, signed[:64])
    record = json.loads(body)
    require(isinstance(record, dict) and isinstance(record.get("icons"), dict)
            and set(record["icons"]) == set(pins), "Unexpected icon set")
    icons = {}
    for name, encoded in record["icons"].items():
        require(isinstance(encoded, str), "Expected base64 icon")
        data = base64.b64decode(encoded, validate=True)
        require(sha(data) == pins[name], "Icon hash mismatch")
        validate_png(data)
        icons[name] = data
    require(encode(catalog, icons) == body, "Icon pack does not match this catalog")
    return icons
