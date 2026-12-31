"""Presets saved as JSON files, see storage.py."""
import json
import math
import os
from tempfile import NamedTemporaryFile

from . import storage

FOLDERS = {"all": storage.PRESETS, "curves": storage.CURVES}
RESERVED = {"con", "prn", "aux", "nul", *(f"{port}{index}" for port in ("com", "lpt") for index in range(1, 10))}


def location(kind, name):
    if kind not in FOLDERS:
        raise ValueError("Unknown preset type.")
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > 80:
        raise ValueError("Give the preset a name of 1 to 80 characters.")
    if any(character in '<>:"/\\|?*' or ord(character) < 32 for character in name) or name[0] == "." or name[-1] == ".":
        raise ValueError('A preset name cannot contain < > : " / \\ | ? * or start or end with a dot.')
    if name.split(".")[0].strip().lower() in RESERVED:
        raise ValueError("This name is reserved by Windows. Choose another one.")
    return FOLDERS[kind] / f"{name}.json"


def valid(field, value):
    kind = field["kind"]
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
                and field["minimum"] <= value <= field["maximum"])
    if kind == "select":
        return value in [option[0] for option in field["options"]]
    return isinstance(value, str) and len(value) <= field.get("maximumLength", 100_000)


def clean(settings, fields):
    """Keep known, valid settings. Anything missing takes its default value."""
    settings = settings if isinstance(settings, dict) else {}
    return {key: settings[key] if key in settings and valid(field, settings[key]) else field["default"]
            for key, field in fields.items()}


def available(kind, fields):
    entries = []
    folder = FOLDERS[kind]
    for path in sorted(folder.glob("*.json"), key=lambda item: item.stem.lower()) if folder.is_dir() else ():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            entries.append({"name": path.stem, "settings": clean(data["settings"], fields)})
        except (OSError, ValueError, KeyError, TypeError):
            continue  # A damaged file must not hide the other presets.
    return entries


def save(kind, name, settings, fields, replace):
    path = location(kind, name)
    if path.exists() and not replace:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"version": 1, "settings": clean(settings, fields)}, ensure_ascii=False, indent=2)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as temporary:
        temporary.write(text)
    os.replace(temporary.name, path)
    return True


def delete(kind, name):
    location(kind, name).unlink(missing_ok=True)
