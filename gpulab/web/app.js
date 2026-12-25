// The page's frame: seven layers, one open at a time, and the lab's state as it changes. Machines is here too.
import { api, ask, attempt, el, gb, key, list, many, NeedsToken, toast, tokens } from "/web/ui.js";
import { Fit } from "/web/fit.js";
import { Custom } from "/web/custom.js";
import { lab } from "/web/parts.js";
import { Results } from "/web/results.js";
import { SydeBy } from "/web/sydeby.js";
import { Benchmarks, Standardize } from "/web/trials.js";

let state = null, lost = false, open = location.hash.slice(1) || "";

// ---------- Machines ----------
const Machines = (() => {
  let root, editing = null, drawn = "";  // editing: a machine's id, "new", or null
  const lamp = (s) => ({ loaded: "on", loading: "busy", failed: "bad" }[s] || (s == null ? "on" : ""));
  const words = { loaded: "Loaded", loading: "Loading", unloaded: "On disk", failed: "Didn’t load", starting: "Being checked" };

  function cardBar(c, i, all) {
    const box = el("div", null, el("div", { class: "split" }, el("b", null, all > 1 ? `${c.name}, card ${i + 1}` : c.name || "Card"), el("span", { class: "num" }, c.used == null ? gb(c.total, 0) : `${c.used.toFixed(1)} of ${gb(c.total)}`)));
    if (c.used != null) {
      const kv = Math.min(c.context || 0, c.used), pct = (n) => `${(100 * n) / c.total}%`;
      box.append(el("div", { class: "cardbar", role: "img", "aria-label": `${gb(c.used)} of ${gb(c.total)} in use${kv ? `, ${gb(kv)} of it context` : ""}` }, el("i", { style: { width: pct(c.used - kv) } }), kv ? el("i", { class: "kv", style: { width: pct(kv) } }) : null));
      const more = [kv ? `${gb(kv)} is context` : "", c.busy != null ? `${Math.round(c.busy)}% busy` : "", c.temp != null ? `${Math.round(c.temp)} °C` : "", c.power != null ? `${Math.round(c.power)} W` : ""].filter(Boolean);
      if (more.length) box.append(el("small", { class: "soft" }, more.join(", ")));
    }
    return box;
  }
  function machine(m) {
    const now = m.now, busy = state.busy && state.job.entries.some((e) => e.machine === m.id), cards = now.cards || [];
    const row = (x) => el("li", null, el("i", { class: `lamp ${lamp(x.state)}` }), el("div", { class: "wrap" }, el("b", null, x.name), el("small", null, [words[x.state], x.context ? `${tokens(x.context)} of context` : "", x.file && x.file !== x.name ? x.file : "", x.error].filter(Boolean).join(", "))),
      now.can_load && (x.state === "loaded" || x.state === "unloaded" || x.state === "failed") ? key(x.state === "loaded" ? "Unload" : "Load", (e) => attempt(e.target, () => api(`/api/machines/${m.id}/${x.state === "loaded" ? "unload" : "load"}`, { model: x.name }), x.state === "loaded" ? `Unloaded ${x.name}` : `Loaded ${x.name}`), { disabled: busy }) : null);
    return el("section", { class: "machine" }, el("div", { class: "split" }, el("h2", null, m.name), m.simulated ? el("span", { class: "tag" }, "Simulated") : el("span", { class: "soft" }, now.ok ? now.engine || "Answering" : "")),
      now.ok === false ? el("p", { class: "fault-note" }, now.error) : now.ok == null ? el("p", null, "Connecting") : null, now.ok && now.note ? el("p", { class: "fault-note" }, now.note) : null,
      now.ok ? [cards.map((c, i) => cardBar(c, i, cards.length)), now.ram_experts ? el("p", null, `${gb(now.ram_experts)} of experts in system RAM`) : null,
        now.models.length ? el("ul", { class: "models" }, now.models.map(row)) : el("p", null, "It answers, but has no models."), m.may_load ? null : el("p", { class: "soft" }, "Only what it has loaded is tested here. To let the lab load others, change that in Edit.")] : null,
      el("div", { class: "keys" }, key("Check again", (e) => attempt(e.target, () => api(`/api/machines/${m.id}/check`, {}))), m.models_path ? key("Read its model files", (e) => attempt(e.target, () => api(`/api/machines/${m.id}/packs`, {}), "Read. They’re in Fit now")) : null, key("Edit", () => { editing = m.id; draw(true); }, { disabled: busy || m.simulated })));
  }
  function form(m) {
    const inputs = {}, field = (name, title, help, attrs) => { inputs[name] = el("input", { id: `f-${name}`, value: (m && m[name]) || "", autocomplete: "off", spellcheck: "false", ...attrs }); return el("div", { class: "field" }, el("label", { for: `f-${name}` }, title), inputs[name], help ? el("small", null, help) : null); };
    const may = el("input", { type: "checkbox", checked: !!(m && m.may_load) }), files = {};
    const known = el("datalist", { id: "known" }); api("/api/packs").then((p) => known.append(...p.packs.map((x) => el("option", { value: x.file })))).catch(() => {});
    const card = el("input", { id: "f-cards", value: m ? (m.cards || []).map((c) => `${c.name} ${c.gib}`).join(", ") : "", autocomplete: "off", placeholder: "RTX 4090 24" });
    const send = async (e) => {
      e.preventDefault();
      const body = { may_load: may.checked, packs: Object.fromEntries(Object.entries(files).map(([k, i]) => [k, i.value])) };
      if (m) body.id = m.id;
      for (const [k, i] of Object.entries(inputs)) if (k !== "key" || i.value) body[k] = i.value;
      if (body.key_path && !body.key) body.key = "";  // the file is the key now: one saved before would be used instead of it
      body.cards = card.value.split(",").map((t) => t.trim()).filter(Boolean).map((t) => { const x = /^(.*?)\s*(\d+(?:\.\d+)?)\s*(?:GB)?$/i.exec(t); return x ? { name: x[1] || "Card", gib: Number(x[2]) } : { name: t }; });
      const got = await attempt(e.submitter, () => api("/api/machines", body));
      if (got) { editing = null; toast(got.now.ok ? `Connected to ${got.name}` : `Saved, but it isn’t answering: ${got.now.error}`, !got.now.ok); draw(true); }
    };
    const models = m && m.now.ok ? m.now.models : [];
    return el("form", { class: "form", on: { submit: send } }, el("h2", null, m ? `Edit ${m.name}` : "Add a machine"), known,
      el("div", { class: "grid2" }, field("name", "Name", "What you call it.", { required: true }), field("url", "Model server’s address", "As that machine itself sees it: Basalt is usually http://127.0.0.1:8080. Any server with OpenAI’s chat API works.", { required: true, placeholder: "http://127.0.0.1:8080" }),
        field("ssh", "Reached over SSH as", "Leave empty when the server is on this computer or open on your network. Otherwise a host you can already ssh to without a password.", { placeholder: "user@host" }), field("key", "Server’s key", m && m.has_key ? "One is saved. Type to replace it." : "If it asks for one. Kept on this computer only.", { type: "password", value: "", autocomplete: "new-password" }),
        field("key_path", "Or read the key from a file", "Its path on that machine, read over SSH if it’s used. It’s read each time and never saved.", { placeholder: "/path/to/api-key" })),
      el("label", { class: "tick" }, may, el("span", null, el("b", null, "The lab may load and unload models here"), el("small", null, "Leave this off for a machine other things depend on. With it on, the model that was loaded is loaded again after a test."))),
      models.length ? el("fieldset", { class: "field" }, el("legend", null, "Which file is each model?"), el("small", null, "Servers don’t say. It’s how the lab tells one build from another in Fit and Results."), el("div", { class: "grid2" }, models.map((x) => { files[x.name] = el("input", { id: `p-${x.name}`, list: "known", value: x.file || "", autocomplete: "off", spellcheck: "false" }); return el("div", { class: "field" }, el("label", { for: `p-${x.name}` }, x.name), files[x.name]); }))) : null,
      el("details", null, el("summary", null, "More"), el("div", { class: "grid2" }, field("config_path", "Basalt’s config file", "Says which file each model is, so you don’t have to.", { placeholder: "/path/to/basalt_config.json" }), field("models_path", "Folder of model files", "To lay them out in Fit.", { placeholder: "/path/to/models" }),
        el("div", { class: "field" }, el("label", { for: "f-cards" }, "Its cards"), card, el("small", null, "Only if the lab can’t see them: name and GB, with commas between.")))),
      el("div", { class: "keys" }, el("button", { class: "key go" }, m ? "Save" : "Add machine"), key("Cancel", () => { editing = null; draw(true); }), m ? key("Remove", async (e) => { if (!await ask(`Remove ${m.name}? Its results stay.`, "Remove machine")) return; if (await attempt(e.target, () => api(`/api/machines/${m.id}`, undefined, "DELETE"), "Removed")) { editing = null; draw(true); } }, { style: { "margin-left": "auto" } }) : null));
  }
  function draw(force) {
    if (!root || (editing && !force)) return;  // never redrawn under someone typing
    const shape = JSON.stringify([state.machines, state.busy]);
    if (!force && (shape === drawn || !getSelection().isCollapsed)) return;
    drawn = shape;
    const m = state.machines.find((x) => x.id === editing);
    if (editing) { root.replaceChildren(form(m)); if (force) root.querySelector("input").focus(); return; }
    const add = key("Add a machine", () => { editing = "new"; draw(true); }, { class: `key ${state.machines.length ? "dark" : "go large"}` });
    root.replaceChildren(...(state.machines.length ? [el("div", { class: "machines" }, state.machines.map(machine)), el("div", null, add)]
      : [el("p", { class: "answer" }, "Add the machine your models run on: this one, or another you can reach over SSH. To look around first with pretend machines, stop the lab and run gpulab demo."), el("div", null, add)]));
  }
  return {
    id: "machines", name: "Machines", fault: (s) => s.machines.some((m) => m.now.ok === false),
    tells(s) {
      const off = s.machines.filter((m) => m.now.ok === false).map((m) => m.name), has = s.machines.flatMap((m) => (m.now.models || []).filter((x) => x.state === "loaded").map((x) => x.name));
      return !s.machines.length ? "None added yet" : off.length ? `${list(off)} ${off.length === 1 ? "isn’t" : "aren’t"} answering` : has.length ? `${list(has)} loaded` : `${many(s.machines.length, "machine")} answering`;
    },
    open(node) { root = node; draw(true); }, update() { draw(); },
  };
})();

