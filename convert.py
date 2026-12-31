"""Convert Color Model Pro: SpaghUI's Convert Color Model with 8, 16 or 32 bits per channel."""
import cv2
import numpy as np

from color_models import (FROM_RGB, YUV_RANGE, alpha_channel, decode_components, encode_components, model_of)
from nodes.change_color_model import SOURCES, TARGETS, process as convert_8bit
from utility_fields import choice, flag, slot, utility
from dataclasses import replace

from .depth import attach, decode, keep_profile, read

SOURCE_LABELS = (("auto", "Automatic"), ("RGB", "RGB"), ("Gray", "Grayscale"), ("YUV", "YUV"), ("HSV", "HSV"),
                 ("HSL", "HSL"), ("CMYK", "CMYK"), ("LAB", "L*a*b*"), ("LCH", "L*C*h°"))
SOURCE_IDS = {name or "auto": key for key, name in SOURCES.items()}
TARGET_IDS = {name: key for key, name in TARGETS.items()}


def encode(value, model):
    """RGB to color components (0 to 1), without rounding. Same conventions as encode_components."""
    value = np.clip(value, 0, 1).astype(np.float32)
    if model == "Gray":
        return cv2.cvtColor(value, cv2.COLOR_RGB2GRAY)
    if model == "YUV":
        value = cv2.cvtColor(value, cv2.COLOR_RGB2YUV)
        value[..., 1:] = (value[..., 1:] - .5) / YUV_RANGE + .5
    elif model in FROM_RGB:
        value = cv2.cvtColor(value, FROM_RGB[model])
        value[..., 0] /= 360
        if model == "HSL":
            value = value[..., [0, 2, 1]]
    elif model == "CMYK":
        peak = value.max(axis=2, keepdims=True)
        chroma = np.divide(peak - value, peak, out=np.zeros_like(value), where=peak > 0)
        value = np.concatenate((chroma, 1 - peak), axis=2)
    elif model in {"LAB", "LCH"}:
        value = cv2.cvtColor(value, cv2.COLOR_RGB2Lab)
        value[..., 0] /= 100
        if model == "LCH":
            a, b = value[..., 1].copy(), value[..., 2].copy()
            value[..., 1], value[..., 2] = np.hypot(a, b) / 150, (np.arctan2(b, a) / (2 * np.pi)) % 1
        else:
            value[..., 1:] = (value[..., 1:] + 128) / 255
    return value


def process(image, source, target, depth, keep_alpha):
    result = convert(image, source, target, depth, keep_alpha)
    # Changing only the bit depth keeps the assigned profile. Another color model needs its own.
    return keep_profile(image, result) if target == "RGB" and source in {"auto", "RGB"} else result


def convert(image, source, target, depth, keep_alpha):
    bits = int(depth)
    precise = read(image)
    if bits == 8 and precise is None:
        return convert_8bit(image, SOURCE_IDS[source], TARGET_IDS[target], keep_alpha)
    if bits == 32 and target == "CMYK":
        raise ValueError("CMYK supports 8 or 16 bits. Choose RGB or Grayscale for 32 bits.")
    model = (model_of(image) or "RGB") if source == "auto" else source
    alpha = None
    if precise is not None:
        values = precise[1]
        if image.mode == "RGBA" and model != "CMYK":
            values, alpha = values[..., :3], values[..., 3]
        value = decode(values, model)
    else:
        value = decode_components(image, model)
        if model != "CMYK" or image.mode == "CMYK":
            alpha = alpha_channel(image)
            alpha = None if alpha is None else np.asarray(alpha, dtype=np.float32) / 255
    if not keep_alpha:
        alpha = None
    if bits == 8:
        from PIL import Image
        mask = None if alpha is None else Image.fromarray(np.rint(alpha * 255).astype(np.uint8))
        return encode_components(np.clip(value, 0, 1).astype(np.float32), target, mask)
    result = encode(value, target)
    if alpha is not None and target != "CMYK":
        if result.ndim == 2:
            result = np.repeat(result[..., None], 3, axis=2)
        result = np.dstack((result, alpha))
    return attach(result, bits, None if target in {"RGB", "Gray", "CMYK"} else target, cmyk=target == "CMYK")


NODE = replace(utility("Convert Color Model Pro", "Autres", process, (
    slot("image", "Image", "image"), choice("source", "Source", "auto", SOURCE_LABELS),
    choice("target", "Cible", "RGB", SOURCE_LABELS[1:]),
    choice("bit_depth", "Bits per channel", "8", (("8", "8 bits"), ("16", "16 bits"), ("32", "32 bits (float)"))),
    flag("keep_alpha", "Conserver l’alpha", False, socket=False),
), (("out", "Image", "image"),), category="Composition",
    description="Converts the color model and sets 8, 16 or 32 bits per channel. Curves Pro (Blend Modes), "
                "Save Image ICC Keeper and the other sections keep the precision; other nodes return to 8 bits."),
    preserve_color_model=True)
NODES = {"color_model_pro": NODE}
