// Browser version of ../exposure.py.
export function applyExposure(input, { exposure, offset, gamma }) {
  if (!exposure && !offset && gamma === 1) return input;
  const table = Uint8ClampedArray.from({ length: 256 }, (_, i) => {
    const value = i / 255;
    let light = value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4;
    light = Math.min(1, Math.max(0, light * 2 ** exposure + offset) ** (1 / gamma));
    return 255 * (light <= .0031308 ? light * 12.92 : 1.055 * light ** (1 / 2.4) - .055);
  });
  const output = new Uint8ClampedArray(input.length);
  for (let i = 0; i < input.length; i += 4) {
    output[i] = table[input[i]]; output[i + 1] = table[input[i + 1]]; output[i + 2] = table[input[i + 2]];
    output[i + 3] = input[i + 3];
  }
  return output;
}