// ---------- the frame ----------
const LAYERS = [Machines, Fit, Standardize, Benchmarks, Custom, SydeBy, Results], SHADES = ["#D9DCDC", "#CED2D2", "#C3C7C8", "#B8BDBE", "#ADB3B4", "#A3A9AA", "#999FA1"], LEAN = [[0, 0], [0, 7], [8, 0], [0, 6], [5, 0], [0, 8], [6, 0]], parts = {};
lab.show = (id) => show(id);
lab.compare = (ids) => { Results.show(ids); show("results"); };
lab.match = (prompt) => { SydeBy.add(prompt); show("sydeby"); };
function build() {
  document.getElementById("lab").replaceChildren(...LAYERS.map((layer, i) => {
    const tells = el("span", { class: "tells" }), head = el("button", { type: "button", class: "head", "aria-expanded": "false", "aria-controls": `in-${layer.id}`, on: { click: () => show(layer.id) } }, el("span", { class: "big" }, layer.name), tells), inner = el("div", { class: "inner", id: `in-${layer.id}` });
    const box = el("section", { class: "layer", style: { "--shade": SHADES[i], "--l": `${LEAN[i][0]}px`, "--r": `${LEAN[i][1]}px` } }, el("h2", null, head), el("div", { class: "fold" }, el("div", null, inner)));
    parts[layer.id] = { layer, box, head, tells, inner };
    return box;
  }));
}
function show(id) {
  if (parts[open] && open !== id && parts[open].layer.shut) parts[open].layer.shut();
  open = parts[id] ? id : LAYERS[0].id; history.replaceState(null, "", `#${open}`);
  for (const p of Object.values(parts)) { const on = p.layer.id === open; p.box.classList.toggle("open", on); p.head.setAttribute("aria-expanded", String(on)); if (on) p.layer.open(p.inner, state); }
  tell();
}
function tell() { for (const p of Object.values(parts)) { const said = lost ? "The lab isn’t answering" : p.layer.tells(state); if (p.tells.textContent !== said) p.tells.textContent = said; p.box.classList.toggle("fault", lost || !!(p.layer.fault && p.layer.fault(state))); } }

