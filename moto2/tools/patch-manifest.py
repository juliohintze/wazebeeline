"""Add the Moto II service to the original APK's binary Android manifest."""

import json
from pathlib import Path
from struct import pack, unpack_from

SERVICE = json.loads((Path(__file__).resolve().parents[1] / "dependencies.json").read_text(encoding="utf8"))["manifest"]
NO_INDEX = 0xFFFFFFFF
STRING = 3
INTEGER_HEX = 17
BOOLEAN = 18


def add_connection_service(manifest):
    xml_type, xml_header, xml_size = unpack_from("<HHI", manifest)
    if (xml_type, xml_header, xml_size) != (3, 8, len(manifest)):
        raise ValueError("Unexpected binary XML header")

    pool_type, pool_header, pool_size, count, styles, flags, strings_start, styles_start = unpack_from(
        "<HHI5I", manifest, xml_header)
    if (pool_type, pool_header, styles, flags, styles_start) != (1, 28, 0, 0, 0):
        raise ValueError("Expected an unstyled UTF-16 manifest string pool")
    offsets = list(unpack_from(f"<{count}I", manifest, xml_header + pool_header))
    strings = bytearray(manifest[xml_header + strings_start:xml_header + pool_size])
    indices = {}
    for index, offset in enumerate(offsets):
        length, = unpack_from("<H", strings, offset)
        if length >= 0x8000:
            raise ValueError("Unexpected long string in manifest pool")
        value = strings[offset + 2:offset + 2 + 2 * length].decode("utf-16-le")
        indices.setdefault(value, index)

    def append(value):
        encoded = value.encode("utf-16-le")
        index = indices[value] = len(offsets)
        offsets.append(len(strings))
        strings.extend(pack("<H", len(encoded) // 2) + encoded + b"\0\0")
        return index

    permission = append(SERVICE["permission"])
    service_class = append(SERVICE["service"])
    strings.extend(b"\0" * (-len(strings) % 4))
    new_strings_start = pool_header + 4 * len(offsets)
    pool = pack("<HHI5I", 1, pool_header, new_strings_start + len(strings), len(offsets),
                0, 0, new_strings_start, 0) + pack(f"<{len(offsets)}I", *offsets) + strings

    namespace = indices["http://schemas.android.com/apk/res/android"]

    def element(tag, attributes):
        name = indices[tag]
        start = pack("<HHI4I6H", 0x102, 16, 36 + 20 * len(attributes), 0, NO_INDEX,
                     NO_INDEX, name, 20, 20, len(attributes), 0, 0, 0)
        for key, kind, value in attributes:
            raw = value if kind == STRING else NO_INDEX
            start += pack("<IIIHBBI", namespace, indices[key], raw, 8, 0, kind, value)
        return start + pack("<HHI4I", 0x103, 16, 24, 0, NO_INDEX, NO_INDEX, name)

    permission_node = element("uses-permission", [("name", STRING, permission)])
    service_node = element("service", [
        ("name", STRING, service_class),
        ("exported", BOOLEAN, 0),
        ("stopWithTask", BOOLEAN, 0),
        ("foregroundServiceType", INTEGER_HEX, SERVICE["foregroundServiceType"]),  # connectedDevice | location
    ])
    chunks = [pool]
    application_start = application_end = False
    offset = xml_header + pool_size
    while offset < xml_size:
        kind, _, size = unpack_from("<HHI", manifest, offset)
        if size < 8 or offset + size > xml_size:
            raise ValueError("Invalid manifest chunk size")
        if kind in (0x102, 0x103) and unpack_from("<I", manifest, offset + 20)[0] == indices["application"]:
            if kind == 0x102:
                chunks.append(permission_node)
                application_start = True
            else:
                chunks.append(service_node)
                application_end = True
        chunks.append(manifest[offset:offset + size])
        offset += size
    if not (application_start and application_end):
        raise ValueError("Application element missing from manifest")
    contents = b"".join(chunks)
    return pack("<HHI", xml_type, xml_header, xml_header + len(contents)) + contents
