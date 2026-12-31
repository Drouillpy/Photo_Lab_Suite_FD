"""Exposure, offset and gamma correction, computed in linear light as in Photoshop."""
import numpy as np


def apply(rgb, exposure, offset, gamma):
    if not exposure and not offset and gamma == 1:
        return rgb
    value = rgb.astype(np.float64)
    light = np.where(value <= .04045, value / 12.92, ((value + .055) / 1.055) ** 2.4)
    light = np.clip(light * 2.0 ** exposure + offset, 0, None) ** (1 / gamma)
    light = np.clip(light, 0, 1)
    return np.where(light <= .0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - .055).astype(np.float32)
