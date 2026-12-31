"""Find, describe and build ICC color profiles."""
from functools import lru_cache
import io
import os
from pathlib import Path
import struct

from PIL import ImageCms

from .storage import PROFILES as OWN_FOLDER  # Profiles added by the user.

SPACES = {b"RGB ": "RGB", b"GRAY": "Grayscale", b"CMYK": "CMYK"}
MAX_SIZE = 32 * 1024 * 1024
SUFFIXES = {".icc", ".icm"}


def fixed(*numbers):
    return struct.pack(f">{len(numbers)}i", *(round(number * 65536) for number in numbers))


def simple_profile(name, primaries=None, gamma=None):
    """A small ICC v2 display profile, grayscale without primaries. The default tone curve is sRGB's."""
    label = name.encode("ascii")
    if gamma is None:
        count = 1024
        levels = (index / (count - 1) for index in range(count))
        table = [round(65535 * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)) for v in levels]
        curve = b"curv" + bytes(4) + struct.pack(f">I{count}H", count, *table)
    else:
        curve = b"curv" + bytes(4) + struct.pack(">IH", 1, round(gamma * 256))
    tags = {b"desc": b"desc" + bytes(4) + struct.pack(">I", len(label) + 1) + label + bytes(1 + 78),
            b"cprt": b"text" + bytes(4) + b"Public domain\0", b"wtpt": b"XYZ " + bytes(4) + fixed(.9642, 1, .8249)}
    if primaries is None:
        tags[b"kTRC"] = curve
    for channel, xyz in zip((b"r", b"g", b"b"), primaries or ()):
        tags[channel + b"XYZ"] = b"XYZ " + bytes(4) + fixed(*xyz)
        tags[channel + b"TRC"] = curve
    offset, table, body = 132 + 12 * len(tags), struct.pack(">I", len(tags)), b""
    for key, data in tags.items():
        table += key + struct.pack(">II", offset + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return (struct.pack(">I", offset + len(body)) + bytes(4) + b"\x02\x40\0\0mntr"
            + (b"RGB " if primaries else b"GRAY") + b"XYZ "
            + struct.pack(">6H", 2026, 1, 1, 0, 0, 0) + b"acsp" + bytes(28) + fixed(.9642, 1, .8249)
            + bytes(48) + table + body)


# D50-adapted primaries of each color space.
BUILT_IN = {
    "srgb": ("sRGB", lambda: ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()),
    "sgray": ("sGray (sRGB tone curve)", lambda: simple_profile("sGray (sRGB tone curve)")),
    "adobe-rgb": ("Adobe RGB (1998) compatible", lambda: simple_profile("Adobe RGB (1998) compatible", (
        (.60974, .31111, .01947), (.20528, .62567, .06087), (.14919, .06322, .74457)), 563 / 256)),
    "display-p3": ("Display P3 compatible", lambda: simple_profile("Display P3 compatible", (
        (.51512, .24120, -.00105), (.29198, .69225, .04189), (.15710, .06657, .78407)))),
    "prophoto-rgb": ("ProPhoto RGB compatible", lambda: simple_profile("ProPhoto RGB compatible", (
        (.79767, .28804, 0), (.13519, .71188, 0), (.03134, .00009, .82491)), 1.8)),
}


@lru_cache(maxsize=None)
def built_in(key):
    return BUILT_IN[key][1]()


def inspect(data):
    """Return the profile's name and color space, or raise when it cannot be assigned to an image."""
    if len(data) < 132 or data[36:40] != b"acsp":
        raise ValueError("This file is not an ICC profile.")
    if data[16:20] not in SPACES or data[12:16] in {b"link", b"abst", b"nmcl"}:
        raise ValueError("Choose an RGB, grayscale or CMYK profile.")
    try:
        name = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(data))).strip()
    except (ImageCms.PyCMSError, OSError, ValueError) as exc:
        raise ValueError("This ICC profile is damaged.") from exc
    return " ".join(name.split()), SPACES[data[16:20]]


def folders():
    """The node's own profile folder, then those of the operating system and of Adobe applications."""
    return [folder for folder in (OWN_FOLDER, *system_folders()) if folder.is_dir()]


def system_folders():
    if os.name == "nt":
        found = [Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/spool/drivers/color"]
        for variable in ("CommonProgramFiles(x86)", "CommonProgramFiles", "CommonProgramW6432"):
            if root := os.environ.get(variable):
                found += [Path(root) / "Adobe/Color/Profiles", Path(root) / "Adobe/Color/Profiles/Recommended"]
        return list(dict.fromkeys(found))
    return [Path("/Library/ColorSync/Profiles"), Path("/usr/share/color/icc"), Path.home() / ".local/share/icc"]


def files(folder):
    try:
        return sorted((path for path in (folder.rglob("*") if folder == OWN_FOLDER else folder.iterdir()) if path.suffix.lower() in SUFFIXES and path.is_file()),
                      key=lambda path: path.name.lower())
    except OSError:
        return []


def read(path):
    if path.stat().st_size > MAX_SIZE:
        raise ValueError("ICC profiles are limited to 32 MB.")
    return path.read_bytes()


@lru_cache(maxsize=512)
def described(path, stamp):
    return inspect(read(path))


def describe_file(path):
    stat = path.stat()
    return described(path, (stat.st_mtime_ns, stat.st_size))


def available():
    entries = [{"id": key, "name": name, "space": inspect(built_in(key))[1], "group": "Included"}
               for key, (name, _) in BUILT_IN.items()]
    seen = set()
    for folder in folders():
        for path in files(folder):
            if path.name.lower() in seen:
                continue
            try:
                name, space = describe_file(path)
            except (OSError, ValueError):
                continue
            seen.add(path.name.lower())
            entries.append({"id": path.name, "name": name or path.stem, "space": space, "group": "Color_Profile" if folder == OWN_FOLDER else "System"})
    groups, spaces = ("Included", "Color_Profile", "System"), ("RGB", "Grayscale", "CMYK")
    return sorted(entries, key=lambda entry: (groups.index(entry["group"]), spaces.index(entry["space"]),
                                              "" if entry["group"] == "Included" else entry["name"].lower()))


def load(value):
    """Profile bytes for an included profile, an installed file name or a full path."""
    value = value.strip().strip('"').strip()
    if not value:
        raise ValueError("Choose a color profile.")
    if value in BUILT_IN:
        return built_in(value)
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = next((item for folder in folders() for item in files(folder) if item.name.lower() == value.lower()), None)
    if path is None or path.suffix.lower() not in SUFFIXES or not path.is_file():
        raise ValueError(f"Color profile not found: {value}")
    return read(path)
