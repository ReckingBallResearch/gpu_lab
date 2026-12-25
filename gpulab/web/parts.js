// What Standardize, Benchmarks, Custom and SydeBy share: picking models, the settings, the job under way, checks and voices.
import { api, attempt, choices, el, fill, key, readFile, toast } from "/web/ui.js";
import { CHECKS } from "/web/replay.js";

export const lab = { state: null, show() {}, compare() {}, match() {} };
const chosen = new Set();

export const models = () => lab.state.machines.flatMap((m) => (m.now.models || []).map((x) => ({ m, x, id: `${m.id}/${x.name}`, ok: !!m.now.ok && x.state !== "failed" && (m.may_load || x.state === "loaded" || x.state == null) })));
const entries = () => models().filter((r) => r.ok && chosen.has(r.id)).map((r) => ({ machine: r.m.id, model: r.x.name }));
export const shapeOf = () => JSON.stringify(lab.state.machines.map((m) => [m.id, m.name, m.now.ok, m.may_load, (m.now.models || []).map((x) => [x.name, x.state, x.file, x.gpus])]));
const stateWords = (r) => (r.x.state === "loaded" ? "Loaded" : r.ok ? "Will be loaded" : r.m.now.ok ? "Not loaded" : "");
const buildOf = (r) => (r.x.file && r.x.file !== r.x.name ? r.x.file : r.m.simulated ? "Pretend model" : "");

export function modelList(row) {  // the models by machine, each drawn by `row`
  const all = models();
  return lab.state.machines.length ? lab.state.machines.map((m) => el("fieldset", null, el("legend", null, el("h3", null, m.name)), m.now.ok ? null : el("p", { class: "soft" }, "Not answering"),
    el("ul", { class: "pick" }, all.filter((r) => r.m === m).map((r) => el("li", null, el("label", { class: r.ok ? "" : "off" }, row(r), el("span", { class: "wrap" }, el("b", null, r.x.name), el("small", null, buildOf(r))), el("span", { class: "soft" }, stateWords(r)))))))) : [el("p", { class: "answer" }, "Add a machine first, in Machines.")];
}
export function picker(changed) {  // any number of models; the same ones stay picked from one section to the next
  const node = el("div", { class: "stack" }); let shape = "";
  const paint = () => {
    const ok = models().filter((r) => r.ok).map((r) => r.id); for (const id of [...chosen]) if (!ok.includes(id)) chosen.delete(id);
    const all = (on) => () => { chosen.clear(); if (on) ok.forEach((id) => chosen.add(id)); paint(); changed(); };
    fill(node, modelList((r) => el("input", { type: "checkbox", checked: chosen.has(r.id), disabled: !r.ok, on: { change: (e) => { if (e.target.checked) chosen.add(r.id); else chosen.delete(r.id); changed(); } } })), ok.length > 1 ? el("div", { class: "keys" }, key("Pick all", all(true)), key("Pick none", all(false))) : null);
  };
  return { node, count: () => entries().length, update() { const next = shapeOf(); if (next !== shape) { shape = next; paint(); } }, entries };
}

