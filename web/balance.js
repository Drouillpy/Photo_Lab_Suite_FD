// Browser version of the formulas in ../__init__.py. Values are 0 to 1.
export const tones = ["shadows", "midtones", "highlights"];
export const axes = ["cyan_red", "magenta_green", "yellow_blue"];
const RANGE = .3, GAMMA = 1.8;
const clamp = value => Math.max(0, Math.min(1, value));

function balance(value, shadows, midtones, highlights) {
  value = clamp(value + RANGE * shadows * (1 - value) ** 3);
  value = clamp(value + RANGE * highlights * value ** 3);
  return value ** (GAMMA ** -midtones);
}

export function applyBalance(input, params) {
  if (!tones.some(tone => axes.some(axis => params[`${tone}_${axis}`]))) return new Uint8ClampedArray(input);
  const output = new Uint8ClampedArray(input.length);
  const [red, green, blue] = axes.map(axis => Float64Array.from({ length: 256 }, (_, i) =>
    balance(i / 255, ...tones.map(tone => params[`${tone}_${axis}`] / 100))));
  const preserve = params.preserve_luminosity;
  for (let i = 0; i < input.length; i += 4) {
    let r = red[input[i]], g = green[input[i + 1]], b = blue[input[i + 2]];
    if (preserve) {
      const target = (.3 * input[i] + .59 * input[i + 1] + .11 * input[i + 2]) / 255;
      const delta = target - (.3 * r + .59 * g + .11 * b);
      r += delta; g += delta; b += delta;
      const low = Math.min(r, g, b), high = Math.max(r, g, b);
      if (low < 0) {
        const k = target / Math.max(target - low, 1e-6);
        r = target + (r - target) * k; g = target + (g - target) * k; b = target + (b - target) * k;
      }
      if (high > 1) {
        const k = (1 - target) / Math.max(high - target, 1e-6);
        r = target + (r - target) * k; g = target + (g - target) * k; b = target + (b - target) * k;
      }
    }
    output[i] = r * 255; output[i + 1] = g * 255; output[i + 2] = b * 255; output[i + 3] = input[i + 3];
  }
  return output;
}
