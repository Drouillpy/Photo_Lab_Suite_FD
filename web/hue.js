// Browser version of the formulas in ../__init__.py. Colors are 0 to 1, hues are in degrees.
export const ranges = { reds: 0, yellows: 60, greens: 120, cyans: 180, blues: 240, magentas: 300 };
export const settings = ["hue", "saturation", "lightness"];
const clamp = value => value < 0 ? 0 : value > 1 ? 1 : value;
const wrap = hue => ((hue % 360) + 360) % 360;

export function hsl(hue, saturation, lightness) {
  const chroma = (1 - Math.abs(2 * lightness - 1)) * saturation;
  const channel = offset => {
    const k = (offset + hue / 60) % 6;
    return lightness - chroma / 2 + chroma * clamp(Math.abs(k - 3) - 1);
  };
  return [channel(0), channel(4), channel(2)];
}

function light(value, amount) { return amount > 0 ? value + (1 - value) * amount : value * (1 + amount); }

// Returns a function that adjusts one pixel. Prepared once per redraw.
export function adjuster(params) {
  if (params.colorize) {
    const hue = params.colorize_hue % 360, saturation = params.colorize_saturation / 100, amount = params.colorize_lightness / 100;
    return (r, g, b) => hsl(hue, saturation, clamp(.3 * r + .59 * g + .11 * b)).map(value => clamp(light(value, amount)));
  }
  const used = Object.entries(ranges).filter(([name]) => settings.some(key => params[`${name}_${key}`]))
    .map(([name, center]) => [center, ...settings.map(key => params[`${name}_${key}`])]);
  const master = settings.map(key => params[`master_${key}`]);
  if (!used.length && !master.some(Boolean)) return (r, g, b) => [r, g, b];
  return (r, g, b) => {
    const high = Math.max(r, g, b), low = Math.min(r, g, b), chroma = high - low, middle = (high + low) / 2;
    let [turn, saturation, lightness] = master;
    if (chroma < 1e-6) {
      const value = light(r, clamp(Math.abs(lightness) / 100) * Math.sign(lightness));
      return [value, value, value];
    }
    const hue = wrap(60 * (high === r ? (g - b) / chroma : high === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4));
    const colored = Math.min(1, chroma * 4);
    for (const [center, h, s, l] of used) {
      const weight = clamp((45 - Math.abs(wrap(hue - center + 180) - 180)) / 30);
      turn += weight * h; saturation += weight * s; lightness += weight * colored * l;
    }
    const own = chroma / Math.max(middle < .5 ? high + low : 2 - high - low, 1e-6);
    let color = turn ? hsl(wrap(hue + turn), own, middle) : [r, g, b];
    saturation = Math.max(-1, Math.min(1, saturation / 100));
    lightness = Math.max(-1, Math.min(1, lightness / 100));
    const gain = saturation > 0 ? 1 / Math.max(saturation + own >= 1 ? own : 1 - saturation, 1e-6) : 1 + saturation;
    return color.map(value => clamp(light(clamp(middle + (value - middle) * gain), lightness)));
  };
}

export function applyHue(input, params) {
  const output = new Uint8ClampedArray(input.length);
  const adjust = adjuster(params);
  for (let i = 0; i < input.length; i += 4) {
    const color = adjust(input[i] / 255, input[i + 1] / 255, input[i + 2] / 255);
    output[i] = color[0] * 255; output[i + 1] = color[1] * 255; output[i + 2] = color[2] * 255;
    output[i + 3] = input[i + 3];
  }
  return output;
}
