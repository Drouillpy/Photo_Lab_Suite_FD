"""Color Management Pro: bit depth, profiles, exposure, curves, color balance and hue/saturation in one node.

convert.py, balance.py and hue.py hold the operations of the matching sections.
"""
from dataclasses import replace
import json

import numpy as np
from PIL import Image, ImageOps

from color_models import COLOR_MODEL, display_image
from node_extensions import web
from metanode_color import DEFAULT_CURVES, normalized_curves
from utility_fields import Input, choice, control, flag, slot, text, utility

from . import assign, balance, convert, curves, engine, exposure, hue, presets, profiles, save
from .depth import attach, edit, profile_of, read

ROUTES = assign.ROUTES  # Profile list and file picker.
INTENTS = (("perceptual", "Perceptual"), ("saturation", "Saturation"), ("relative", "Relative colorimetric"),
           ("absolute", "Absolute colorimetric"))


def converts_first(space, destination):
    """Adjustments follow a conversion to RGB, or within grayscale. Any other conversion comes last."""
    return destination == "RGB" or space == destination == "Grayscale"


@ROUTES.post("/api/color-management/tables")
async def preview_tables(request):
    """Color tables of the preview: "gray" is the change of mode, "work" comes before the adjustments, "display" after."""
    body = await request.json()
    stage, screen = body.get("stage"), profiles.built_in("srgb")
    if stage == "gray":
        return web.Response(body=engine.table(((screen, profiles.built_in("sgray"), "relative", True),)))
    space = "Grayscale" if body.get("gray") is True else "RGB"
    source = assign.source_profile(body.get("source"), space)
    destination = body.get("destination")
    if not destination:
        steps = [] if stage == "work" else [(source, screen, "relative", True)]
    else:
        target = profiles.load(str(destination))
        conversion = (source, target, str(body.get("intent")), body.get("black_point") is True)
        if conversion[2] not in engine.INTENTS:
            raise ValueError("Unknown rendering intent.")
        shown = (target, screen, "relative", True)
        if converts_first(space, profiles.inspect(target)[1]):
            steps = [conversion if stage == "work" else shown]
        else:
            steps = [] if stage == "work" else [conversion, shown]
    return web.Response(body=engine.table(tuple(steps)) if steps else b"")


def section(name, node, keys, **defaults):
    """The fields of a separate node, with a prefix and an on/off switch."""
    switch = {"kind": "boolean", "label": f"{name.capitalize()} · Apply", "default": True, "optional": False}
    fields = [Input(f"{name}_enabled", switch["label"], "boolean", switch, socket=False)]
    for key in keys:
        field = {**node.fields[key], **({"default": defaults[key]} if key in defaults else {})}
        fields.append(Input(f"{name}_{key}", field["label"], field["kind"], field, socket=False))
    return fields


BALANCE_KEYS = ("preserve_luminosity", *balance.KEYS)
HUE_KEYS = tuple(item.key for item in hue.FIELDS)
FIELDS = (
    *section("convert", convert.NODE, ("source",)),
    choice("convert_target", "Target", "RGB", (("RGB", "RGB"), ("Gray", "Grayscale"))),
    *section("convert", convert.NODE, ("bit_depth", "keep_alpha"), bit_depth="16")[1:],
    flag("assign_enabled", "Assign profile · Apply", True, socket=False),
    text("assign_profile", "Assigned profile", "srgb", socket=False, maximum=4096),
    flag("profile_enabled", "Profile conversion · Apply", False, socket=False),
    text("profile_destination", "Destination profile", "adobe-rgb", socket=False, maximum=4096),
    choice("profile_intent", "Rendering intent", "relative", INTENTS),
    flag("profile_black_point", "Black point compensation", True, socket=False),
    flag("exposure_enabled", "Exposure · Apply", True, socket=False),
    control("exposure_exposure", "Exposure", "number", 0, socket=False, minimum=-20, maximum=20, step=.01),
    control("exposure_offset", "Offset", "number", 0, socket=False, minimum=-.5, maximum=.5, step=.0001),
    control("exposure_gamma", "Gamma correction", "number", 1, socket=False, minimum=.01, maximum=9.99, step=.01),
    flag("curves_enabled", "Curves · Apply", True, socket=False),
    choice("curves_blend_mode", "Blend mode", "normal", curves.BLEND_MODES),
    control("curves_opacity", "Opacity (%)", "number", 100, socket=False, minimum=0, maximum=100, step=1),
    text("curves_all_curves_json", "Curves JSON", json.dumps(DEFAULT_CURVES), multiline=True, socket=False),
    *section("balance", balance.NODE, BALANCE_KEYS),
    *section("hue", hue.NODE, HUE_KEYS),
)


def pixels(image):
    """Bits per channel and 0 to 1 values, at the image's own precision."""
    precise = read(image)
    return precise if precise else (8, np.asarray(image, dtype=np.float32) / 255)


def adjust(image, operation):
    """Run an RGB adjustment at the image's own precision. A grayscale image stays grayscale."""
    if image.mode == "L":
        bits, values = pixels(image)
        result = attach(operation(np.repeat(values[..., None], 3, axis=2))[..., 0], bits)
        if data := profile_of(image):
            result.info["icc_profile"] = data
        return result

    def in_8_bits(image):
        alpha = image.getchannel("A") if image.mode == "RGBA" else None
        result = operation(np.asarray(image.convert("RGB"), dtype=np.float32) / 255)
        if alpha is not None:
            result = np.dstack((result, np.asarray(alpha, dtype=np.float32) / 255))
        return attach(result, 8)
    return edit(image, operation, in_8_bits)


