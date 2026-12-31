// The same natural cubic spline as ../curves.py: one smooth line through every point.
const channels = ["rgb", "r", "g", "b"];
export function normalizedCurves(raw) {
  const value = typeof raw === "string" ? JSON.parse(raw) : raw;
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid curve data.");
  return Object.fromEntries(channels.map(channel => {
    const source = value[channel] ?? [[0, 0], [1, 1]];
    if (!Array.isArray(source) || source.length < 2 || source.length > 256) throw new Error("Use 2 to 256 curve points.");
    const points = source.map(point => Array.isArray(point) ? [...point] : [point?.x, point?.y]);
    if (points.some(point => point.length !== 2 || point.some(number =>
      typeof number !== "number" || !Number.isFinite(number) || number < 0 || number > 1))) {
      throw new Error("Curve coordinates must be between 0 and 1.");
    }
    return [channel, points.sort((a, b) => a[0] - b[0] || a[1] - b[1])];
  }));
}

// Returns a function that reads the curve at any input from 0 to 1.
export function curveReader(points) {
  const kept = new Map(points.map(point => [Math.round(point[0] * 4096), point]));
  const list = [...kept.keys()].sort((a, b) => a - b).map(key => kept.get(key));
  const n = list.length, x = list.map(point => point[0]), y = list.map(point => point[1]);
  if (n === 1) return () => y[0];
  // Second derivatives by elimination. The two ends stay straight.
  const bend = new Float64Array(n), ratio = new Float64Array(n), right = new Float64Array(n);
  for (let i = 1; i < n - 1; i++) {
    const before = x[i] - x[i - 1], after = x[i + 1] - x[i];
    const pivot = 2 * (before + after) - before * ratio[i - 1];
    ratio[i] = after / pivot;
    right[i] = (6 * ((y[i + 1] - y[i]) / after - (y[i] - y[i - 1]) / before) - before * right[i - 1]) / pivot;
  }
  for (let i = n - 2; i > 0; i--) bend[i] = right[i] - ratio[i] * bend[i + 1];
  return value => {
    if (value <= x[0]) return y[0];
    if (value >= x[n - 1]) return y[n - 1];
    let j = 0;
    while (value >= x[j + 1]) j++;
    const width = x[j + 1] - x[j], after = (value - x[j]) / width, before = 1 - after;
    const result = before * y[j] + after * y[j + 1]
      + ((before ** 3 - before) * bend[j] + (after ** 3 - after) * bend[j + 1]) * width * width / 6;
    return Math.max(0, Math.min(1, result));
  };
}
