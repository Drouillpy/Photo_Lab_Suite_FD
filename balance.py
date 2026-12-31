"""Color Balance Pro: shadows, midtones and highlights in one node, as in Photoshop.

Each slider moves its own channel. Shadows lift or lower the dark end, midtones
bend the middle and highlights move the bright end. The three curves are smooth
and always increasing, so neighbouring tones never swap or band.
"""
from dataclasses import replace

import numpy as np
from PIL import Image, ImageOps

from color_models import display_image
from metanode_color import apply_effects, descriptor, register_fx
from utility_fields import flag, number, slot, utility

from .depth import edit

TONES = (("shadows", "Shadows"), ("midtones", "Midtones"), ("highlights", "Highlights"))
AXES = (("cyan_red", "Cyan / Red"), ("magenta_green", "Magenta / Green"), ("yellow_blue", "Yellow / Blue"))
KEYS = tuple(f"{tone}_{axis}" for tone, _ in TONES for axis, _ in AXES)
RANGE = .3   # Largest shift of pure black or white, at 100.
GAMMA = 1.8  # Midtone exponent at 100.
LUMA = np.array([.3, .59, .11], dtype=np.float32)


def balance(value, shadows, midtones, highlights):
    """Tone curve of one channel. Values are 0 to 1, sliders are -1 to 1."""
    value = np.clip(value + RANGE * shadows * (1 - value) ** 3, 0, 1)
    value = np.clip(value + RANGE * highlights * value ** 3, 0, 1)
    return value ** (GAMMA ** -midtones)


def set_luminosity(rgb, target):
    """Give rgb the target luminosity, then bring it back in range without shifting its hue."""
    rgb = rgb + (target - rgb @ LUMA)[..., None]
    luma = (rgb @ LUMA)[..., None]
    low, high = rgb.min(axis=-1, keepdims=True), rgb.max(axis=-1, keepdims=True)
    rgb = np.where(low < 0, luma + (rgb - luma) * luma / np.maximum(luma - low, 1e-6), rgb)
    return np.where(high > 1, luma + (rgb - luma) * (1 - luma) / np.maximum(high - luma, 1e-6), rgb)


@register_fx("color_balance_pro")
def color_balance(rgb, params):
    if not any(params[key] for key in KEYS):
        return rgb
    result = np.stack([balance(rgb[..., index], *(params[f"{tone}_{axis}"] / 100 for tone, _ in TONES))
                       for index, (axis, _) in enumerate(AXES)], axis=-1).astype(np.float32)
    if params["preserve_luminosity"]:
        result = set_luminosity(result, rgb @ LUMA)
    return np.clip(result, 0, 1)


def process(image, enabled, preserve_luminosity, *values, node_context=None):
    params = {**dict(zip(KEYS, values, strict=True)), "preserve_luminosity": preserve_luminosity}
    fx = descriptor("color_balance_pro", enabled, "Color Balance Pro", params)
    result = image
    if image is not None and enabled:
        result = edit(image, lambda rgb: color_balance(rgb, params), lambda image: apply_effects(image, [fx]))
    if node_context and image is not None:
        # Keep a small copy of the input so the editor can preview changes live.
        preview = display_image(image)
        if max(preview.size) > 1024:
            preview = ImageOps.contain(preview, (1024, 1024), Image.Resampling.LANCZOS)
        node_context.inputs["image"] = node_context.image(preview, "input_image")
        node_context.save({})
    return fx, result


NODE = replace(utility("Color Balance Pro", None, process, (
    slot("image", "Image", "image", optional=True), flag("enabled", "Appliquer", True, socket=False),
    flag("preserve_luminosity", "Préserver la luminosité", True, socket=False),
    *(number(f"{tone}_{axis}", f"{tone_label} · {axis_label}", 0, minimum=-100, maximum=100, step=1)
      for tone, tone_label in TONES for axis, axis_label in AXES),
), (("out", "Effet couleur", "color_fx"), ("out_image", "Image", "image")),
    category="ColorGrading", volatile=True,
    description="Photoshop-style color balance: shadows, midtones and highlights with a live preview."),
    uses_node_context=True, preserve_color_model=True)
# Sliders are edited in the panel; keep them out of the node's sockets.
_process, _fields = NODE.process, set(KEYS)
NODE = replace(NODE, process=lambda params, image, **context: _process(params, image, *(None,) * len(KEYS), **context),
               ports=tuple(port for port in NODE.ports if port[0] not in _fields),
               port_types={"image": "image"}, optional_ports=frozenset({"image"}))
NODES = {"color_balance_pro": NODE}
