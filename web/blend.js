// Browser version of the blend formulas in ../curves.py. Values are 0 to 1.
import { curveReader, normalizedCurves } from "./curves.js";

const separable = {
  normal: (b, t) => t,
  darken: Math.min,
  multiply: (b, t) => b * t,
  lighten: Math.max,
  screen: (b, t) => 1 - (1 - b) * (1 - t),
  overlay: (b, t) => b <= .5 ? 2 * b * t : 1 - 2 * (1 - b) * (1 - t),
  soft_light: (b, t) => t <= .5 ? 2 * b * t + b * b * (1 - 2 * t) : 2 * b * (1 - t) + Math.sqrt(b) * (2 * t - 1),
  linear_light: (b, t) => b + 2 * t - 1,
};
const clamp = value => Math.max(0, Math.min(1, value));
const luma = (r, g, b) => .3 * r + .59 * g + .11 * b;

function setLuminosity(rgb, target) {
  const delta = target - luma(...rgb);
  let out = rgb.map(value => value + delta);
  const l = luma(...out), low = Math.min(...out), high = Math.max(...out);
  if (low < 0) out = out.map(value => l + (value - l) * l / Math.max(l - low, 1e-6));
  if (high > 1) out = out.map(value => l + (value - l) * (1 - l) / Math.max(high - l, 1e-6));
  return out;
}

export function applyBlendedCurves(input, raw, mode, opacity) {
  const curves = normalizedCurves(raw);
  const master = curveReader(curves.rgb);
  // Curved value (0 to 1) of each 8-bit level.
  const tables = ["r", "g", "b"].map(key => {
    const channel = curveReader(curves[key]);
    return Float64Array.from({ length: 256 }, (_, i) => master(channel(i / 255)));
  });
  const amount = opacity / 100;
  const output = new Uint8ClampedArray(input.length);
  const formula = separable[mode];
  if (formula) {
    // Each channel depends only on its own value, so one 256-entry table is enough.
    const mixed = tables.map(table => Float64Array.from(table, (value, i) =>
      255 * (i / 255 + (clamp(formula(i / 255, value)) - i / 255) * amount)));
    for (let i = 0; i < input.length; i += 4) {
      for (let c = 0; c < 3; c++) output[i + c] = mixed[c][input[i + c]];
      output[i + 3] = input[i + 3];
    }
    return output;
  }
  if (mode !== "color" && mode !== "luminosity") throw new Error("Unknown blend mode.");
  for (let i = 0; i < input.length; i += 4) {
    const base = [input[i] / 255, input[i + 1] / 255, input[i + 2] / 255];
    const top = [0, 1, 2].map(c => tables[c][input[i + c]]);
    const result = mode === "color" ? setLuminosity(top, luma(...base)) : setLuminosity(base, luma(...top));
    for (let c = 0; c < 3; c++) output[i + c] = 255 * (base[c] + (clamp(result[c]) - base[c]) * amount);
    output[i + 3] = input[i + 3];
  }
  return output;
}
