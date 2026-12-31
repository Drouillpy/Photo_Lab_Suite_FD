// Collapsible panel and shared live preview for Color Management Pro.
import { applyBlendedCurves } from "./blend.js";
import { curveReader, normalizedCurves } from "./curves.js";
import { applyExposure } from "./exposure.js";
import { applyBalance, axes, tones } from "./balance.js";
import { adjuster, applyHue, hsl, ranges, settings } from "./hue.js";

export const replaceFields = true;
const sources = new Map();
const memory = new Map(); // Selected channel, tone, range and view of each node, for this browser session.
let profileList = null, presetList = null;
const OPEN_KEY = "color-management-pro-open";
let open = { convert: true, curves: true };
try { open = JSON.parse(localStorage.getItem(OPEN_KEY)) ?? open; } catch { /* Storage is optional. */ }

const models = [["RGB", "RGB"], ["Gray", "Grayscale"], ["YUV", "YUV"], ["HSV", "HSV"], ["HSL", "HSL"], ["CMYK", "CMYK"],
  ["LAB", "L*a*b*"], ["LCH", "L*C*h°"]];
const intents = [["perceptual", "Perceptual (Perception)"], ["saturation", "Saturation"],
  ["relative", "Relative colorimetric (Colorimétrie relative)"], ["absolute", "Absolute colorimetric (Colorimétrie absolue)"]];
const targets = [["RGB", "RGB (RVB)"], ["Gray", "Grayscale (Niveaux de gris)"]];
const depths = [["8", "8 bits"], ["16", "16 bits"], ["32", "32 bits (float)"]];
const blends = [["normal", "Normal"], ["darken", "Darken (Obscurcir)"], ["multiply", "Multiply (Produit)"],
  ["lighten", "Lighten (Éclaircir)"], ["screen", "Screen (Superposition)"], ["overlay", "Overlay (Incrustation)"],
  ["soft_light", "Soft Light (Lumière tamisée)"], ["linear_light", "Linear Light (Lumière linéaire)"],
  ["color", "Color (Couleur)"], ["luminosity", "Luminosity (Luminosité)"]];
const channels = [["rgb", "RGB", "#edf2fa"], ["r", "Red (Rouge)", "#f18e95"], ["g", "Green (Vert)", "#8bd5a7"], ["b", "Blue (Bleu)", "#91b8f4"]];
const toneNames = { shadows: "Shadows (Ombres)", midtones: "Midtones (Tons moyens)", highlights: "Highlights (Hautes lumières)" };
const balanceSliders = { cyan_red: ["Cyan", "Red", "#25b8c4", "#e0483e"], magenta_green: ["Magenta", "Green", "#cf3fb4", "#3fae55"],
  yellow_blue: ["Yellow", "Blue", "#dfc52f", "#3f66e0"] };
const rangeNames = { master: "Master (Global)", reds: "Reds (Rouges)", yellows: "Yellows (Jaunes)", greens: "Greens (Verts)",
  cyans: "Cyans", blues: "Blues (Bleus)", magentas: "Magentas" };
const hueTitles = { hue: "Hue (Teinte)", saturation: "Saturation", lightness: "Lightness (Luminosité)" };
const straight = () => [[0, 0], [1, 1]];
const LINEAR = JSON.stringify({ rgb: straight(), r: straight(), g: straight(), b: straight() });

function make(tag, css = "", text = "") {
  const node = document.createElement(tag);
  node.style.cssText = css;
  node.textContent = text;
  return node;
}

