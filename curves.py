"""Curves with Photoshop's smooth interpolation, blend modes and opacity.

The curve is a natural cubic spline: one smooth line through every point, without a break in slope.
"""
import numpy as np

from metanode_color import normalized_curves

BLEND_MODES = (
    ("normal", "Normal"),
    ("darken", "Darken (Obscurcir)"),
    ("multiply", "Multiply (Produit)"),
    ("lighten", "Lighten (Éclaircir)"),
    ("screen", "Screen (Superposition)"),
    ("overlay", "Overlay (Incrustation)"),
    ("soft_light", "Soft Light (Lumière tamisée)"),
    ("linear_light", "Linear Light (Lumière linéaire)"),
    ("color", "Color (Couleur)"),
    ("luminosity", "Luminosity (Luminosité)"),
)
LUMA = np.array([.3, .59, .11], dtype=np.float32)


def set_luminosity(rgb, target):
    """Give rgb the target luminosity, then bring it back in range without shifting its hue."""
    rgb = rgb + (target - rgb @ LUMA)[..., None]
    luma = (rgb @ LUMA)[..., None]
    low, high = rgb.min(axis=-1, keepdims=True), rgb.max(axis=-1, keepdims=True)
    rgb = np.where(low < 0, luma + (rgb - luma) * luma / np.maximum(luma - low, 1e-6), rgb)
    return np.where(high > 1, luma + (rgb - luma) * (1 - luma) / np.maximum(high - luma, 1e-6), rgb)


def blend(base, top, mode):
    if mode == "normal":
        return top
    if mode == "darken":
        return np.minimum(base, top)
    if mode == "multiply":
        return base * top
    if mode == "lighten":
        return np.maximum(base, top)
    if mode == "screen":
        return 1 - (1 - base) * (1 - top)
    if mode == "overlay":
        return np.where(base <= .5, 2 * base * top, 1 - 2 * (1 - base) * (1 - top))
    if mode == "soft_light":
        return np.where(top <= .5, 2 * base * top + base * base * (1 - 2 * top),
                        2 * base * (1 - top) + np.sqrt(base) * (2 * top - 1))
    if mode == "linear_light":
        return base + 2 * top - 1
    if mode == "color":
        return set_luminosity(top, base @ LUMA)
    if mode == "luminosity":
        return set_luminosity(base, top @ LUMA)
    raise ValueError("Unknown blend mode.")


def spline(values, points):
    """Read a curve. It stays flat before the first point and after the last one."""
    kept = {round(x * 4096): (x, y) for x, y in points}  # Two points cannot share the same input level.
    px, py = np.array([kept[key] for key in sorted(kept)], dtype=np.float64).T
    if len(px) == 1:
        return np.full_like(values, py[0])
    size, gap = len(px), np.diff(px)
    bend = np.zeros(size)
    if size > 2:
        # Second derivatives that make slope and curvature continuous, with straight ends.
        matrix = np.diag(2 * (gap[:-1] + gap[1:])) + np.diag(gap[1:-1], 1) + np.diag(gap[1:-1], -1)
        slope = np.diff(py) / gap
        bend[1:-1] = np.linalg.solve(matrix, 6 * np.diff(slope))
    x = np.clip(np.linspace(0, 1, 65536), px[0], px[-1])
    j = np.clip(np.searchsorted(px, x, side="right") - 1, 0, size - 2)
    width = gap[j]
    after = (x - px[j]) / width
    before = 1 - after
    y = (before * py[j] + after * py[j + 1]
         + ((before ** 3 - before) * bend[j] + (after ** 3 - after) * bend[j + 1]) * width ** 2 / 6)
    return np.interp(values, np.linspace(0, 1, 65536), np.clip(y, 0, 1)).astype(np.float32)


def apply(rgb, mode, opacity, raw):
    curves = normalized_curves(raw)
    curved = np.stack([spline(spline(rgb[..., index], curves[key]), curves["rgb"])
                       for index, key in enumerate("rgb")], axis=-1)
    mixed = np.clip(blend(rgb, curved, mode), 0, 1)
    return rgb + (mixed - rgb) * (opacity / 100)
