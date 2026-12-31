"""Hue/Saturation Pro: master and six color ranges in one node, plus Colorize, as in Photoshop."""
from dataclasses import replace

import cv2
import numpy as np
from PIL import Image, ImageOps

from color_models import display_image
from metanode_color import apply_effects, descriptor, register_fx
from utility_fields import control, flag, slot, utility

from .depth import edit

# Center of each color range in degrees. A range is full within 15° and fades out over the next 30°,
# so neighbours always add up to 100% and no hue is left between two ranges.
RANGES = {"reds": 0, "yellows": 60, "greens": 120, "cyans": 180, "blues": 240, "magentas": 300}
SETTINGS = (("hue", "Hue", 180), ("saturation", "Saturation", 100), ("lightness", "Lightness", 100))
LUMA = np.array([.3, .59, .11], dtype=np.float32)


def shift_lightness(rgb, amount):
    """Towards white when positive, towards black when negative."""
    return np.where(amount > 0, rgb + (1 - rgb) * amount, rgb * (1 + amount))


def saturate(rgb, amount):
    high, low = rgb.max(axis=-1, keepdims=True), rgb.min(axis=-1, keepdims=True)
    middle, chroma = (high + low) / 2, high - low
    saturation = chroma / np.maximum(np.where(middle < .5, high + low, 2 - high - low), 1e-6)
    # A strong increase stops at full saturation instead of clipping the channels.
    keep = np.maximum(np.where(amount + saturation >= 1, saturation, 1 - amount), 1e-6)
    gain = np.where(amount > 0, 1 / keep, 1 + amount)
    return np.where(chroma > 1e-6, middle + (rgb - middle) * gain, rgb)


def hue_saturation(rgb, params):
    if params["colorize"]:
        hls = np.empty_like(rgb)
        hls[..., 0], hls[..., 1] = params["colorize_hue"] % 360, np.clip(rgb @ LUMA, 0, 1)
        hls[..., 2] = params["colorize_saturation"] / 100
        return np.clip(shift_lightness(cv2.cvtColor(hls, cv2.COLOR_HLS2RGB), params["colorize_lightness"] / 100), 0, 1)
    hue, saturation, lightness = (params[f"master_{key}"] for key, _, _ in SETTINGS)
    used = [name for name in RANGES if any(params[f"{name}_{key}"] for key, _, _ in SETTINGS)]
    if not used and not (hue or saturation or lightness):
        return rgb
    hls = cv2.cvtColor(np.ascontiguousarray(rgb, dtype=np.float32), cv2.COLOR_RGB2HLS)
    if used:
        # Lightness of a color range must not touch grays, which have no hue of their own.
        colored = np.clip((rgb.max(axis=-1) - rgb.min(axis=-1)) * 4, 0, 1)
        for name in used:
            distance = np.abs((hls[..., 0] - RANGES[name] + 180) % 360 - 180)
            weight = np.clip((45 - distance) / 30, 0, 1)
            hue = hue + weight * params[f"{name}_hue"]
            saturation = saturation + weight * params[f"{name}_saturation"]
            lightness = lightness + weight * colored * params[f"{name}_lightness"]
    if np.any(hue):
        hls[..., 0] = (hls[..., 0] + hue) % 360
        rgb = cv2.cvtColor(hls, cv2.COLOR_HLS2RGB)
    amounts = [np.clip(np.asarray(value, dtype=np.float32) / 100, -1, 1) for value in (saturation, lightness)]
    saturation, lightness = (value[..., None] if value.ndim else value for value in amounts)
    return np.clip(shift_lightness(np.clip(saturate(rgb, saturation), 0, 1), lightness), 0, 1)


register_fx("hue_saturation_pro")(hue_saturation)
FIELDS = (
    *(control(f"{name}_{key}", f"{name.capitalize()} · {label}", "number", 0, socket=False,
              minimum=-limit, maximum=limit, step=1)
      for name in ("master", *RANGES) for key, label, limit in SETTINGS),
    flag("colorize", "Colorize", False, socket=False),
    control("colorize_hue", "Colorize · Hue", "number", 0, socket=False, minimum=0, maximum=360, step=1),
    control("colorize_saturation", "Colorize · Saturation", "number", 25, socket=False, minimum=0, maximum=100, step=1),
    control("colorize_lightness", "Colorize · Lightness", "number", 0, socket=False, minimum=-100, maximum=100, step=1),
)


def process(image, enabled, *values, node_context=None):
    params = dict(zip((item.key for item in FIELDS), values, strict=True))
    fx = descriptor("hue_saturation_pro", enabled, "Hue/Saturation Pro", params)
    result = image
    if image is not None and enabled:
        result = edit(image, lambda rgb: hue_saturation(rgb, params), lambda image: apply_effects(image, [fx]))
    if node_context and image is not None:
        # Keep a small copy of the input so the editor can preview changes live.
        preview = display_image(image)
        if max(preview.size) > 1024:
            preview = ImageOps.contain(preview, (1024, 1024), Image.Resampling.LANCZOS)
        node_context.inputs["image"] = node_context.image(preview, "input_image")
        node_context.save({})
    return fx, result


NODE = replace(utility("Hue/Saturation Pro", None, process, (
    slot("image", "Image", "image", optional=True), flag("enabled", "Appliquer", True, socket=False), *FIELDS,
), (("out", "Effet couleur", "color_fx"), ("out_image", "Image", "image")), category="ColorGrading", volatile=True,
    description="Photoshop-style hue, saturation and lightness by color range, with Colorize and a live preview."),
    uses_node_context=True, preserve_color_model=True)
NODES = {"hue_saturation_pro": NODE}
