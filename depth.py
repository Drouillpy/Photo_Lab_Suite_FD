"""16 and 32-bit pixels carried next to SpaghUI's 8-bit images.

SpaghUI exchanges 8-bit images between nodes. This module attaches the precise
pixels to the image. Nodes that know about them keep the full precision; other
nodes simply use the 8-bit image. Precise pixels are only trusted while they
still match the 8-bit image, so an edit by another node can never be undone.

The same file is shipped in each pack that uses it, so packs stay independent.
"""
import cv2
import numpy as np
from PIL import Image

from color_models import COLOR_MODEL, YUV_RANGE, TO_RGB, byte_channels, display_image, model_of

KEY = "spaghui_depth"
PROFILE_SPACES = {"L": b"GRAY", "RGB": b"RGB ", "RGBA": b"RGB ", "CMYK": b"CMYK"}
MODES = {2: "L", 3: "RGB", 4: "RGBA"}


def attach(values, bits, model=None, *, cmyk=False):
    """Build an 8-bit image from 0 to 1 values, with its 16 or 32-bit version attached."""
    values = np.clip(np.nan_to_num(np.asarray(values, dtype=np.float32)), 0, 1)
    if bits == 16:
        values = (np.rint(values.astype(np.float64) * 65535) / 65535).astype(np.float32)
    data = np.ascontiguousarray(byte_channels(values))
    size = data.shape[1], data.shape[0]
    mode = "CMYK" if cmyk else "L" if data.ndim == 2 else MODES[data.shape[2]]
    image = Image.frombytes(mode, size, data.tobytes())
    if model:
        image.info[COLOR_MODEL] = model
    if bits > 8:
        values.setflags(write=False)
        image.info[KEY] = (bits, values)
    return image


def read(image):
    """Return (bits, values) when the image still carries valid precise pixels."""
    stored = image.info.get(KEY)
    if stored is None:
        return None
    bits, values = stored
    data = np.asarray(image)
    if data.shape != values.shape or not np.array_equal(data, byte_channels(values)):
        return None
    return bits, values


def decode(values, model):
    """Color components (0 to 1) to RGB. Same conventions as SpaghUI's color_models."""
    value = np.array(values, dtype=np.float32)
    if model == "CMYK":
        return (1 - value[..., :3]) * (1 - value[..., 3:4])
    if value.ndim == 2:
        return np.repeat(value[..., None], 3, axis=2)
    if model == "YUV":
        value[..., 1:] = (value[..., 1:] - .5) * YUV_RANGE + .5
        return cv2.cvtColor(value, cv2.COLOR_YUV2RGB)
    if model in TO_RGB:
        value[..., 0] *= 360
        return cv2.cvtColor(value[..., [0, 2, 1]] if model == "HSL" else value, TO_RGB[model])
    if model in {"LAB", "LCH"}:
        value[..., 0] *= 100
        if model == "LCH":
            radius, angle = value[..., 1] * 150, value[..., 2] * (2 * np.pi)
            value[..., 1], value[..., 2] = radius * np.cos(angle), radius * np.sin(angle)
        else:
            value[..., 1:] = value[..., 1:] * 255 - 128
        return cv2.cvtColor(value, cv2.COLOR_Lab2RGB)
    return value


def rgb(image):
    """Return (bits, RGB values, alpha or None), or None for a plain 8-bit image."""
    precise = read(image)
    if precise is None:
        return None
    bits, values = precise
    alpha = values[..., 3] if image.mode == "RGBA" else None
    components = values[..., :3] if alpha is not None else values
    return bits, np.clip(decode(components, model_of(image)), 0, 1), alpha


def profile_of(image):
    """The assigned ICC profile, only while it still describes this kind of image."""
    data = image.info.get("icc_profile")
    if not data or image.info.get(COLOR_MODEL) or data[16:20] != PROFILE_SPACES.get(image.mode):
        return None
    return data


def keep_profile(source, result):
    """An RGB edit keeps the assigned profile."""
    if source.mode in {"RGB", "RGBA"} and (data := profile_of(source)):
        if result is source:
            return result
        result.info["icc_profile"] = data
    return result


def edit(image, operation, fallback):
    """Run an RGB operation at the image's own precision. Plain images use the 8-bit fallback."""
    precise = rgb(image)
    if precise is None:
        return keep_profile(image, fallback(display_image(image)))
    bits, value, alpha = precise
    result = operation(value)
    if alpha is not None:
        result = np.dstack((result, alpha))
    return keep_profile(image, attach(result, bits))
