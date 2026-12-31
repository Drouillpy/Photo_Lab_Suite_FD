"""Folder for the user's presets and color profiles.

SpaghUI's Manager replaces the whole pack folder during an update, so these files live beside
the custom_nodes folder, in data/photo_lab_suite_fd/. The pack's own presets and profiles are
copied there once: an update never overwrites a file or brings back one that was deleted.
"""
import json
import logging
from pathlib import Path
import shutil

PACK = Path(__file__).resolve().parent
ROOT = PACK.parent.parent / "photo_lab_suite_fd"
PRESETS = ROOT / "presets"
CURVES = PRESETS / "curves"
PROFILES = PRESETS / "Color_Profile"
SUFFIXES = {".json", ".icc", ".icm"}


def install(source=PACK / "presets", target=PRESETS, marker=ROOT / "installed.json"):
    """Copy the files that were never copied before. This also keeps files saved in the pack by older versions."""
    try:
        done = set(json.loads(marker.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        done = set()
    known = set(done)
    for path in sorted(source.rglob("*")) if source.is_dir() else ():
        name = path.relative_to(source).as_posix()
        if name in done or path.suffix.lower() not in SUFFIXES or not path.is_file():
            continue
        destination = target / name
        if not destination.exists():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
        known.add(name)
    if known != done:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps(sorted(known), ensure_ascii=False, indent=2), encoding="utf-8")


try:
    install()
    PROFILES.mkdir(parents=True, exist_ok=True)
except OSError as exc:  # The node still works without its folder.
    logging.getLogger(__name__).warning("Photo Lab Suite FD could not prepare %s: %s", ROOT, exc)