def to_gray(image):
    """Keep the luminance of each color, as a color-managed change of mode does. The tone curve stays sRGB's."""
    bits, values = pixels(image)
    source = profile_of(image) or profiles.built_in("srgb")
    return attach(engine.convert(values[..., :3], source, profiles.built_in("sgray")), bits)


def to_profile(image, destination, intent, black_point):
    """Convert to a profile: the numbers change so that the colors stay the same."""
    source = profile_of(image) or profiles.built_in("sgray" if image.mode == "L" else "srgb")
    space = profiles.inspect(destination)[1]
    bits, values = pixels(image)
    if space == "CMYK" and bits == 32:
        raise ValueError("CMYK supports 8 or 16 bits. Choose 16 bits before converting to a CMYK profile.")
    alpha = values[..., 3:] if image.mode == "RGBA" else None
    result = engine.convert(values[..., :3] if alpha is not None else values, source, destination, intent, black_point)
    if alpha is not None and space == "RGB":
        result = np.concatenate((result, alpha), axis=-1)
    result = attach(result, bits, cmyk=space == "CMYK")
    result.info["icc_profile"] = destination
    return result


def process(image, *values, node_context=None):
    params = dict(zip((item.key for item in FIELDS), values, strict=True))

    def settings(name, keys):
        return (params[f"{name}_{key}"] for key in keys)

    if node_context:
        # Keep a small copy of the input so the editor can preview changes live.
        preview = display_image(image)
        if max(preview.size) > 1024:
            preview = ImageOps.contain(preview, (1024, 1024), Image.Resampling.LANCZOS)
        if params["assign_enabled"]:
            # The new profile replaces this one, and the editor simulates it.
            preview = preview.copy()
            preview.info.pop("icc_profile", None)
        node_context.inputs["image"] = node_context.image(preview, "input_image")
        node_context.save({"gray": image.mode == "L"})

    source, target, depth, keep_alpha = settings("convert", ("source", "target", "bit_depth", "keep_alpha"))
    result = image
    if params["convert_enabled"]:
        result = convert.process(result, source, "RGB", depth, keep_alpha and target == "RGB")
        if target == "Gray":
            result = to_gray(result)

    # As in Photoshop: assign the image's real profile, convert to the working space, then adjust.
    if params["assign_enabled"]:
        result = assign.process(result, params["assign_profile"])
    conversion, first = None, False
    if params["profile_enabled"]:
        if result.mode not in ("RGB", "RGBA", "L") or result.info.get(COLOR_MODEL):
            raise ValueError("Turn on Convert Color before converting this image to a profile.")
        destination = profiles.load(params["profile_destination"])
        conversion = (destination, params["profile_intent"], params["profile_black_point"])
        first = converts_first("Grayscale" if result.mode == "L" else "RGB", profiles.inspect(destination)[1])
    if first:
        result = to_profile(result, *conversion)

    if params["exposure_enabled"]:
        light = tuple(settings("exposure", ("exposure", "offset", "gamma")))
        result = adjust(result, lambda rgb: exposure.apply(rgb, *light))
    if params["curves_enabled"]:
        mode, opacity, raw = settings("curves", ("blend_mode", "opacity", "all_curves_json"))
        if result.mode == "L":
            raw = json.dumps({"rgb": normalized_curves(raw)["rgb"]})  # Grayscale has a single curve.
        result = adjust(result, lambda rgb: curves.apply(rgb, mode, opacity, raw))
    if result.mode != "L":  # Like Photoshop, these two need colors.
        if params["balance_enabled"]:
            result = balance.process(result, True, *settings("balance", BALANCE_KEYS))[1]
        if params["hue_enabled"]:
            result = hue.process(result, True, *settings("hue", HUE_KEYS))[1]
    if conversion and not first:
        result = to_profile(result, *conversion)
    return result


NODE = replace(utility("Color Management Pro", None, process, (slot("image", "Image", "image"), *FIELDS),
                       (("out", "Image", "image"),), category="ColorGrading", icon="◉", volatile=True,
                       description="Bit depth, ICC profile assignment and conversion, curves, color balance and hue/saturation in one node."),
               uses_node_context=True, preserve_color_model=True)
NODES = {"color_management_pro": NODE, "save_image_custom": save.NODE}
WEB_MODULES = {"save_image_custom": "none.js"}  # No such file: this node uses SpaghUI's own fields.
PRESET_FIELDS = {"all": NODE.fields, "curves": {key: field for key, field in NODE.fields.items()
                                                if key.startswith("curves_") and key != "curves_enabled"}}


def preset_list():
    return web.json_response({"defaults": presets.clean({}, NODE.fields),
                              **{kind: presets.available(kind, fields) for kind, fields in PRESET_FIELDS.items()}})


@ROUTES.get("/api/color-management/presets")
async def list_presets(request):
    return preset_list()


@ROUTES.post("/api/color-management/presets/save")
async def save_preset(request):
    body = await request.json()
    kind = str(body.get("kind"))
    saved = presets.save(kind, body.get("name"), body.get("settings"), PRESET_FIELDS.get(kind, {}), body.get("replace") is True)
    return preset_list() if saved else web.json_response({"exists": True})


@ROUTES.post("/api/color-management/presets/delete")
async def delete_preset(request):
    body = await request.json()
    presets.delete(str(body.get("kind")), body.get("name"))
    return preset_list()