// ---------- the job under way ----------
export const PLACES = { standard: ["standardize", "Standardize"], benchmarks: ["benchmarks", "Benchmarks"], custom: ["custom", "Custom"], match: ["sydeby", "SydeBy"] };
export const mine = (kind) => (lab.state.job && lab.state.job.kind === kind ? lab.state.job : null);
export const tellJob = (kind, idle) => { const j = mine(kind); return j && lab.state.busy ? `${j.note || "Running"}${j.of ? `, ${Math.round((100 * j.done) / j.of)}%` : ""}` : j && j.state === "failed" ? "Something went wrong" : idle; };
export const stopKey = () => key("Stop", (e) => attempt(e.target, () => api("/api/bench/stop", {}), "Stopped"), { class: "key go" });
export const progress = (job) => el("div", { class: "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(job.of), "aria-valuenow": String(job.done) }, el("i", { style: { width: `${job.of ? (100 * job.done) / job.of : 0}%` } }));
const STATES = { waiting: ["", "waiting"], running: ["busy", ""], done: ["on", "done"], failed: ["bad", "failed"], stopped: ["", "stopped"] };
export function live(kind, after) {
  const node = el("section", { class: "live", "aria-label": "What’s running" }); let drawn = "";
  const paint = () => {
    const { busy, job } = lab.state, next = JSON.stringify([busy, job && { ...job, live: null }]); if (next === drawn) return; drawn = next;
    const own = mine(kind); node.hidden = !(own || busy); if (node.hidden) return;
    if (!own) { const [where, name] = PLACES[job.kind]; fill(node, el("div", { class: "split" }, el("p", null, `${name} is using the lab. One thing runs at a time, so its figures are its own.`), key(`Go to ${name}`, () => lab.show(where), { class: "key go" }))); return; }
    const on = job.entries.find((e) => e.state === "running"), runs = job.entries.filter((e) => e.run).map((e) => e.run);
    const title = busy ? (on ? `Testing ${on.model}` : job.note || "Finishing") : { done: job.entries.some((e) => e.state === "failed") ? "Finished, with something wrong" : "Finished", stopped: "Stopped", failed: "The lab itself went wrong" }[job.state] || "";
    fill(node, el("div", { class: "split" }, el("h2", null, title), busy ? stopKey() : runs.length ? key(after || (runs.length > 1 ? "Compare them" : "See the result"), () => lab.compare(runs), { class: "key go" }) : null),
      busy ? [el("p", null, job.note), progress(job), job.entries.length > 1 && on ? el("p", null, `Model ${job.entries.indexOf(on) + 1} of ${job.entries.length}`) : null] : null,
      el("ul", null, job.entries.map((e) => el("li", null, el("i", { class: `lamp ${STATES[e.state][0]}` }), el("span", { class: "wrap" }, el("b", null, e.model), ` on ${e.where}${STATES[e.state][1] ? `, ${STATES[e.state][1]}` : ""}${e.problem ? `: ${e.problem}` : ""}`)))), job.problem ? el("p", { class: "fault-note" }, job.problem) : null);
  };
  return { node, update: paint };
}
export async function begin(button, root, body) { if (await attempt(button, () => api("/api/bench/start", body))) root.scrollIntoView({ block: "start", behavior: "smooth" }); }
export const startWords = (n, one, more) => (lab.state.busy ? "Something is running" : n > 1 ? more.replace("#", n) : one);

// ---------- settings ----------
export const thinking = (o) => choices("Thinking", [["Off", "off"], ["Low", "low"], ["High", "high"], ["As it comes", "as it comes"]], o.thinking, (v) => { o.thinking = v; });
export const room = (o) => choices("Room to answer, in tokens", [["500", 500], ["1,500", 1500], ["4,000", 4000], ["16,000", 16000]], o.room, (v) => { o.room = v; });
export const variety = (o) => choices("Wording", [["The same every time", 0], ["Some variety", 0.7]], o.temperature, (v) => { o.temperature = v; });

// ---------- what a good answer must have ----------
export function checksEditor(list, changed) {
  const node = el("div", { class: "stack tight" }), PLAIN = ["alone"], COUNT = ["least", "most", "sentences"];
  const HINT = { any: "One or more, with commas between", json: "Keys, with commas between. Leave empty for any JSON", calls: "Tools’ names, with commas between", letter: "A", number: "42", least: "100", most: "100", sentences: "3" };
  const paint = (focus) => {
    fill(node, list.map((c, i) => {
      const value = el("input", { value: String(c.value ?? ""), placeholder: HINT[c.kind] || "", "aria-label": `${CHECKS[c.kind]}: what`, inputmode: COUNT.includes(c.kind) ? "numeric" : null, hidden: PLAIN.includes(c.kind), on: { input: () => { c.value = value.value; changed(); } } });
      return el("div", { class: "check" }, el("select", { "aria-label": "Kind of check", on: { change: (e) => { c.kind = e.target.value; paint(i); changed(); } } }, Object.entries(CHECKS).map(([k, t]) => el("option", { value: k, selected: k === c.kind }, t))), value, key("Remove", () => { list.splice(i, 1); paint(); changed(); }));
    }), el("div", null, key("Add a check", () => { list.push({ kind: "has", value: "" }); paint(list.length - 1); changed(); }, { disabled: list.length >= 12 })));
    if (focus != null) node.querySelectorAll(".check input")[focus].focus();
  };
  paint(); return node;
}

// ---------- voices: an assistant's own instructions, to be answered as ----------
let voices = null;
export async function getVoices(afresh) { if (!voices || afresh) voices = (await api("/api/voices")).voices; return voices; }
export function voicePicker(now, set, none = "Nobody in particular") {
  const node = el("div", { class: "stack tight" });
  const paint = async (afresh) => {
    const all = await attempt(null, () => getVoices(afresh)) || [], one = all.find((v) => v.id === now); if (now != null && !one) { now = null; set(null); }
    const bring = () => readFile(".json,application/json", async (raw) => { const got = await api("/api/voices", raw); toast(got.replaced ? `${got.name} is up to date` : `${got.name} is here`); now = got.id; set(got); paint(true); });
    fill(node, el("div", { class: "keys", role: "group", "aria-label": "Answering as" }, key(none, () => { now = null; set(null); paint(); }, { "aria-pressed": String(now == null) }), all.map((v) => key(v.name, () => { now = v.id; set(v); paint(); }, { "aria-pressed": String(v.id === now) })), key("Bring in a voice", bring)),
      one ? el("div", { class: "split" }, el("small", { class: "soft" }, `${one.name}’s own instructions (${one.words} words)${one.tools ? ` and ${one.tools} tools. Its tools aren’t run: a model that calls one gets a stand-in result` : ""}. They stay on this computer.`), key("Forget this voice", async (e) => { await attempt(e.target, () => api(`/api/voices/${one.id}`, undefined, "DELETE"), `Forgot ${one.name}`); now = null; set(null); paint(true); })) : el("small", { class: "soft" }, "A voice is an assistant’s instructions in a file, to hear how each model would play it."));
  };
  paint(); return node;
}
