// SydeBy: two models, one ladder of prompts, side by side. The match itself is drawn by replay.js.
import { api, area, ask, attempt, choices, el, fill, jagged, key, many, readFile, toast, when } from "/web/ui.js";
import { checksEditor, lab, mine, modelList, models, progress, PLACES, room, shapeOf, stopKey, tellJob, thinking, variety, voicePicker } from "/web/parts.js";
import { bout, checkList } from "/web/replay.js";

const sides = [null, null], options = { blind: true, thinking: "off", temperature: 0, room: 1500, voice: null };
let root, ladders = null, ladder = null, matches = [], editing = null, view = null, shape = "", start, halves, note, shelf, voiceBox;

const empty = () => ({ name: "", role: "", task: "", source: "", shape: "", checks: [] });
const copy = (one) => ({ name: one.name, about: one.about || "", rungs: structuredClone(one.rungs) });
const every = () => (ladders ? [...ladders.built, ...ladders.saved, ...ladders.voices] : []);

// ---------- setting one up ----------
function fair() {  // how the two will be asked, before anything's loaded
  const all = models(), [a, b] = sides.map((id) => all.find((r) => r.id === id));
  if (!a || !b) return "Pick one on each side.";
  if (a.id === b.id) return "Pick two different ones.";
  if (a.m !== b.m) return "They’re on two machines, so both are asked at the same moment. Two different cards aren’t an even race: judge the answers, not the speed.";
  if (a.x.gpus && b.x.gpus) return a.x.gpus.some((g) => b.x.gpus.includes(g)) ? `Both are set to card ${a.x.gpus.find((g) => b.x.gpus.includes(g)) + 1}, so they’ll take turns. Set one of them to another card on the server to have them answer together.` : "Each has a card of its own, so both are asked at the same moment if the server may keep two models loaded.";
  return "They’re on one machine: both are asked at the same moment if it can keep both loaded, and take turns if it can’t.";
}
function ready() {
  const all = models(), good = sides.every((id) => all.some((r) => r.id === id && r.ok)) && sides[0] !== sides[1];
  start.disabled = lab.state.busy || !good || !ladder || !!editing; start.textContent = lab.state.busy ? "Something is running" : editing ? "Finish the ladder first" : ladder ? `Start, ${many(ladder.rungs.length, "prompt")}` : "Pick a ladder"; note.textContent = fair();
}
function drawHalves() {
  const half = (i) => el("div", { class: "pane stack" }, el("h3", null, i ? "Second model" : "First model"), modelList((r) => el("input", { type: "radio", name: `side-${i}`, checked: sides[i] === r.id, disabled: !r.ok, on: { change: () => { sides[i] = r.id; ready(); } } })));
  fill(halves, half(0), el("div", { class: "crack" }, jagged()), half(1));
}
async function load() {
  const got = await attempt(null, () => Promise.all([api("/api/ladders"), api("/api/sydeby")])); if (!got) return;
  [ladders, { matches }] = got; if (!ladder) ladder = ladders.built[0]; else ladder = every().find((l) => l.id === ladder.id) || ladder; drawShelf(); drawMatches(); ready();
}
function use(one) { ladder = one; if (one.voice != null && options.voice !== one.voice) { options.voice = one.voice; drawVoice(); } drawShelf(); ready(); }
function drawVoice() { fill(voiceBox, voicePicker(options.voice, (v) => { options.voice = v ? v.id : null; getAgain(); }, "Themselves")); }
async function getAgain() { ladders = await attempt(null, () => api("/api/ladders")) || ladders; drawShelf(); }
function drawShelf() {
  if (!ladders) return; if (editing) { editor(); return; }
  const group = (title, all) => (all.length ? el("div", { class: "field" }, el("span", null, title), el("div", { class: "keys", role: "group", "aria-label": title }, all.map((l) => key(l.name, () => use(l), { "aria-pressed": String(ladder && ladder.id === l.id) })))) : null), own = ladder && typeof ladder.id === "number";
  fill(shelf, group("The lab’s", ladders.built), group("Yours", ladders.saved), group("From a voice", ladders.voices), ladder && ladder.about ? el("p", null, ladder.about) : null,
    ladder ? el("ol", { class: "rungs" }, ladder.rungs.map((r) => el("li", null, el("details", null, el("summary", null, r.name), el("div", { class: "stack tight" }, el("p", { class: "wrap" }, r.task), r.source ? el("pre", null, r.source) : null, r.shape ? el("p", { class: "wrap" }, r.shape) : null, r.checks.length ? checkList(r.checks) : null))))) : null,
    el("div", { class: "keys" }, ladder ? key(own ? "Change it" : "Make it yours", () => { editing = { ...copy(ladder), id: own ? ladder.id : null }; if (!own) editing.name = `${ladder.name}, mine`; drawShelf(); ready(); }) : null, key("New ladder", () => { editing = { id: null, name: "", about: "", rungs: [empty()] }; drawShelf(); ready(); }), key("Bring one in", () => readFile(".json,application/json", async (raw) => { const got = await api("/api/ladders", { ...raw, id: null }); toast("Brought in"); ladder = { id: got.id }; await load(); })),
      ladder && !String(ladder.id).startsWith("voice") ? key("Save to a file", () => { location.href = `/api/ladders/${ladder.id}/file`; }) : null, own ? key("Delete", async (e) => { if (await ask(`Delete “${ladder.name}”? Its matches stay.`, "Delete ladder")) { await attempt(e.target, () => api(`/api/ladders/${ladder.id}`, undefined, "DELETE"), "Deleted"); ladder = null; load(); } }) : null));
}
function editor() {
  const rows = el("ol", { class: "rungs edit" }), name = el("input", { id: "l-name", value: editing.name, maxlength: "120", on: { input: () => { editing.name = name.value; } } });
  let open = 0;
  const paint = () => fill(rows, editing.rungs.map((r, i) => {
    const move = (by) => () => { const [x] = editing.rungs.splice(i, 1); editing.rungs.splice(i + by, 0, x); open = i + by; paint(); }, title = el("summary", null, r.name || r.task.slice(0, 60) || "A new prompt");
    return el("li", null, el("details", { open: i === open, on: { toggle: (e) => { if (e.target.open) open = i; } } }, title, el("div", { class: "stack" }, area("The task", r.task, (v) => { r.task = v; title.textContent = r.name || v.slice(0, 60) || "A new prompt"; }, null, { rows: 3 }), el("div", { class: "field" }, el("label", { for: `r-${i}` }, "Short name"), el("input", { id: `r-${i}`, value: r.name, maxlength: "120", on: { input: (e) => { r.name = e.target.value; title.textContent = r.name || r.task.slice(0, 60); } } })), area("Text to work from", r.source, (v) => { r.source = v; }, null, { rows: 2 }), area("How it should answer", r.shape, (v) => { r.shape = v; }, null, { rows: 1 }),
      el("div", { class: "field" }, el("span", null, "What a good answer must have"), checksEditor(r.checks, () => {})), el("div", { class: "keys" }, key("Earlier", move(-1), { disabled: i === 0 }), key("Later", move(1), { disabled: i === editing.rungs.length - 1 }), key("Remove this prompt", () => { editing.rungs.splice(i, 1); open = Math.max(0, i - 1); paint(); }, { disabled: editing.rungs.length < 2 })))));
  }), editing.rungs.length < ladders.most ? el("li", { class: "plain" }, key("Add a harder one", () => { editing.rungs.push(empty()); open = editing.rungs.length - 1; paint(); rows.querySelectorAll("details")[open].querySelector("textarea").focus(); })) : null);
  paint();
  fill(shelf, el("div", { class: "field" }, el("label", { for: "l-name" }, "The ladder’s name"), name, el("small", null, "Six to ten prompts, easiest first, show where two models part. The hard end is where they differ.")), rows,
    el("div", { class: "keys" }, key("Keep this ladder", async (e) => { const got = await attempt(e.target, () => api("/api/ladders", { ...editing, name: editing.name || "My ladder" }), "Kept"); if (got) { ladder = { id: got.id }; editing = null; load(); } }, { class: "key go" }), key("Cancel", () => { editing = null; if (ladder && !ladder.rungs) ladder = null; drawShelf(); ready(); })));
}
let list;
function drawMatches() {
  const how = (m) => (!m.revealed ? `Blind, ${m.voted} of ${m.answered} judged` : m.tally.voted ? `${m.sides[0].model} ${m.tally.votes[0]}, ${m.sides[1].model} ${m.tally.votes[1]}${m.tally.called == null ? ": too close to call" : ""}` : "Not judged");
  const row = (m) => el("tr", null, el("th", { scope: "row", class: "wrap" }, `${m.sides[0].model} and ${m.sides[1].model} `, m.simulated ? el("span", { class: "tag" }, "Simulated") : null, el("small", null, [m.ladder, m.voice && `as ${m.voice}`, m.status === "done" ? "" : m.status].filter(Boolean).join(", "))),
    el("td", null, how(m)), el("td", null, when(m.at)), el("td", null, el("div", { class: "keys" }, key(m.revealed || m.status === "running" ? "Open" : "Judge", () => show(m.id), { class: m.revealed ? "key" : "key go" }), key("Delete", (e) => drop(e, m), { disabled: m.status === "running" }))));
  const drop = async (e, m) => { if (await ask("Delete this match? Its answers and votes go with it.", "Delete match")) { await attempt(e.target, () => api(`/api/sydeby/${m.id}`, undefined, "DELETE"), "Deleted"); load(); } };
  fill(list, matches.length ? [el("h2", null, "Matches"), el("div", { class: "scroll" }, el("table", null, el("tbody", null, matches.map(row))))] : null);
}
function home() {
  leave(); shape = shapeOf(); halves = el("div", { class: "two" }); note = el("p", { class: "soft" }); shelf = el("div", { class: "stack" }); voiceBox = el("div"); list = el("section", { class: "stack" });
  start = key("Start", async () => { const all = models(), pair = sides.map((id) => all.find((r) => r.id === id)), job = await attempt(start, () => api("/api/sydeby/start", { sides: pair.map((r) => ({ machine: r.m.id, model: r.x.name })), ladder: copy(ladder), options })); if (job) show(job.match); else ready(); }, { class: "key go large" });
  const other = lab.state.busy && !mine("match") ? PLACES[lab.state.job.kind] : null;
  fill(root, other ? el("section", { class: "live" }, el("div", { class: "split" }, el("p", null, `${other[1]} is using the lab. One thing runs at a time.`), key(`Go to ${other[1]}`, () => lab.show(other[0]), { class: "key go" }))) : mine("match") && lab.state.busy ? el("section", { class: "live" }, el("div", { class: "split" }, el("p", null, "A match is on."), key("Watch it", () => show(lab.state.job.match), { class: "key go" }))) : null,
    el("p", { class: "answer" }, "Two models get the same prompts, one step harder each time. Judge them blind and the names stay covered until you’ve picked."), el("div", { class: "stack tight" }, halves, note),
    el("div", { class: "setup" }, el("div", null, el("h2", null, "The ladder"), shelf), el("div", null, choices("Names", [["Covered until I’ve judged", true], ["Showing, live", false]], options.blind, (v) => { options.blind = v; }), el("div", { class: "field" }, el("span", null, "Answering as"), voiceBox), thinking(options), variety(options), room(options), el("div", null, start))), list);
  drawHalves(); drawVoice(); ready(); load();
}

