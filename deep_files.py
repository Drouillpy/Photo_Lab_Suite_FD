"""Write 16-bit PNG and 16 or 32-bit TIFF files, including the embedded workflow."""
from functools import lru_cache
import struct
import zlib

import cv2
import numpy as np
from tifffile import imwrite

from .depth import profile_of, read, rgb


def depth_for(image, format_name):
    """Bits per channel that this image will have in the file."""
    precise = read(image) if format_name in {"PNG", "TIFF"} else None
    if precise is None:
        return 8
    return min(precise[0], 16) if format_name == "PNG" else precise[0]


def png(values, info, profile=None):
    data = np.rint(values.astype(np.float64) * 65535).astype(np.uint16)
    if data.ndim == 3:
        data = cv2.cvtColor(data, cv2.COLOR_RGBA2BGRA if data.shape[2] == 4 else cv2.COLOR_RGB2BGR)
    ready, encoded = cv2.imencode(".png", data)
    if not ready:
        raise ValueError("Could not encode the 16-bit PNG.")
    encoded = encoded.tobytes()
    entries = [entry[:2] for entry in info.chunks] if info else []
    if profile:
        entries.insert(0, (b"iCCP", b"ICC Profile\0\0" + zlib.compress(profile)))
    chunks = b"".join(struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
                      for kind, body in entries)
    return encoded[:33] + chunks + encoded[33:]  # Metadata goes right after the image header.


def linear(values):
    return np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055) ** 2.4).astype(np.float32)


@lru_cache(maxsize=2)
def linear_profile(gray):
    """A minimal ICC v2 profile: sRGB primaries with linear light."""
    def fixed(*numbers):
        return struct.pack(f">{len(numbers)}i", *(round(number * 65536) for number in numbers))
    name = b"Linear Gray" if gray else b"Linear sRGB"
    curve = b"curv" + bytes(8)
    tags = {b"desc": b"desc" + bytes(4) + struct.pack(">I", len(name) + 1) + name + bytes(1 + 78),
            b"cprt": b"text" + bytes(4) + b"Public domain\0", b"wtpt": b"XYZ " + bytes(4) + fixed(.9642, 1, .8249)}
    if gray:
        tags[b"kTRC"] = curve
    else:
        for channel, xyz in ((b"r", (.43607, .22249, .01392)), (b"g", (.38515, .71687, .09708)),
                             (b"b", (.14307, .06061, .71410))):
            tags[channel + b"XYZ"] = b"XYZ " + bytes(4) + fixed(*xyz)
            tags[channel + b"TRC"] = curve
    offset, table, body = 132 + 12 * len(tags), struct.pack(">I", len(tags)), b""
    for key, data in tags.items():
        data += bytes(-len(data) % 4)
        table += key + struct.pack(">II", offset + len(body), len(data))
        body += data
    header = (struct.pack(">I", offset + len(body)) + bytes(4) + b"\x02\x40\0\0" + b"mntr"
              + (b"GRAY" if gray else b"RGB ") + b"XYZ " + struct.pack(">6H", 2026, 1, 1, 0, 0, 0) + b"acsp"
              + bytes(28) + fixed(.9642, 1, .8249) + bytes(48))
    return header + table + body


def write(path, image, format_name, bits, metadata):
    if image.mode == "CMYK" and format_name == "TIFF":
        values, alpha = read(image)[1], None
    elif image.mode == "L":
        values, alpha = read(image)[1], None
    else:
        _, values, alpha = rgb(image)
    profile = profile_of(image)
    gray, cmyk = values.ndim == 2, values.ndim == 3 and values.shape[2] == 4
    if format_name == "PNG":
        path.write_bytes(png(values if alpha is None else np.dstack((values, alpha)), metadata.get("pnginfo"), profile))
        return
    if bits == 32 and profile is None:
        # 32-bit editors expect linear light. The profile tells them how to read it.
        values, profile = linear(values), linear_profile(gray)
    if alpha is not None:
        values = np.dstack((values, alpha))
    if bits == 16:
        values = np.rint(values.astype(np.float64) * 65535).astype(np.uint16)
    imwrite(path, values, photometric="minisblack" if gray else "separated" if cmyk else "rgb",
            planarconfig=None if gray else "contig", extrasamples=None if alpha is None else ("unassalpha",),
            description=metadata.get("tiffinfo", {}).get(270), metadata=None, iccprofile=profile)
