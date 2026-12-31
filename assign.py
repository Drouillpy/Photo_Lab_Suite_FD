"""Assign a profile, and the profile menus of the editor.

Assigning never changes the pixel values. It only says which colors they stand for.
"""
from pathlib import Path

from color_models import COLOR_MODEL, model_of
from node_extensions import Routes, web

from . import profiles

IMAGE_SPACES = {"RGB": "RGB", "RGBA": "RGB", "L": "Grayscale", "CMYK": "CMYK"}
# sRGB and sGray share the same tone curve: each is the natural profile of its mode.
NATURAL = {"RGB": "srgb", "Grayscale": "sgray"}
ROUTES = Routes()


@ROUTES.get("/api/color-management/profiles")
async def list_profiles(request):
    return web.json_response({"profiles": profiles.available()})


@ROUTES.post("/api/color-management/profiles/describe")
async def describe_profile(request):
    name, space = profiles.inspect(profiles.load(str((await request.json()).get("profile", ""))))
    return web.json_response({"name": name, "space": space})


@ROUTES.post("/api/color-management/profiles/pick")
async def pick_profile(request):
    from spaghui_app.media_picker import run_picker

    current = Path(str((await request.json()).get("profile", "")))
    known = profiles.folders()
    start = current.parent if current.is_absolute() else known[0] if known else Path.home()
    selected, _ = run_picker(start, "Choose an ICC color profile", "depth", (".icc", ".icm"))
    if not selected:
        return web.json_response({"profile": None})
    path = Path(selected)
    name, space = profiles.inspect(profiles.load(str(path)))
    return web.json_response({"profile": str(path), "name": name, "space": space})


def source_profile(value, space):
    """The assigned profile for an image of this mode. Untagged images use the mode's natural profile."""
    if value in (None, "none", *NATURAL.values()):
        return profiles.built_in(NATURAL[space])
    data = profiles.load(value)
    name, actual = profiles.inspect(data)
    if actual != space:
        example = "sGray" if space == "Grayscale" else "sRGB"
        raise ValueError(f"“{name}” is a {actual} profile but the image is {space}. "
                         f"Choose a {space} profile in Assign Profile, such as {example}.")
    return data


def process(image, profile):
    result = image.copy()
    if profile == "none":
        result.info.pop("icc_profile", None)
        return result
    space = None if image.info.get(COLOR_MODEL) else IMAGE_SPACES.get(image.mode)
    if space not in NATURAL:
        raise ValueError(f"{model_of(image) or image.mode} images cannot be adjusted here. Turn on Convert Color first.")
    result.info["icc_profile"] = source_profile(profile, space)
    return result