// ---------- one match ----------
function leave() { if (view) { view.bout.end(); view = null; } }
async function show(id) {
  leave(); const match = await attempt(null, () => api(`/api/sydeby/${id}`)); if (!match) return;
  const bar = el("section", { class: "live" }), box = el("div"), post = (what, body) => attempt(null, () => api(`/api/sydeby/${id}/${what}`, body || {}));
  const again = (m) => [m.revealed && m.status !== "running" ? key("Save it as a page", () => { location.href = `/api/sydeby/${id}/page`; }) : null];
  fill(root, el("div", { class: "keys" }, key("All matches", home)), bar, box);
  view = { id, match, bar, seen: -1, bout: bout(box, match, { vote: (rung, pick) => post("vote", { rung, pick }), more: again, reveal: async (done, all) => (done < all && !await ask(`${many(all - done, "prompt")} aren’t judged yet, and votes close once the names are out. Show who’s who anyway?`, "Show names") ? null : post("reveal")) }) };
  watch(); root.scrollIntoView({ block: "start" });
}
async function watch() {
  const now = view, job = lab.state.busy && mine("match") && lab.state.job.match === now.id ? lab.state.job : null;
  now.bar.hidden = !job && !(mine("match") && lab.state.job.match === now.id && lab.state.job.problem);
  if (job) fill(now.bar, el("div", { class: "split" }, el("p", null, job.note || "Starting"), stopKey()), progress(job)); else if (!now.bar.hidden) fill(now.bar, el("p", { class: "fault-note" }, lab.state.job.problem));
  const mark = job ? job.done : -2; if (mark === now.seen) { if (job) now.bout.beat(job); return; }
  now.seen = mark; const match = await attempt(null, () => api(`/api/sydeby/${now.id}`)); if (match && view === now) now.bout.set(match, job);
  if (!job) { const got = await api("/api/sydeby").catch(() => null); if (got) matches = got.matches; }
}
export const SydeBy = {
  id: "sydeby", name: "SydeBy", tells: () => tellJob("match", matches.length ? `${many(matches.length, "match", "matches")} kept` : "Two models, side by side"),
  open(node) { root = node; const job = lab.state.busy && mine("match"); if (job) show(job.match); else home(); },
  update() { if (!root) return; if (view) { watch(); return; } const next = shapeOf(); if (next !== shape) { shape = next; drawHalves(); } ready(); },
  shut() { leave(); },
  add(prompt) { if (prompt.voice != null) options.voice = prompt.voice; editing = { ...(ladder && typeof ladder.id === "number" ? { ...copy(ladder), id: ladder.id } : { id: null, name: "", about: "", rungs: [] }) }; editing.rungs.push({ ...empty(), ...Object.fromEntries(["name", "role", "task", "source", "shape", "checks"].map((k) => [k, structuredClone(prompt[k])])) }); },
};