async function call(path, body) {
  const response = await fetch(path, body && {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The color profile is unavailable.");
  return data;
}

async function pixels(url) {
  if (sources.has(url)) return sources.get(url);
  const pending = (async () => {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Input preview is unavailable. Run the workflow once to refresh it.");
    const image = await createImageBitmap(await response.blob());
    try {
      const ratio = Math.min(1, 768 / Math.max(image.width, image.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.width * ratio));
      canvas.height = Math.max(1, Math.round(image.height * ratio));
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      return context.getImageData(0, 0, canvas.width, canvas.height);
    } finally { image.close(); }
  })();
  sources.set(url, pending);
  while (sources.size > 4) sources.delete(sources.keys().next().value);
  try { return await pending; }
  catch (error) { sources.delete(url); throw error; }
}

const tables = new Map();
const GRID = 52;
function colorTable(request) {
  const id = JSON.stringify(request);
  if (!tables.has(id)) {
    const pending = fetch("/api/color-management/tables", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: id,
    }).then(async response => {
      if (!response.ok) throw new Error((await response.json()).error);
      const data = await response.arrayBuffer();
      return data.byteLength ? Float32Array.from(new Uint16Array(data), value => value / 257) : null;
    });
    pending.catch(() => tables.delete(id));
    tables.set(id, pending);
    while (tables.size > 8) tables.delete(tables.keys().next().value);
  }
  return tables.get(id);
}

// Applies a profile conversion by interpolating its color table.
function transform(input, table) {
  const output = new Uint8ClampedArray(input.length);
  const strideG = GRID * 3, strideR = GRID * GRID * 3;
  for (let i = 0; i < input.length; i += 4) {
    const r = Math.min(GRID - 2, input[i] / 5 | 0), g = Math.min(GRID - 2, input[i + 1] / 5 | 0), b = Math.min(GRID - 2, input[i + 2] / 5 | 0);
    const fr = input[i] / 5 - r, fg = input[i + 1] / 5 - g, fb = input[i + 2] / 5 - b;
    const at = r * strideR + g * strideG + b * 3;
    for (let c = 0; c < 3; c++) {
      const o = at + c;
      const near = (table[o] * (1 - fb) + table[o + 3] * fb) * (1 - fg)
        + (table[o + strideG] * (1 - fb) + table[o + strideG + 3] * fb) * fg;
      const far = (table[o + strideR] * (1 - fb) + table[o + strideR + 3] * fb) * (1 - fg)
        + (table[o + strideR + strideG] * (1 - fb) + table[o + strideR + strideG + 3] * fb) * fg;
      output[i + c] = near * (1 - fr) + far * fr;
    }
    output[i + 3] = input[i + 3];
  }
  return output;
}

// Color space of a profile: "RGB", "Grayscale" or "CMYK".
async function spaceOf(profile) {
  profileList ??= call("/api/color-management/profiles").catch(error => { profileList = null; throw error; });
  const known = (await profileList).profiles.find(entry => entry.id === profile);
  return (known ?? await call("/api/color-management/profiles/describe", { profile })).space;
}

export function render(panel, context) {
  const key = context.cacheId + "/" + context.nodeId;
  const ui = memory.get(key) ?? { channel: "rgb", point: -1, tone: "midtones", range: "master", view: "modified" };
  memory.set(key, ui);
  const params = context.getParams();
  let alive = true, source = null, frame = 0, curveInput = null, toGray = null, work = null, display = null, state = null,
    startGray = params.convert_enabled && params.convert_target === "Gray", workGray = startGray, profileNote = "", drawCurve = () => {};
  const locks = [];
  const stages = []; // Finished steps are reused, so moving a slider only recomputes what follows it.
  // Settings of one section without their prefix. Values follow the slider being moved.
  const group = name => Object.fromEntries(Object.entries(params).filter(([field]) => field.startsWith(name + "_"))
    .map(([field, value]) => [field.slice(name.length + 1), value]));

  function dropdown(parent, title, entries, value, onChange) {
    const row = make("label", "display:flex;align-items:center;gap:8px;margin:5px 0;font-size:12px");
    row.append(make("span", "flex:0 0 38%", title));
    const select = make("select", "flex:1;min-width:0");
    select.setAttribute("aria-label", title);
    for (const [id, text] of entries) {
      const option = make("option", "", text);
      option.value = id;
      select.append(option);
    }
    select.value = value;
    select.addEventListener("change", () => onChange(select.value));
    row.append(select);
    parent.append(row);
    return select;
  }
  function checkbox(parent, name, text) {
    const label = make("label", "display:flex;align-items:center;gap:6px;margin:5px 0;font-size:12px");
    const box = make("input");
    box.type = "checkbox";
    box.checked = params[name];
    box.dataset.param = name;
    box.addEventListener("change", () => context.setParam(name, box.checked));
    label.append(box, text);
    parent.append(label);
  }
  // options: name(), limits(), background(), reset(), left and right (or title), live(), step,
  // travel: { value(position), position(value) } for a slider that is finer around its center (-1 to 1)
  function slider(parent, id, options) {
    const block = make("div", "margin:0 0 8px");
    const head = make("div", "display:flex;justify-content:space-between;align-items:center;font-size:12px");
    const value = make("input", "width:72px;text-align:center");
    value.type = "number";
    const range = make("input", "width:100%;height:8px;margin:6px 0 0;border-radius:4px;appearance:none;cursor:pointer");
    range.type = "range";
    range.title = "Double-click to reset";
    range.dataset.slider = id;
    const title = options.title ?? `${options.left} / ${options.right}`;
    for (const input of [range, value]) input.setAttribute("aria-label", title);
    head.append(...(options.title ? [make("span", "", title), value]
      : [make("span", "flex:1", options.left), value, make("span", "flex:1;text-align:right", options.right)]));
    const { travel, step = 1 } = options, digits = (String(step).split(".")[1] ?? "").length;
    const fit = number => {
      const [low, high] = options.limits();
      return Number(Math.max(low, Math.min(high, number)).toFixed(digits));
    };
    const read = () => fit(travel ? travel.value(range.valueAsNumber / 1000) : range.valueAsNumber);
    const save = number => context.setParam(options.name(), fit(number));
    range.addEventListener("input", () => {
      value.value = params[options.name()] = read();
      options.live?.();
      schedule();
    });
    range.addEventListener("change", () => save(read()));
    range.addEventListener("dblclick", () => save(options.reset?.() ?? 0));
    value.addEventListener("change", () => save(Number.isFinite(value.valueAsNumber) ? value.valueAsNumber : options.reset?.() ?? 0));
    block.append(head, range);
    parent.append(block);
    return () => {
      const [low, high] = options.limits(), current = params[options.name()];
      Object.assign(value, { min: low, max: high, step, value: current });
      if (travel) Object.assign(range, { min: -1000, max: 1000, step: 1, value: travel.position(current) * 1000 });
      else Object.assign(range, { min: low, max: high, step, value: current });
      range.style.background = `linear-gradient(90deg,${options.background().join(",")})`;
    };
  }

  // Preset menu. kind is "all" or "curves"; keys are the settings it saves.
  function presetBar(parent, kind, keys) {
    const bar = make("div", "margin:3px 0 8px");
    bar.dataset.presets = kind;
    const row = make("div", "display:flex;gap:5px;align-items:center");
    const select = make("select", "flex:1;min-width:0");
    select.className = "preset-select";
    select.setAttribute("aria-label", kind === "all" ? "Presets for all settings" : "Curve presets");
    const button = (text, action) => { const node = make("button", "flex:none", text); node.type = "button"; node.addEventListener("click", action); return node; };
    const remove = button("Delete", async () => {
      if (remove.textContent !== "Delete?") { remove.textContent = "Delete?"; return; }
      await update("delete", { name: select.value.slice(1) });
    });
    const form = make("div", "display:none;gap:5px;margin-top:5px");
    const name = make("input", "flex:1;min-width:0");
    name.type = "text"; name.maxLength = 80; name.placeholder = "Preset name";
    name.setAttribute("aria-label", "Preset name");
    const confirm = button("OK", () => store());
    const close = () => { form.style.display = "none"; confirm.textContent = "OK"; note.textContent = ""; };
    form.append(name, confirm, button("Cancel", close));
    const open = button("Save", () => {
      name.value = select.value.startsWith("*") ? select.value.slice(1) : ui.presets?.[kind] ?? "";
      form.style.display = "flex";
      name.focus();
    });
    const note = make("div", "font-size:12px;color:var(--muted);margin-top:4px");
    note.className = "preset-note";
    note.setAttribute("role", "status");
    row.append(select, open, remove);
    bar.append(row, form, note);
    parent.append(bar);
    name.addEventListener("input", () => { confirm.textContent = "OK"; note.textContent = ""; });
    name.addEventListener("keydown", event => {
      event.stopPropagation();
      if (event.key === "Enter") { event.preventDefault(); store(); }
      if (event.key === "Escape") close();
    });
    const values = settings => Object.fromEntries(keys.map(field => [field, settings[field]]));
    const stamp = settings => JSON.stringify(keys.map(field => {
      if (field !== "curves_all_curves_json") return settings[field];
      try { return normalizedCurves(settings[field]); } catch { return settings[field]; }
    }));
    function fill({ defaults, [kind]: entries }) {
      select.replaceChildren();
      const add = (value, text) => { const option = make("option", "", text); option.value = value; select.append(option); };
      const now = stamp(params), same = entries.filter(entry => stamp(entry.settings) === now).map(entry => entry.name);
      const match = same.includes(ui.presets?.[kind]) ? ui.presets[kind] : same[0];
      const neutral = match === undefined && stamp(defaults) === now;
      if (match === undefined && !neutral) add("custom", "Custom (Personnaliser)");
      add("default", "Default (Par défaut)");
      for (const entry of entries) add("*" + entry.name, entry.name);
      select.value = match !== undefined ? "*" + match : neutral ? "default" : "custom";
      remove.disabled = match === undefined;
      remove.textContent = "Delete";
    }
    const load = async () => {
      presetList ??= call("/api/color-management/presets").catch(error => { presetList = null; throw error; });
      return presetList;
    };
    async function update(action, body) {
      try {
        const data = await call(`/api/color-management/presets/${action}`, { kind, ...body });
        if (data.exists) { confirm.textContent = "Replace"; note.textContent = "This preset already exists."; return; }
        presetList = Promise.resolve(data);
        if (!alive) return;
        close();
        fill(data);
      } catch (error) { if (alive) note.textContent = error.message; }
    }
    function store() {
      ui.presets = { ...ui.presets, [kind]: name.value.trim().replace(/\s+/g, " ") };
      update("save", { name: name.value, settings: values(params), replace: confirm.textContent === "Replace" });
    }
    select.addEventListener("change", async () => {
      if (select.value === "custom") return;
      try {
        const data = await load(), chosen = select.value.slice(1);
        const settings = select.value === "default" ? data.defaults : data[kind].find(entry => entry.name === chosen).settings;
        ui.presets = { ...ui.presets, [kind]: select.value === "default" ? undefined : chosen };
        context.setParams(values(settings));
      } catch (error) { note.textContent = error.message; }
    });
    load().then(data => { if (alive) fill(data); }).catch(error => { if (alive) note.textContent = error.message; });
  }

  function section(name, title, state, reset) {
    const box = make("details", "border:1px solid var(--line,#3a475a);border-radius:6px;margin:0 0 6px");
    box.dataset.section = name;
    box.open = Boolean(open[name]);
    const enabled = params[`${name}_enabled`];
    const summary = make("summary", "display:flex;align-items:center;gap:7px;padding:7px 9px;cursor:pointer;list-style:none;user-select:none");
    const arrow = make("span", "width:10px;color:var(--muted)", box.open ? "▾" : "▸");
    const toggle = make("input", "margin:0");
    toggle.type = "checkbox";
    toggle.checked = enabled;
    toggle.title = "Apply this step";
    toggle.setAttribute("aria-label", `Apply ${title}`);
    toggle.addEventListener("click", event => event.stopPropagation());
    toggle.addEventListener("change", () => context.setParam(`${name}_enabled`, toggle.checked));
    const info = make("span", "margin-left:auto;padding-left:8px;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0", enabled ? state : "Off");
    info.className = "section-state";
    summary.append(arrow, toggle, make("strong", "font-size:13px;white-space:nowrap", title), info);
    const body = make("div", `padding:2px 9px 9px;${enabled ? "" : "opacity:.5"}`);
    if (reset) {
      const button = make("button", "", "Reset");
      button.type = "button";
      button.addEventListener("click", () => context.setParams(Object.fromEntries(
        Object.entries(reset).map(([field, value]) => [`${name}_${field}`, value]))));
      body.resetButton = button;
    }
    box.addEventListener("toggle", () => {
      open = { ...open, [name]: box.open };
      arrow.textContent = box.open ? "▾" : "▸";
      try { localStorage.setItem(OPEN_KEY, JSON.stringify(open)); } catch { /* Storage is optional. */ }
      if (box.open) drawCurve();
      window.drawWires?.(); // The output port moves when the node's height changes.
    });
    box.append(summary, body);
    panel.append(box);
    // In grayscale, color settings are switched off like Photoshop's.
    const notice = make("div", "display:none;padding:2px 9px 9px;font-size:12px;color:var(--muted);line-height:1.4",
      "These settings need colors. In section 3, convert to an RGB profile to use them.");
    box.append(notice);
    const lock = locked => {
      body.inert = locked;
      body.style.display = locked ? "none" : "";
      notice.style.display = locked ? "" : "none";
      info.textContent = !enabled ? "Off" : locked ? "RGB only" : state;
    };
    return { body, info, lock };
  }

  panel.append(make("strong", "display:block;margin:2px 0;font-size:12px", "Presets (Préréglages)"));
  presetBar(panel, "all", Object.keys(params).filter(field => /^(convert|assign|profile|exposure|curves|balance|hue)_/.test(field)));

  // 1. Color model and bit depth
  {
    const values = group("convert");
    const { body } = section("convert", "1 · Convert Color", `${values.target === "Gray" ? "Grayscale" : "RGB"} · ${depths.find(([id]) => id === values.bit_depth)?.[1] ?? ""}`);
    const set = field => value => context.setParam(`convert_${field}`, value);
    dropdown(body, "Source", [["auto", "Automatic"], ...models], values.source, set("source"));
    dropdown(body, "Target", targets, values.target, async target => {
      // Keep the assigned profile only when it fits the new mode.
      const space = target === "Gray" ? "Grayscale" : "RGB", changes = { convert_target: target };
      const fits = params.assign_profile === "none" || await spaceOf(params.assign_profile).catch(() => "") === space;
      if (!fits) changes.assign_profile = target === "Gray" ? "sgray" : "srgb";
      if (alive) context.setParams(changes);
    });
    dropdown(body, "Bits per channel", depths, values.bit_depth, set("bit_depth"));
    checkbox(body, "convert_keep_alpha", "Keep alpha");
    if (startGray) body.querySelector('[data-param="convert_keep_alpha"]').disabled = true;
  }

  // 2 and 3. ICC profiles
  function profilePicker(name, title, field, note, assigning) {
    const current = params[field];
    const { body, info } = section(name, title, "");
    const select = make("select", "width:100%;margin:3px 0 6px");
    select.className = `${name}-select`;
    select.setAttribute("aria-label", title.slice(4));
    const browse = make("button", "", "Browse .icc…");
    browse.type = "button";
    const status = make("div", "font-size:12px;color:var(--muted);margin-top:6px;overflow-wrap:anywhere");
    status.className = `${name}-status`;
    body.append(select, browse, status);
    const add = (parent, value, text) => { const option = make("option", "", text); option.value = value; parent.append(option); };
    function fill(entries) {
      select.replaceChildren();
      if (assigning) add(select, "none", "Remove the profile (Ne pas gérer les couleurs)");
      const groups = new Map();
      for (const entry of entries) {
        // Only profiles of the image's own mode can be assigned to it.
        if (assigning && entry.space !== (startGray ? "Grayscale" : "RGB")) continue;
        const heading = `${entry.group} · ${entry.space}`;
        if (!groups.has(heading)) {
          const list = make("optgroup");
          list.label = heading;
          groups.set(heading, list);
          select.append(list);
        }
        add(groups.get(heading), entry.id, entry.name);
      }
      if (![...select.options].some(option => option.value === current)) {
        add(select, current, current ? current.split(/[\\/]/).at(-1) : "Choose a profile");
      }
      select.value = current;
    }
    fill([]);
    select.addEventListener("change", () => context.setParam(field, select.value));
    browse.addEventListener("click", async () => {
      browse.disabled = true;
      try {
        const { profile } = await call("/api/color-management/profiles/pick", { profile: current });
        if (profile) context.setParam(field, profile);
      } catch (error) { status.textContent = error.message; }
      finally { browse.disabled = false; }
    });
    (async () => {
      try {
        const describe = current === "none" ? { name: "No profile" } : await call("/api/color-management/profiles/describe", { profile: current });
        await spaceOf("srgb"); // Loads the list.
        const { profiles } = await profileList;
        if (!alive) return;
        fill(profiles);
        if (params[`${name}_enabled`]) info.textContent = describe.name;
        const mode = startGray ? "Grayscale" : "RGB", same = { srgb: "Grayscale", sgray: "RGB" }[current] === mode;
        if (current === "none") status.textContent = "The file will have no color profile.";
        else if (assigning && describe.space !== mode && !same) {
          status.textContent = `This is a ${describe.space} profile but the image is ${mode}. Choose ${startGray ? "sGray" : "sRGB"} or another ${mode} profile.`;
          status.style.color = "#f2b36b";
        } else status.textContent = `${same ? mode : describe.space} · ${typeof note === "function" ? note(describe.space) : note}`;
      } catch (error) { if (alive) status.textContent = error.message; }
    })();
    return body;
  }
  profilePicker("assign", "2 · Assign Profile", "assign_profile", startGray
    ? "Pixel values stay unchanged. After the change to grayscale the image is sGray." : "Pixel values stay unchanged. Generated images are sRGB.", true);
  {
    const body = profilePicker("profile", "3 · Convert to Profile", "profile_destination", space => "Colors stay the same, pixel values change."
      + (startGray && space === "RGB" ? " Back to RGB: every color setting below is available." : ""), false);
    dropdown(body, "Rendering intent", intents, params.profile_intent, value => context.setParam("profile_intent", value));
    checkbox(body, "profile_black_point", "Black point compensation (Compensation du point noir)");
    const absolute = params.profile_intent === "absolute";
    if (absolute) body.querySelector('[data-param="profile_black_point"]').disabled = true;
    body.append(make("div", "font-size:12px;color:var(--muted)", `Engine: Little CMS (Windows, macOS, Linux)${absolute ? " · absolute colorimetric ignores the black point" : ""}`));
  }

  // 4. Exposure
  {
    const { exposure, offset, gamma } = group("exposure");
    const neutral = !exposure && !offset && gamma === 1;
    const { body } = section("exposure", "4 · Exposure", neutral ? "Neutral" : `• ${exposure > 0 ? "+" : ""}${exposure} · ${offset} · ${gamma}`,
      { exposure: 0, offset: 0, gamma: 1 });
    const fine = limit => ({ value: p => limit * p ** 3, position: v => Math.cbrt(v / limit) });
    const gray = () => ["#111", "#8a8f98", "#fff"];
    for (const options of [
      { id: "exposure", title: "Exposure (Exposition)", limits: () => [-20, 20], step: .01, travel: fine(20), background: gray },
      { id: "offset", title: "Offset (Décalage)", limits: () => [-.5, .5], step: .0001, travel: fine(.5), background: gray },
      // As in Photoshop, high gamma values are on the left.
      { id: "gamma", title: "Gamma correction (Correction gamma)", limits: () => [.01, 9.99], step: .01, reset: () => 1,
        travel: { value: p => p < 0 ? 9.99 ** -p : .01 ** p, position: v => v > 1 ? -Math.log(v) / Math.log(9.99) : Math.log(v) / Math.log(.01) },
        background: () => ["#fff", "#8a8f98", "#111"] },
    ]) slider(body, options.id, { ...options, name: () => `exposure_${options.id}` })();
    body.append(body.resetButton);
  }

  // 5. Curves
  {
    let curves;
    try { curves = normalizedCurves(params.curves_all_curves_json); } catch { curves = normalizedCurves(LINEAR); }
    const bent = id => JSON.stringify(curves[id]) !== "[[0,0],[1,1]]";
    const mode = params.curves_blend_mode;
    const { body } = section("curves", "5 · Curves", [channels.some(([id]) => bent(id)) && "•", blends.find(([id]) => id === mode)?.[1].split(" (")[0],
      `${params.curves_opacity}%`].filter(Boolean).join(" "), { blend_mode: "normal", opacity: 100, all_curves_json: LINEAR });
    presetBar(body, "curves", ["curves_blend_mode", "curves_opacity", "curves_all_curves_json"]);
    dropdown(body, "Blend mode", blends, mode, value => context.setParam("curves_blend_mode", value));
    slider(body, "opacity", { title: "Opacity (%)", name: () => "curves_opacity", limits: () => [0, 100], reset: () => 100,
      background: () => ["#39465a", "#91b8f4"] })();

    const dots = make("div", "display:flex;gap:8px;margin:8px 0");
    dots.className = "curve-channels";
    const fills = { rgb: "conic-gradient(#f33,#fd3,#3d5,#3cf,#46f,#e3e,#f33)", r: "#ff1010", g: "#2db84d", b: "#1068ff" };
    for (const [id, title] of channels) {
      const dot = make("button", `flex:none;box-sizing:border-box;width:24px;min-width:0;height:24px;min-height:0;padding:0;border-radius:50%;background:${fills[id]}`);
      dot.type = "button";
      dot.dataset.channel = id;
      dot.title = title;
      dot.setAttribute("aria-label", title);
      dot.addEventListener("click", () => { ui.channel = id; ui.point = -1; drawCurve(); });
      dots.append(dot);
    }
    body.append(dots);
    const canvas = make("canvas", "display:block;width:100%;height:auto;border-radius:4px;background:#1b2431;cursor:crosshair;touch-action:none;outline:none");
    canvas.className = "curve-canvas";
    canvas.width = 640; canvas.height = 520;
    canvas.tabIndex = 0;
    canvas.title = "Click to add a point. Drag it to move it, or out of the graph to remove it.";
    canvas.setAttribute("aria-label", "Curve. Arrow keys move the selected point, Delete removes it.");
    body.append(canvas);

    const fields = make("div", "display:flex;gap:12px;align-items:center;margin:7px 0;font-size:12px");
    const [entry, exit] = ["Input (Entrée)", "Output (Sortie)"].map(title => {
      const label = make("label", "display:flex;gap:6px;align-items:center", title);
      const input = make("input", "width:58px;text-align:center");
      Object.assign(input, { type: "number", min: 0, max: 255, step: 1 });
      input.setAttribute("aria-label", title);
      label.append(input);
      fields.append(label);
      return input;
    });
    const foot = make("div", "display:flex;gap:5px");
    const one = make("button", "", "Reset channel");
    one.type = "button";
    foot.append(one, body.resetButton);
    body.append(fields, foot);

    // The graph, with a gradient bar on its left and below it, as in Photoshop.
    const edge = 14, bar = 16, left = edge + bar + 8, top = edge, width = canvas.width - left - edge, height = canvas.height - top - bar - edge - 8;
    const place = ([x, y]) => [left + x * width, top + (1 - y) * height];
    const points = () => curves[ui.channel];
    const GAP = 4 / 255, LIMIT = 16;
    let histogram = null, counted = null, held = null;
    function countLevels() {
      counted = curveInput;
      const bins = Object.fromEntries(channels.map(([id]) => [id, new Float64Array(256)]));
      for (let i = 0; i < counted.length; i += 4) {
        const r = counted[i], g = counted[i + 1], b = counted[i + 2];
        bins.r[r]++; bins.g[g]++; bins.b[b]++;
        bins.rgb[Math.round(.3 * r + .59 * g + .11 * b)]++;
      }
      histogram = Object.fromEntries(Object.entries(bins).map(([id, values]) => {
        const smooth = values.map((value, i) => (value * 2 + (values[i - 1] ?? value) + (values[i + 1] ?? value)) / 4);
        // Ignore the few tallest bars, or a flat area would hide the rest.
        const peak = [...smooth].sort((a, b) => b - a)[6] || 1;
        return [id, smooth.map(value => Math.min(1, value / peak))];
      }));
    }
    drawCurve = () => {
      if (workGray && ui.channel !== "rgb") { ui.channel = "rgb"; ui.point = -1; }
      if (curveInput && counted !== curveInput) countLevels();
      const pen = canvas.getContext("2d"), color = channels.find(([id]) => id === ui.channel)[2];
      const ends = { rgb: "#fff", r: "#f00", g: "#0f0", b: "#00f" }[ui.channel];
      pen.clearRect(0, 0, canvas.width, canvas.height);
      for (const [x, y, w, h, line] of [[edge, top, bar, height, [0, top + height, 0, top]], [left, top + height + 8, width, bar, [left, 0, left + width, 0]]]) {
        const shade = pen.createLinearGradient(...line);
        shade.addColorStop(0, "#000"); shade.addColorStop(1, ends);
        pen.fillStyle = shade; pen.fillRect(x, y, w, h);
      }
      if (histogram) {
        pen.fillStyle = "#ffffff2e";
        pen.beginPath();
        pen.moveTo(...place([0, 0]));
        histogram[ui.channel].forEach((value, i) => pen.lineTo(...place([i / 255, value])));
        pen.lineTo(...place([1, 0]));
        pen.fill();
      }
      pen.strokeStyle = "#45546a"; pen.lineWidth = 1.5;
      pen.beginPath();
      for (let i = 0; i <= 4; i++) {
        pen.moveTo(...place([i / 4, 0])); pen.lineTo(...place([i / 4, 1]));
        pen.moveTo(...place([0, i / 4])); pen.lineTo(...place([1, i / 4]));
      }
      pen.moveTo(...place([0, 0])); pen.lineTo(...place([1, 1]));
      pen.stroke();
      function trace(list, stroke, thickness) {
        const read = curveReader(list);
        pen.strokeStyle = stroke; pen.lineWidth = thickness;
        pen.beginPath();
        for (let x = 0; x <= width; x++) pen[x ? "lineTo" : "moveTo"](...place([x / width, read(x / width)]));
        pen.stroke();
      }
      if (ui.channel === "rgb" && !workGray) for (const [id, , stroke] of channels.slice(1)) if (bent(id)) trace(curves[id], stroke + "99", 1.5);
      trace(points(), color, 3);
      points().forEach((point, index) => {
        pen.beginPath(); pen.arc(...place(point), 7, 0, 2 * Math.PI);
        pen.fillStyle = index === ui.point ? color : "#1b2431"; pen.fill();
        pen.strokeStyle = color; pen.lineWidth = 3; pen.stroke();
      });
      const selected = points()[ui.point];
      for (const [input, axis] of [[entry, 0], [exit, 1]]) {
        input.disabled = !selected;
        if (document.activeElement !== input) input.value = selected ? Math.round(selected[axis] * 255) : "";
      }
      dots.style.display = workGray ? "none" : "flex"; // Grayscale has a single curve.
      for (const dot of dots.children) {
        dot.setAttribute("aria-pressed", dot.dataset.channel === ui.channel);
        dot.style.border = dot.dataset.channel === ui.channel ? "2px solid #fff" : "2px solid transparent";
      }
    };
    const clamp = (value, low = 0, high = 1) => Math.max(low, Math.min(high, value));
    const locate = event => {
      const bounds = canvas.getBoundingClientRect();
      return [((event.clientX - bounds.left) / bounds.width * canvas.width - left) / width,
        1 - ((event.clientY - bounds.top) / bounds.height * canvas.height - top) / height];
    };
    const near = ([x, y]) => points().findIndex(([px, py]) => Math.hypot((x - px) * width, (y - py) * height) <= 16);
    const live = () => { params.curves_all_curves_json = JSON.stringify(curves); drawCurve(); schedule(); };
    const commit = () => { ui.curveFocus = true; context.setParam("curves_all_curves_json", JSON.stringify(curves)); };
    // Keeps a point between its neighbours.
    const between = (list, index, [x, y]) => [clamp(x, index ? list[index - 1][0] + GAP : 0,
      index < list.length - 1 ? list[index + 1][0] - GAP : 1), clamp(y)];
    function removePoint(index) {
      if (index <= 0 || index >= points().length - 1) return; // The two ends always stay.
      points().splice(index, 1);
      ui.point = -1;
      commit();
    }
    canvas.addEventListener("pointerdown", event => {
      if (event.button) return;
      const point = locate(event);
      let index = near(point);
      if (index < 0) {
        const [x, y] = point, list = points();
        if (x < 0 || x > 1 || y < 0 || y > 1 || list.length >= LIMIT) return;
        if (list.some(([px]) => Math.abs(px - x) < GAP)) return;
        index = list.findIndex(([px]) => px > x);
        if (index < 0) index = list.length;
        list.splice(index, 0, [x, y]);
      }
      ui.point = index;
      held = { index, rest: points().filter((_, i) => i !== index), last: points().length - 1, moved: points()[index] };
      canvas.setPointerCapture(event.pointerId);
      live();
    });
    canvas.addEventListener("pointermove", event => {
      if (!held) { canvas.style.cursor = near(locate(event)) < 0 ? "crosshair" : "move"; return; }
      const point = locate(event), inner = held.index > 0 && held.index < held.last;
      const out = inner && (point[0] < -.05 || point[0] > 1.05 || point[1] < -.07 || point[1] > 1.07);
      const list = held.rest.map(item => [...item]);
      if (!out) {
        list.splice(held.index, 0, held.moved);
        held.moved = list[held.index] = between(list, held.index, point);
      }
      curves[ui.channel] = list;
      ui.point = out ? -1 : held.index;
      live();
    });
    const release = () => { if (held) { held = null; commit(); } };
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("contextmenu", event => {
      event.preventDefault();
      event.stopPropagation();
      removePoint(near(locate(event)));
    });
    function moveSelected(x, y) {
      points()[ui.point] = between(points(), ui.point, [x, y]);
      commit();
    }
    canvas.addEventListener("keydown", event => {
      const selected = points()[ui.point];
      const step = (event.shiftKey ? 10 : 1) / 255;
      const move = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[event.key];
      if (!selected || !(move || event.key === "Delete" || event.key === "Backspace")) return;
      event.preventDefault();
      event.stopPropagation();
      if (move) moveSelected(selected[0] + move[0], selected[1] + move[1]);
      else removePoint(ui.point);
    });
    for (const [input, axis] of [[entry, 0], [exit, 1]]) {
      input.addEventListener("change", () => {
        const next = [...points()[ui.point]];
        if (Number.isFinite(input.valueAsNumber)) next[axis] = input.valueAsNumber / 255;
        moveSelected(...next);
      });
    }
    one.addEventListener("click", () => { curves[ui.channel] = straight(); ui.point = -1; commit(); });
    if (ui.curveFocus) {
      ui.curveFocus = false;
      requestAnimationFrame(() => { if (alive) canvas.focus({ preventScroll: true }); });
    }
    drawCurve();
  }

  // 6. Color balance
  {
    const used = tones.filter(tone => axes.some(axis => params[`balance_${tone}_${axis}`]));
    const { body, lock } = section("balance", "6 · Color Balance", used.length ? "• Modified" : "Neutral",
      { preserve_luminosity: true, ...Object.fromEntries(tones.flatMap(tone => axes.map(axis => [`${tone}_${axis}`, 0]))) });
    locks.push(lock);
    const tone = dropdown(body, "Tone", tones.map(id => [id, toneNames[id] + (used.includes(id) ? " •" : "")]), ui.tone, value => {
      ui.tone = value;
      updates.forEach(update => update());
    });
    tone.classList.add("balance-tone");
    const updates = axes.map(axis => {
      const [left, right, from, to] = balanceSliders[axis];
      return slider(body, axis, { left, right, name: () => `balance_${ui.tone}_${axis}`, limits: () => [-100, 100],
        background: () => [from, "#8a8f98", to] });
    });
    updates.forEach(update => update());
    checkbox(body, "balance_preserve_luminosity", "Preserve luminosity (Conserver la luminosité)");
    body.append(body.resetButton);
  }

  // 7. Hue and saturation
  {
    const colorize = params.hue_colorize;
    const used = Object.keys(rangeNames).filter(name => settings.some(item => params[`hue_${name}_${item}`]));
    const { body, lock } = section("hue", "7 · Hue/Saturation", colorize ? "• Colorize" : used.length ? "• Modified" : "Neutral", {
      ...Object.fromEntries(Object.keys(rangeNames).flatMap(name => settings.map(item => [`${name}_${item}`, 0]))),
      colorize: false, colorize_hue: 0, colorize_saturation: 25, colorize_lightness: 0 });
    locks.push(lock);
    const range = dropdown(body, "Range", Object.entries(rangeNames).map(([id, title]) => [id, title + (used.includes(id) ? " •" : "")]),
      ui.range, value => { ui.range = value; show(); });
    range.classList.add("hue-range");
    range.disabled = colorize;
    const updates = settings.map(item => slider(body, item, { title: hueTitles[item],
      name: () => `hue_${colorize ? "colorize" : ui.range}_${item}`,
      limits: () => colorize && item !== "lightness" ? [0, item === "hue" ? 360 : 100] : item === "hue" ? [-180, 180] : [-100, 100],
      reset: () => colorize && item === "saturation" ? 25 : 0,
      background: () => {
        const base = colorize ? params.hue_colorize_hue : ranges[ui.range] ?? 0;
        return item === "hue" ? Array.from({ length: 13 }, (_, i) => `hsl(${(colorize ? 0 : base + 180) + i * 30} 85% 55%)`)
          : item === "saturation" ? ["#8a8a8a", `hsl(${base} 90% 50%)`] : ["#000", "#888", "#fff"];
      },
      live: () => paint() }));
    const strip = make("canvas", "display:block;width:100%;height:30px;border-radius:4px;margin:8px 0");
    strip.className = "hue-strip";
    strip.width = 360; strip.height = 30;
    strip.setAttribute("aria-label", "Original hues above, adjusted hues below");
    body.append(strip);
    const css = color => `rgb(${color.map(value => Math.round(value * 255)).join(" ")})`;
    function paint() {
      const pen = strip.getContext("2d"), adjust = adjuster(group("hue"));
      for (let x = 0; x < 360; x++) {
        const color = hsl((x + 180) % 360, 1, .5);
        pen.fillStyle = css(color); pen.fillRect(x, 0, 1, 14);
        pen.fillStyle = css(params.hue_enabled ? adjust(...color) : color); pen.fillRect(x, 16, 1, 14);
      }
      pen.clearRect(0, 14, 360, 2);
      if (colorize || ui.range === "master") return;
      const center = (ranges[ui.range] + 180) % 360;
      for (const turn of [-360, 0, 360]) {
        pen.fillStyle = "#ffffff66"; pen.fillRect(center + turn - 45, 14, 90, 2);
        pen.fillStyle = "#fff"; pen.fillRect(center + turn - 15, 14, 30, 2);
      }
    }
    function show() { updates.forEach(update => update()); paint(); }
    show();
    checkbox(body, "hue_colorize", "Colorize (Redéfinir)");
    body.append(body.resetButton);
  }

  // Shared preview
  const controls = make("div", "display:flex;gap:5px;margin:8px 0 6px");
  const views = [["original", "Original"], ["modified", "Modified"]].map(([name, title]) => {
    const button = make("button", "", title);
    button.type = "button";
    button.addEventListener("click", () => { ui.view = name; mark(); schedule(); });
    controls.append(button);
    return [name, button];
  });
  function mark() {
    for (const [name, button] of views) {
      button.setAttribute("aria-pressed", name === ui.view);
      button.style.borderColor = button.style.color = name === ui.view ? "var(--accent)" : "";
    }
  }
  mark();
  const canvas = make("canvas", "display:none;width:100%;height:auto;border-radius:5px");
  canvas.className = "management-image";
  canvas.setAttribute("aria-label", "Live preview of all color adjustments");
  const status = make("div", "font-size:12px;color:var(--muted);margin:5px 0;line-height:1.4", "Loading input preview...");
  status.className = "management-status";
  status.setAttribute("role", "status");
  panel.append(controls, canvas, status);
  for (const name of ["pointerdown", "dblclick"]) panel.addEventListener(name, event => event.stopPropagation());

  function compute() {
    const exposure = group("exposure"), curves = group("curves"), balance = group("balance"), hue = group("hue");
    // Grayscale uses the main curve only.
    const curveData = workGray ? JSON.stringify({ rgb: normalizedCurves(curves.all_curves_json).rgb }) : curves.all_curves_json;
    const steps = [
      [Boolean(toGray), "gray", data => transform(data, toGray)],
      [Boolean(work), "work", data => transform(data, work)],
      [params.exposure_enabled, exposure, data => applyExposure(data, exposure)],
      [params.curves_enabled, { ...curves, workGray }, data => applyBlendedCurves(data, curveData, curves.blend_mode, curves.opacity)],
      [params.balance_enabled && !workGray, balance, data => applyBalance(data, balance)],
      [params.hue_enabled && !workGray, hue, data => applyHue(data, hue)],
      [Boolean(display), "display", data => transform(data, display)],
    ];
    let data = source.data, fresh = false;
    steps.forEach(([enabled, values, apply], index) => {
      const stamp = enabled ? JSON.stringify(values) : "off";
      if (fresh || stages[index]?.stamp !== stamp) {
        stages[index] = { stamp, data: enabled ? apply(data) : data };
        fresh = true;
      }
      data = stages[index].data;
    });
    if (curveInput !== stages[2].data) {
      curveInput = stages[2].data; // The curve's histogram shows what the curve receives.
      drawCurve();
    }
    return data;
  }
  function draw() {
    frame = 0;
    if (!alive || !source) return;
    try {
      const original = ui.view === "original", adjusted = compute();
      canvas.width = source.width; canvas.height = source.height;
      canvas.getContext("2d").putImageData(original ? source : new ImageData(new Uint8ClampedArray(adjusted), source.width, source.height), 0, 0);
      canvas.style.display = "block";
      status.textContent = original ? "Original input" : `Live preview${profileNote}`;
    } catch (error) { status.textContent = error.message; }
  }
  function schedule() { if (alive && !frame) frame = requestAnimationFrame(draw); }
  context.onDispose(() => { alive = false; cancelAnimationFrame(frame); });

  // The mode that the adjustments work in decides which settings are available.
  async function findMode() {
    if (!params.convert_enabled) startGray = state?.ui?.gray === true;
    workGray = startGray;
    if (startGray && params.profile_enabled) workGray = await spaceOf(params.profile_destination).catch(() => "") !== "RGB";
    if (!alive) return;
    locks.forEach(lock => lock(workGray));
    drawCurve();
    window.drawWires?.();
  }

  (async () => {
    try {
      const connected = context.isConnected("image");
      if (connected) state = await context.getEditorState().catch(() => null);
      if (!alive) return;
      await findMode();
      if (!connected) { status.textContent = "Connect an image to preview the result."; return; }
      const upstream = context.getInputSource("image");
      let url;
      if (upstream?.type === "source") {
        if (!upstream.params.asset) { status.textContent = "Choose an image in Load Image."; return; }
        url = "/api/curves-pro/source/" + encodeURIComponent(upstream.params.asset);
      } else url = state?.inputs?.image?.url;
      if (!url) { status.textContent = "Run the workflow once to enable the live preview."; return; }
      const loaded = await pixels(url);
      if (!alive) return;
      const assigned = params.assign_enabled && params.assign_profile !== "none" ? params.assign_profile : null;
      const request = { gray: startGray, source: assigned, destination: params.profile_enabled ? params.profile_destination : null,
        intent: params.profile_intent, black_point: params.profile_black_point };
      try {
        const managed = assigned || params.profile_enabled;
        [toGray, work, display] = await Promise.all([
          params.convert_enabled && startGray ? colorTable({ stage: "gray" }) : null,
          ...["work", "display"].map(stage => managed ? colorTable({ ...request, stage }) : null)]);
        if (managed) profileNote = " · colors as shown in a color-managed application";
      } catch (error) { profileNote = ` · profiles not simulated: ${error.message}`; }
      if (!alive) return;
      source = loaded;
      schedule();
    } catch (error) { if (alive) status.textContent = error.message; }
  })();
}