function heard(next) {
  const was = state; state = lab.state = next; lost = false;
  if (!was) { build(); Results.refresh().then(tell); show(parts[open] ? open : state.machines.length ? "standardize" : "machines"); }
  else { for (const p of Object.values(parts)) if (p.layer.id === open) p.layer.update(state); if (was.busy && !state.busy) Results.refresh().then(tell); }
  tell();
}
function listen() {
  const feed = new EventSource("/api/events");
  feed.onmessage = (e) => heard(JSON.parse(e.data));
  feed.onerror = () => { lost = true; if (state) tell(); if (feed.readyState === EventSource.CLOSED) setTimeout(listen, 3000); };
}
function signIn(why) {
  const token = el("input", { id: "token", type: "password", autocomplete: "current-password" });
  document.getElementById("lab").replaceChildren(el("section", { class: "layer open", style: { "--l": "0px", "--r": "0px" } }, el("form", { class: "inner", on: { submit: async (e) => { e.preventDefault(); const r = await fetch("/api/signin", { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token.value}` }, body: "{}" }); if (r.ok) begin(); else toast("That isn’t this lab’s token", true); } } },
    el("div", { class: "field" }, el("label", { for: "token" }, why || "This lab needs its token"), token), el("div", null, el("button", { class: "key go" }, "Open the lab")))));
  token.focus();
}
async function begin() {
  try { heard(await api("/api/state")); listen(); }
  catch (error) { if (error instanceof NeedsToken) signIn(error.message); else { toast(error.message, true); setTimeout(begin, 3000); } }
}
begin();
