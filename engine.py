"""Color profile conversion with Little CMS.

The engine comes with SpaghUI (imagecodecs), so results are the same on Windows, macOS and Linux
and need neither Photoshop nor the operating system's own color engine.
"""
from functools import lru_cache

import imagecodecs
import numpy as np

INTENTS = {"perceptual": 0, "relative": 1, "saturation": 2, "absolute": 3}
SPACES = {b"RGB ": "rgb", b"GRAY": "gray", b"CMYK": "cmyk"}
FLAGS = imagecodecs.CMS.FLAGS
GRID = 52  # Table steps per channel: 255 / 51 = 5, so every step is an exact 8-bit level.


def convert(values, source, destination, intent="relative", black_point=True):
    """Convert 0 to 1 components from one ICC profile to another."""
    spaces = SPACES[source[16:20]], SPACES[destination[16:20]]
    # Little CMS' shortcuts can be off by several 8-bit levels in saturated colors.
    flags = int(FLAGS.NOOPTIMIZE)
    if black_point and intent != "absolute":
        flags |= int(FLAGS.BLACKPOINTCOMPENSATION)
    data = np.rint(np.clip(values, 0, 1).astype(np.float64) * 65535).astype(np.uint16)
    if values.dtype == np.float32 and spaces == ("rgb", "rgb"):
        data = np.ascontiguousarray(np.clip(values, 0, 1))
    try:
        result = imagecodecs.cms_transform(np.ascontiguousarray(data), source, destination, colorspace=spaces[0],
                                           outcolorspace=spaces[1], intent=INTENTS[intent], flags=flags)
    except (imagecodecs.CmsError, ValueError) as exc:
        raise ValueError("These two profiles cannot be converted with this rendering intent.") from exc
    if result.dtype == np.uint16:
        result = result.astype(np.float32) / 65535
    return np.clip(np.nan_to_num(result), 0, 1).reshape(values.shape[:2] if spaces[1] == "gray" else (*values.shape[:2], -1))


@lru_cache(maxsize=8)
def table(steps):
    """The result of successive conversions for a grid of RGB colors, as 16-bit values for the editor's preview."""
    levels = np.arange(GRID, dtype=np.float32) / (GRID - 1)
    colors = np.stack(np.meshgrid(levels, levels, levels, indexing="ij"), axis=-1).reshape(GRID, GRID * GRID, 3)
    for source, destination, intent, black_point in steps:
        # The editor always handles RGB pixels. A gray is three equal values.
        gray = source[16:20] == b"GRAY"
        colors = convert(np.ascontiguousarray(colors[..., 0]) if gray else colors, source, destination, intent, black_point)
        if colors.ndim == 2:
            colors = np.repeat(colors[..., None], 3, axis=2)
    return np.rint(colors.astype(np.float64) * 65535).astype("<u2").tobytes()
