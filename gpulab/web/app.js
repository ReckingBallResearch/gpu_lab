// The page's frame: four layers, one open at a time, and the lab's state as it changes.
import { api, ask, attempt, el, fill, gb, key, list, many, NeedsToken, toast, tokens } from "/web/ui.js";
import { Fit } from "/web/fit.js";
import { Results } from "/web/results.js";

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
      body.cards = card.value.split(",").map((t) => t.trim()).filter(Boolean).map((t) => { const x = /^(.*?)\s*(\d+(?:\.\d+)?)\s*(?:GB)?$/i.exec(t); return x ? { name: x[1] || "Card", gib: Number(x[2]) } : { name: t }; });
      const got = await attempt(e.submitter, () => api("/api/machines", body));
      if (got) { editing = null; toast(got.now.ok ? `Connected to ${got.name}` : `Saved, but it isn’t answering: ${got.now.error}`, !got.now.ok); draw(true); }
    };
    const models = m && m.now.ok ? m.now.models : [];
    return el("form", { class: "form", on: { submit: send } }, el("h2", null, m ? `Edit ${m.name}` : "Add a machine"), known,
      el("div", { class: "grid2" }, field("name", "Name", "What you call it.", { required: true }), field("url", "Model server’s address", "As that machine itself sees it: Basalt is usually http://127.0.0.1:8080. Any server with OpenAI’s chat API works.", { required: true, placeholder: "http://127.0.0.1:8080" }),
        field("ssh", "Reached over SSH as", "Leave empty when the server is on this computer or open on your network. Otherwise a host you can already ssh to without a password.", { placeholder: "user@host" }), field("key", "Server’s key", m && m.has_key ? "One is saved. Type to replace it." : "If it asks for one. Kept on this computer only.", { type: "password", value: "", autocomplete: "new-password" })),
      el("label", { class: "tick" }, may, el("span", null, el("b", null, "The lab may load and unload models here"), el("small", null, "Leave this off for a machine other things depend on. With it on, the model that was loaded is loaded again after a test."))),
      models.length ? el("fieldset", { class: "field" }, el("legend", null, "Which file is each model?"), el("small", null, "Servers don’t say. It’s how the lab tells one build from another in Fit and Results."), el("div", { class: "grid2" }, models.map((x) => { files[x.name] = el("input", { id: `p-${x.name}`, list: "known", value: x.file || "", autocomplete: "off", spellcheck: "false" }); return el("div", { class: "field" }, el("label", { for: `p-${x.name}` }, x.name), files[x.name]); }))) : null,
      el("details", null, el("summary", null, "More"), el("div", { class: "grid2" }, field("key_path", "Read the key from a file", "On that machine, over SSH if it’s used. It’s read each time and never saved.", { placeholder: "/path/to/api-key" }), field("config_path", "Basalt’s config file", "Says which file each model is, so you don’t have to.", { placeholder: "/path/to/basalt_config.json" }), field("models_path", "Folder of model files", "To lay them out in Fit.", { placeholder: "/path/to/models" }),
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

// ---------- Tests ----------
const Tests = (() => {
  let root, live, start, drawn = "", models = null, shape = "";
  const chosen = new Set(), tests = new Set(["speed", "exam", "drift"]), options = { thinking: "off", size: "standard", reps: 3, sizes: null };
  const at = (m, x) => `${m.id}/${x.name}`;
  const ladders = [["Up to 8K", [2048, 8192]], ["Up to 32K", [2048, 8192, 32768]], ["Up to 128K", [2048, 8192, 32768, 131072]], ["Up to 512K", [2048, 8192, 32768, 131072, 524288]]];
  options.sizes = ladders[1][1];

  function choices(name, all, now, set) { const box = el("div", { class: "keys", role: "group", "aria-label": name }); const paint = () => box.replaceChildren(...all.map(([t, v]) => key(t, () => { set(v); now = v; paint(); }, { "aria-pressed": String(now === v) }))); paint(); return el("div", { class: "field" }, el("span", null, name), box); }
  function drawModels() {
    const next = JSON.stringify(state.machines.map((m) => [m.id, m.name, m.now.ok, m.may_load, (m.now.models || []).map((x) => [x.name, x.state, x.file])]));
    if (next === shape) return; shape = next;
    const can = (m, x) => m.now.ok && x.state !== "failed" && (m.may_load || x.state === "loaded" || x.state == null), all = [];
    const groups = state.machines.map((m) => el("fieldset", null, el("legend", null, el("h3", null, m.name)), m.now.ok ? null : el("p", { class: "soft" }, "Not answering"),
      el("ul", { class: "pick", style: { "margin-top": "8px" } }, (m.now.models || []).map((x) => {
        const id = at(m, x), ok = can(m, x); if (ok) all.push(id); else chosen.delete(id);
        return el("li", null, el("label", { class: ok ? "" : "off" }, el("input", { type: "checkbox", checked: chosen.has(id), disabled: !ok, on: { change: (e) => { if (e.target.checked) chosen.add(id); else chosen.delete(id); ready(); } } }),
          el("span", { class: "wrap" }, el("b", null, x.name), el("small", null, x.file && x.file !== x.name ? x.file : m.simulated ? "Pretend model" : "")), el("span", { class: "soft" }, x.state === "loaded" ? "Loaded" : ok ? "Will be loaded" : m.now.ok ? "Not loaded" : "")));
      }))));
    models.replaceChildren(...(groups.length ? groups : [el("p", { class: "answer" }, "Add a machine first, in Machines.")]), all.length > 1 ? el("div", { class: "keys" }, key("Pick all", () => { all.forEach((id) => chosen.add(id)); shape = ""; drawModels(); ready(); }), key("Pick none", () => { chosen.clear(); shape = ""; drawModels(); ready(); })) : "");
  }
  function ready() { if (!start) return; start.disabled = state.busy || !chosen.size || !tests.size; start.textContent = state.busy ? "Tests are running" : chosen.size > 1 ? `Test ${chosen.size} models` : "Start testing"; }
  async function go() {
    const entries = state.machines.flatMap((m) => (m.now.models || []).filter((x) => chosen.has(at(m, x))).map((x) => ({ machine: m.id, model: x.name })));
    if (await attempt(start, () => api("/api/bench/start", { entries, tests: [...tests], options }))) root.scrollIntoView({ block: "start", behavior: "smooth" });
    ready();
  }
  function drawLive() {
    const job = state.job, next = JSON.stringify([job, state.busy]);
    if (next === drawn) return; drawn = next;
    live.hidden = !job; if (!job) return;
    const on = job.entries.filter((e) => e.state === "running")[0], done = job.entries.filter((e) => e.run).map((e) => e.run), i = job.entries.indexOf(on);
    const title = state.busy ? (on ? `Testing ${on.model}` : job.note || "Finishing") : { done: job.entries.some((e) => e.state === "failed") ? "Finished, with something wrong" : "Finished", stopped: "Stopped", failed: "The lab itself went wrong" }[job.state] || "";
    const states = { waiting: ["", "waiting"], running: ["busy", ""], done: ["on", "done"], failed: ["bad", "failed"], stopped: ["", "stopped"] };
    fill(live, el("div", { class: "split" }, el("h2", null, title), state.busy ? key("Stop", (e) => attempt(e.target, () => api("/api/bench/stop", {}), "Stopped"), { class: "key go" }) : done.length ? key(done.length > 1 ? "Compare them" : "See the result", () => { Results.show(done); show("results"); }, { class: "key go" }) : null),
      state.busy ? [el("p", null, job.note), el("div", { class: "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(job.of), "aria-valuenow": String(job.done) }, el("i", { style: { width: `${job.of ? (100 * job.done) / job.of : 0}%` } })), job.entries.length > 1 && on ? el("p", null, `Model ${i + 1} of ${job.entries.length}`) : null] : null,
      el("ul", null, job.entries.map((e) => el("li", null, el("i", { class: `lamp ${states[e.state][0]}` }), el("span", { class: "wrap" }, el("b", null, e.model), ` on ${e.where}${states[e.state][1] ? `, ${states[e.state][1]}` : ""}${e.problem ? `: ${e.problem}` : ""}`)))), job.problem ? el("p", { class: "fault-note", style: { color: "var(--ink)" } }, job.problem) : null);
  }
  function build() {
    shape = drawn = ""; live = el("section", { class: "live", "aria-label": "The tests under way" }); models = el("div", { style: { display: "grid", gap: "26px" } }); start = key("Start testing", go, { class: "key go large" });
    const what = el("ul", { class: "pick" }, state.tests.map((t) => el("li", null, el("label", null, el("input", { type: "checkbox", checked: tests.has(t.id), on: { change: (e) => { if (e.target.checked) tests.add(t.id); else tests.delete(t.id); ready(); } } }), el("span", null, el("b", null, t.name), el("small", null, t.what))))));
    root.replaceChildren(live, el("div", { class: "setup" }, el("div", null, el("h2", null, "Models"), models),
      el("div", null, el("div", null, el("h2", { style: { "margin-bottom": "14px" } }, "Tests"), what), choices("Exam", [["60 questions", "quick"], ["150", "standard"], ["360", "long"]], options.size, (v) => { options.size = v; }), choices("Prompts", ladders, options.sizes, (v) => { options.sizes = v; }),
        choices("Thinking", [["Off", "off"], ["Low", "low"], ["High", "high"], ["As it comes", "as it comes"]], options.thinking, (v) => { options.thinking = v; }), choices("Times each is timed", [["1", 1], ["3", 3], ["5", 5]], options.reps, (v) => { options.reps = v; }), el("div", null, start))));
    drawModels(); drawLive(); ready();
  }
  return {
    id: "tests", name: "Test", tells(s) { const j = s.job; return s.busy ? `${j.note || "Running"}${j.of ? `, ${Math.round((100 * j.done) / j.of)}%` : ""}` : j && j.state === "failed" ? "Something went wrong" : "Nothing running"; },
    open(node) { root = node; build(); }, update() { if (!root) return; drawModels(); drawLive(); ready(); },
  };
})();

// ---------- the frame ----------
const LAYERS = [Machines, Fit, Tests, Results], SHADES = ["#D3D6D6", "#C2C6C7", "#B0B5B6", "#9FA5A6"], LEAN = [[0, 0], [0, 7], [8, 0], [0, 6]], parts = {};
function build() {
  document.getElementById("lab").replaceChildren(...LAYERS.map((layer, i) => {
    const tells = el("span", { class: "tells" }), head = el("button", { type: "button", class: "head", "aria-expanded": "false", "aria-controls": `in-${layer.id}`, on: { click: () => show(layer.id) } }, el("span", { class: "big" }, layer.name), tells), inner = el("div", { class: "inner", id: `in-${layer.id}` });
    const box = el("section", { class: "layer", style: { "--shade": SHADES[i], "--l": `${LEAN[i][0]}px`, "--r": `${LEAN[i][1]}px` } }, el("h2", null, head), el("div", { class: "fold" }, el("div", null, inner)));
    parts[layer.id] = { layer, box, head, tells, inner };
    return box;
  }));
}
function show(id) {
  open = parts[id] ? id : LAYERS[0].id; history.replaceState(null, "", `#${open}`);
  for (const p of Object.values(parts)) { const on = p.layer.id === open; p.box.classList.toggle("open", on); p.head.setAttribute("aria-expanded", String(on)); if (on) p.layer.open(p.inner, state); }
  tell();
}
function tell() { for (const p of Object.values(parts)) { const said = lost ? "The lab isn’t answering" : p.layer.tells(state); if (p.tells.textContent !== said) p.tells.textContent = said; p.box.classList.toggle("fault", lost || !!(p.layer.fault && p.layer.fault(state))); } }

function heard(next) {
  const was = state; state = next; lost = false;
  if (!was) { build(); Results.refresh().then(tell); show(parts[open] ? open : state.machines.length ? "tests" : "machines"); }
  else { for (const p of Object.values(parts)) p.layer.update(state); if (was.busy && !state.busy) Results.refresh().then(tell); }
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
