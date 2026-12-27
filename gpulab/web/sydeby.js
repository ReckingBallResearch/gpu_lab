// SydeBy: two models, one ladder of prompts, side by side. The match itself is drawn by replay.js.
import { api, area, ask, attempt, choices, el, fill, jagged, key, list as listed, many, readFile, toast, when } from "/web/ui.js";
import { checksEditor, drop, goBar, howSaid, lab, mine, models, progress, PLACES, room, shapeOf, sidePicker, stopKey, tellJob, thinking, variety, voicePicker } from "/web/parts.js";
import { bout, checkList } from "/web/replay.js";

const sides = [null, null], options = { blind: true, thinking: "off", temperature: 0, room: 1500, voice: null, servers: [] }, PRACTICE = "practice"; let starters = [];
let servers = null, adding = null, tools, asked, prompts, past, roomBox, voiceName = "";
let root, ladders = null, ladder = null, matches = [], editing = null, view = null, shape = "", start, halves, note, shelf, voiceBox;

const empty = () => ({ name: "", role: "", task: "", source: "", shape: "", checks: [] });
const copy = (one) => ({ name: one.name, about: one.about || "", rungs: structuredClone(one.rungs), room: one.room || 0, practice: !!one.practice, starter: one.starter || "" });
const every = () => (ladders ? [...ladders.built, ...ladders.saved, ...ladders.voices] : []);

// ---------- setting one up ----------
const missing = () => (ladder && ladder.starter && servers && !servers.some((s) => s.id === ladder.starter) ? starters.find((s) => s.id === ladder.starter) : null);
function fair() {  // how the two will be asked, before anything's loaded
  const all = models(), [a, b] = sides.map((id) => all.find((r) => r.id === id));
  const lacks = missing(); if (lacks) return `This ladder is built in ${lacks.name}. Add it under Tools first, under Ready to add.`;
  if (ladder && ladder.starter && !options.servers.includes(ladder.starter)) return `This ladder is built in ${servers.find((s) => s.id === ladder.starter).name}: tick it under Tools.`;
  if (!a || !b) return "Pick one on each side.";
  if (a.id === b.id) return "Pick two different ones.";
  const one = (servers || []).find((s) => s.shared && options.servers.includes(s.id)); if (one) return `They’ll take turns, since both work in the same ${one.name}.`;
  if (a.m !== b.m) return "They’re on two machines, so both are asked at the same moment. Two different cards aren’t an even race: judge the answers, not the speed.";
  if (a.x.gpus && b.x.gpus) return a.x.gpus.some((g) => b.x.gpus.includes(g)) ? `Both are set to card ${a.x.gpus.find((g) => b.x.gpus.includes(g)) + 1}, so they’ll take turns. Set one of them to another card on the server to have them answer together.` : "Each has a card of its own, so both are asked at the same moment if the server may keep two models loaded.";
  return "They’re on one machine: both are asked at the same moment if it can keep both loaded, and take turns if it can’t.";
}
function ready() {
  const all = models(), good = sides.every((id) => all.some((r) => r.id === id && r.ok)) && sides[0] !== sides[1];
  start.disabled = lab.state.busy || !good || !ladder || !!editing || (ladder.starter && !options.servers.includes(ladder.starter)); start.textContent = lab.state.busy ? "Something is running" : editing ? "Finish the ladder first" : ladder ? `Start, ${many(ladder.rungs.length, "prompt")}` : "Pick a ladder"; note.textContent = fair();
  prompts.tell(editing ? "Being changed" : ladder ? `${ladder.name}, ${many(ladder.rungs.length, "prompt")}` : "None picked");
  asked.tell([options.blind ? "Blind" : "Names showing", options.voice != null && voiceName ? `as ${voiceName}` : "", howSaid(options)].filter(Boolean).join(", "));
}
function drawHalves() {
  const half = (i) => el("div", { class: "pane" }, sidePicker(i ? "Second model" : "First model", sides[i], (v) => { sides[i] = v || null; drawHalves(); ready(); }));
  fill(halves, half(0), el("div", { class: "crack" }, jagged()), half(1));
}
async function load() {
  const got = await attempt(null, () => Promise.all([api("/api/ladders"), api("/api/sydeby"), api("/api/mcp")])); if (!got) return;
  [ladders, { matches }, { servers, starters }] = got; drawTools(); if (!ladder) ladder = ladders.built[0]; else ladder = every().find((l) => l.id === ladder.id) || ladder; drawShelf(); drawMatches(); ready();
}
function use(one) {
  const was = ladder; ladder = one; if (one.room > options.room) { options.room = one.room; drawRoom(); }
  if (one.practice && !options.servers.includes(PRACTICE)) options.servers.push(PRACTICE); else if (!one.practice && was && was.practice) options.servers = options.servers.filter((s) => s !== PRACTICE);
  const needs = (l) => (l && l.starter && typeof l.id !== "number" && servers && servers.some((s) => s.id === l.starter) ? l.starter : null);  // only the lab’s own ladders tick a server
  if (needs(one) && !options.servers.includes(one.starter)) options.servers.push(one.starter); else if (needs(was) && was.starter !== one.starter) options.servers = options.servers.filter((s) => s !== was.starter);
  drawTools(); if (one.voice != null && options.voice !== one.voice) { options.voice = one.voice; drawVoice(); } drawShelf(); ready(); }
function drawVoice() { fill(voiceBox, voicePicker(options.voice, (v) => { options.voice = v ? v.id : null; voiceName = v ? v.name : ""; getAgain(); }, "Themselves")); }
function drawRoom() { fill(roomBox, room(options, ready)); }
async function getAgain() { ladders = await attempt(null, () => api("/api/ladders")) || ladders; drawShelf(); ready(); }
function drawShelf() {
  if (!ladders) return; if (editing) { editor(); return; }
  const group = (title, all) => (all.length ? el("div", { class: "field" }, el("span", null, title), el("div", { class: "keys", role: "group", "aria-label": title }, all.map((l) => key(l.name, () => use(l), { "aria-pressed": String(ladder && ladder.id === l.id) })))) : null), own = ladder && typeof ladder.id === "number";
  fill(shelf, group("The lab’s", ladders.built), group("Yours", ladders.saved), group("From a voice", ladders.voices), ladder && ladder.about ? el("p", null, ladder.about) : null,
    ladder ? drop("s-rungs", "What it asks", `${ladder.rungs[0].name} to ${ladder.rungs[ladder.rungs.length - 1].name}`, el("ol", { class: "rungs" }, ladder.rungs.map((r) => el("li", null, el("details", null, el("summary", null, r.name), el("div", { class: "stack tight" }, el("p", { class: "wrap" }, r.task), r.source ? el("pre", null, r.source) : null, r.shape ? el("p", { class: "wrap" }, r.shape) : null, r.checks.length ? checkList(r.checks) : null, r.build ? el("p", { class: "soft" }, r.build === "page" ? "Both pages run beside each other, sealed off from your computer." : `${r.fn} is run against ${many(r.tests.length, "test")}, sealed off from your computer.`) : null)))))) : null,
    el("div", { class: "keys" }, ladder ? key(own ? "Change it" : "Make it yours", () => { editing = { ...copy(ladder), id: own ? ladder.id : null }; if (!own) editing.name = `${ladder.name}, mine`; drawShelf(); ready(); }) : null, key("New ladder", () => { editing = { id: null, name: "", about: "", rungs: [empty()] }; drawShelf(); ready(); }), key("Bring one in", () => readFile(".json,application/json", async (raw) => { const got = await api("/api/ladders", { ...raw, id: null }); toast("Brought in"); ladder = { id: got.id }; await load(); })),
      ladder && !String(ladder.id).startsWith("voice") ? key("Save to a file", () => { location.href = `/api/ladders/${ladder.id}/file`; }) : null, own ? key("Delete", async (e) => { if (await ask(`Delete “${ladder.name}”? Its matches stay.`, "Delete ladder")) { await attempt(e.target, () => api(`/api/ladders/${ladder.id}`, undefined, "DELETE"), "Deleted"); ladder = null; load(); } }) : null));
}
function editor() {
  const rows = el("ol", { class: "rungs edit" }), name = el("input", { id: "l-name", value: editing.name, maxlength: "120", on: { input: () => { editing.name = name.value; } } });
  let open = 0;
  const line = (x) => `${x.args.map((v) => JSON.stringify(v)).join(", ")} => ${x.throws ? "throws" : JSON.stringify(x.want)}`;
  const read = (text) => text.split("\n").map((s) => s.trim()).filter(Boolean).map((s, n) => { const at = s.lastIndexOf("=>"); try { if (at < 0) throw 0; const want = s.slice(at + 2).trim(), args = JSON.parse(`[${s.slice(0, at)}]`); return want === "throws" ? { args, throws: true } : { args, want: JSON.parse(want) }; } catch { throw new Error(`Test ${n + 1} should read like: "1h30m" => 5400`); } });
  const kind = (r, i) => { const box = el("div", { class: "stack tight" }), more = () => fill(box, r.build === "js" ? el("div", { class: "grid2" }, el("div", { class: "field" }, el("label", { for: `r-fn-${i}` }, "The function’s name"), el("input", { id: `r-fn-${i}`, value: r.fn || "", autocomplete: "off", spellcheck: "false", placeholder: "parseDuration", on: { input: (e) => { r.fn = e.target.value; } } })), area("Tests, one a line: what it’s given => what it gives back", r.typed ?? (r.tests || []).map(line).join("\n"), (v) => { r.typed = v; }, "In JSON, with commas between. For an error, write => throws", { rows: 4, placeholder: "\"1h30m\" => 5400\n\"\" => throws", spellcheck: "false" })) : r.build === "page" ? el("small", { class: "soft" }, "Ask for one HTML file with everything in it: it can load nothing.") : null); more();
    return el("div", { class: "stack tight" }, choices("The answer is", [["Words", ""], ["A page to run", "page"], ["JavaScript to test", "js"]], r.build || "", (v) => { r.build = v; more(); }), box); };
  const paint = () => fill(rows, editing.rungs.map((r, i) => {
    const move = (by) => () => { const [x] = editing.rungs.splice(i, 1); editing.rungs.splice(i + by, 0, x); open = i + by; paint(); }, title = el("summary", null, r.name || r.task.slice(0, 60) || "A new prompt");
    return el("li", null, el("details", { open: i === open, on: { toggle: (e) => { if (e.target.open) open = i; } } }, title, el("div", { class: "stack" }, area("The task", r.task, (v) => { r.task = v; title.textContent = r.name || v.slice(0, 60) || "A new prompt"; }, null, { rows: 3 }), el("div", { class: "field" }, el("label", { for: `r-${i}` }, "Short name"), el("input", { id: `r-${i}`, value: r.name, maxlength: "120", on: { input: (e) => { r.name = e.target.value; title.textContent = r.name || r.task.slice(0, 60); } } })), area("Text to work from", r.source, (v) => { r.source = v; }, null, { rows: 2 }), area("How it should answer", r.shape, (v) => { r.shape = v; }, null, { rows: 1 }), kind(r, i),
      el("div", { class: "field" }, el("span", null, "What a good answer must have"), checksEditor(r.checks, () => {})), el("div", { class: "keys" }, key("Earlier", move(-1), { disabled: i === 0 }), key("Later", move(1), { disabled: i === editing.rungs.length - 1 }), key("Remove this prompt", () => { editing.rungs.splice(i, 1); open = Math.max(0, i - 1); paint(); }, { disabled: editing.rungs.length < 2 })))));
  }), editing.rungs.length < ladders.most ? el("li", { class: "plain" }, key("Add a harder one", () => { editing.rungs.push(empty()); open = editing.rungs.length - 1; paint(); rows.querySelectorAll("details")[open].querySelector("textarea").focus(); })) : null);
  paint();
  fill(shelf, el("div", { class: "field" }, el("label", { for: "l-name" }, "The ladder’s name"), name, el("small", null, "Six to ten prompts, easiest first, show where two models part. The hard end is where they differ.")), rows,
    el("div", { class: "keys" }, key("Keep this ladder", async (e) => { const got = await attempt(e.target, () => api("/api/ladders", { ...editing, name: editing.name || "My ladder", rungs: editing.rungs.map(({ typed, ...r }) => (r.build === "js" ? { ...r, tests: typed == null ? r.tests : read(typed) } : { ...r, build: r.build || "", fn: "", tests: [] })) }), "Kept"); if (got) { ladder = { id: got.id }; editing = null; load(); } }, { class: "key go" }), key("Cancel", () => { editing = null; if (ladder && !ladder.rungs) ladder = null; drawShelf(); ready(); })));
}
let list;
function drawMatches() {
  const how = (m) => (!m.revealed ? `Blind, ${m.voted} of ${m.answered} judged` : m.tally.voted ? `${m.sides[0].model} ${m.tally.votes[0]}, ${m.sides[1].model} ${m.tally.votes[1]}${m.tally.called == null ? ": too close to call" : ""}` : "Not judged");
  const row = (m) => el("tr", null, el("th", { scope: "row", class: "wrap" }, `${m.sides[0].model} and ${m.sides[1].model} `, m.simulated ? el("span", { class: "tag" }, "Simulated") : null, el("small", null, [m.ladder, m.voice && `as ${m.voice}`, m.status === "done" ? "" : m.status].filter(Boolean).join(", "))),
    el("td", null, how(m)), el("td", null, when(m.at)), el("td", null, el("div", { class: "keys" }, key(m.revealed || m.status === "running" ? "Open" : "Judge", () => show(m.id), { class: m.revealed ? "key" : "key go" }), key("Delete", (e) => drop(e, m), { disabled: m.status === "running" }))));
  const drop = async (e, m) => { if (await ask("Delete this match? Its answers and votes go with it.", "Delete match")) { await attempt(e.target, () => api(`/api/sydeby/${m.id}`, undefined, "DELETE"), "Deleted"); load(); } };
  past.hidden = !matches.length; past.tell(many(matches.length, "match", "matches")); fill(list, el("div", { class: "scroll" }, el("table", null, el("tbody", null, matches.map(row)))));
}
// ---------- tools from MCP servers ----------
const onNow = (s) => (s.tools ? s.tools.filter((t) => s.on == null || s.on.includes(t.name)).length : null);
function drawTools() {
  if (!servers) return; options.servers = options.servers.filter((id) => servers.some((s) => s.id === id));
  const on = servers.filter((s) => options.servers.includes(s.id)); tools.tell(on.length ? listed(on.map((s) => s.name)) : "None");
  const took = (got) => { if (got) { servers = got.servers; drawTools(); ready(); } return got; };
  const row = (s) => {
    const n = onNow(s), box = el("input", { type: "checkbox", checked: options.servers.includes(s.id), on: { change: (e) => { options.servers = e.target.checked ? [...options.servers, s.id] : options.servers.filter((x) => x !== s.id); drawTools(); ready(); } } });
    const set = (tool, yes) => attempt(null, async () => took(await api("/api/mcp", { id: s.id, on: yes ? [...s.on || [], tool] : (s.on || []).filter((x) => x !== tool) })));
    return el("li", null, el("label", null, box, el("span", { class: "wrap" }, el("b", null, s.name), el("small", null, s.where), s.shared ? el("small", null, "Both sides share it, so they take turns.") : null), el("span", { class: "soft" }, n == null ? "Not looked at" : s.builtin ? many(n, "tool") : `${n} of ${many(s.tools.length, "tool")} on`)),
      s.builtin ? null : el("div", { class: "from" }, s.tools && s.tools.length ? drop(`mcp-${s.id}`, "Its tools", "", el("ul", { class: "pick" }, s.tools.map((t) => el("li", null, el("label", null, el("input", { type: "checkbox", checked: (s.on || []).includes(t.name), on: { change: (e) => set(t.name, e.target.checked) } }), el("span", { class: "wrap" }, el("b", null, t.name), el("small", null, t.what.slice(0, 220))), t.reads ? el("span", { class: "soft" }, "Only reads") : el("span", { class: "tag" }, "May change things")))))) : null,
        el("div", { class: "keys" }, key("Look again", (e) => attempt(e.target, async () => took(await api(`/api/mcp/${s.id}/look`, {})), "Looked")), key("Change", () => { adding = { ...s }; drawTools(); }), key("Remove", async (e) => { if (await ask(`Remove ${s.name}? Matches that used it stay.`, "Remove server")) took(await attempt(e.target, () => api(`/api/mcp/${s.id}`, undefined, "DELETE"), "Removed")); }))));
  };
  const left = starters.filter((s) => !servers.some((x) => x.id === s.id)), put = (s) => async (e) => {
    const got = took(await attempt(e.target, () => api("/api/mcp", { starter: s.id }))); if (!got) return; if (!got.problem) options.servers.push(s.id); drawTools(); ready();
    toast(got.problem ? `Added, but it isn’t working yet: ${got.problem}` : `${s.name} is ready`, !!got.problem); };
  const shelf = left.length ? drop("mcp-shelf", "Ready to add", left.map((s) => s.name).join(", "), [el("p", { class: "soft" }, "Other people’s work, tried with this lab. Adding one fetches it from its makers and starts it on this computer."), el("ul", { class: "pick" }, left.map((s) => el("li", { class: "split" }, el("span", { class: "wrap" }, el("b", null, s.name), el("small", null, `${s.about}.`), el("small", null, `Needs ${s.needs}. From ${s.from}`)), key(`Add ${s.name}`, put(s)))))], !!missing()) : null;
  fill(tools.box, el("p", { class: "soft" }, "Both models get the same tools, and really use them. Each prompt starts them afresh, with an empty folder for each side. The practice shop is made up, and can’t touch anything."), el("ul", { class: "pick" }, servers.map(row)), shelf, adding ? serverForm(took) : el("div", null, key("Connect a server", () => { adding = {}; drawTools(); })));
}
function serverForm(took) {
  const f = {}, field = (name, title, help, attrs, many) => { f[name] = el(many ? "textarea" : "input", { id: `mcp-${name}`, autocomplete: "off", spellcheck: "false", ...attrs }); return el("div", { class: "field" }, el("label", { for: `mcp-${name}` }, title), f[name], help ? el("small", null, help) : null); }, old = adding.id != null;
  const send = async (e) => {
    e.preventDefault(); const body = { name: f.name.value }; if (old) body.id = adding.id; if (f.where.value.trim() && f.where.value.trim() !== adding.where) body.where = f.where.value; if (f.env.value.trim()) body.env = f.env.value; if (f.key.value) body.key = f.key.value; body.shared = f.shared.checked; for (const k of ["before", "after"]) if (f[k].value.trim()) body[k] = f[k].value;
    const got = took(await attempt(e.submitter, () => api("/api/mcp", body))); if (!got) return; if (!old && !options.servers.includes(got.id) && !got.problem) options.servers.push(got.id); adding = null; drawTools();
    const s = servers.find((x) => x.id === got.id); toast(got.problem ? `Saved, but it isn’t working: ${got.problem}` : `${s.name} has ${many(s.tools.length, "tool")}. ${onNow(s) ? "The ones that only read are on" : "None says it only reads, so turn on those you trust"}`, !!got.problem);
  };
  return el("form", { class: "form", on: { submit: send } }, el("h3", null, old ? `Change ${adding.name}` : "Connect an MCP server"),
    field("where", "The command that starts it, or its address", "A command runs on this computer, as you: only use one you trust. Write {folder} where it wants a folder, and each side gets an empty one. You can also paste the settings another app uses, starting with {.", { rows: 2, required: !old, placeholder: "npx -y @modelcontextprotocol/server-filesystem {folder}", value: old ? adding.where : "" }, true),
    el("div", { class: "grid2" }, field("name", "Name", null, { maxlength: "60", value: adding.name || "", placeholder: "Files" }), field("key", "Its key, if its address needs one", adding.has_key ? "One is saved. Type to replace it." : null, { type: "password", autocomplete: "new-password" })),
    el("details", null, el("summary", null, "Settings it needs"), field("env", "One on each line, as NAME=value", old && adding.settings.length ? `It has ${listed(adding.settings)}. What you type here takes their place.` : "Kept on this computer, and never shown again.", { rows: 2, placeholder: "API_TOKEN=..." }, true)),
    el("details", null, el("summary", null, "It works in a program that’s open"), el("div", { class: "stack", style: { "margin-top": "14px" } },
      el("label", { class: "tick" }, f.shared = el("input", { type: "checkbox", checked: !!adding.shared }), el("span", null, el("b", null, "Both sides share it, so they take turns"), el("small", null, "For a server that drives an app like Blender, Premiere or FL Studio: two models can’t work in one project at the same moment."))),
      field("before", "Before each turn", adding.before ? `It calls ${adding.before} now. What you type here takes its place.` : "One of its tools, then what to give it: a clean start for each side. {folder} is that side’s folder.", { placeholder: "new_project {\"empty\": true}" }), field("after", "After each turn", adding.after ? `It calls ${adding.after} now. What you type here takes its place.` : "To keep what was made. A picture.png left in {folder} is shown in the match.", { placeholder: "save_as {\"path\": \"{folder}/song.flp\"}" }))),
    el("div", { class: "keys" }, el("button", { class: "key go" }, old ? "Save" : "Connect"), key("Cancel", () => { adding = null; drawTools(); })));
}

function home() {
  leave(); shape = shapeOf(); halves = el("div", { class: "two" }); note = el("span", { class: "soft" }); shelf = el("div", { class: "stack" }); voiceBox = el("div"); roomBox = el("div"); list = el("div");
  start = key("Start", async () => { const all = models(), pair = sides.map((id) => all.find((r) => r.id === id)), job = await attempt(start, () => api("/api/sydeby/start", { sides: pair.map((r) => ({ machine: r.m.id, model: r.x.name })), ladder: copy(ladder), options })); if (job) show(job.match); else ready(); }, { class: "key go large" });
  const other = lab.state.busy && !mine("match") ? PLACES[lab.state.job.kind] : null, toolBox = el("div", { class: "stack" });
  prompts = drop("s-prompts", "Prompts", "", shelf, true, true); tools = drop("s-tools", "Tools", "", toolBox, false, true); tools.box = toolBox; past = drop("s-past", "Matches", "", list, true, true);
  asked = drop("s-how", "How they’re asked", "", [choices("Names", [["Covered until I’ve judged", true], ["Showing, live", false]], options.blind, (v) => { options.blind = v; ready(); }), el("div", { class: "field" }, el("span", null, "Answering as"), voiceBox), thinking(options, ready), variety(options, ready), roomBox], false, true);
  fill(root, other ? el("section", { class: "live" }, el("div", { class: "split" }, el("p", null, `${other[1]} is using the lab. One thing runs at a time.`), key(`Go to ${other[1]}`, () => lab.show(other[0]), { class: "key go" }))) : mine("match") && lab.state.busy ? el("section", { class: "live" }, el("div", { class: "split" }, el("p", null, "A match is on."), key("Watch it", () => show(lab.state.job.match), { class: "key go" }))) : null,
    el("p", { class: "lead" }, "Two models get the same prompts, one step harder each time. Judge them blind and the names stay covered until you’ve picked."), halves, el("div", null, prompts, tools, asked, past), goBar(start, note));
  drawHalves(); drawVoice(); drawRoom(); ready(); load();
}

// ---------- one match ----------
function leave() { if (view) { view.bout.end(); view = null; } }
async function show(id) {
  leave(); const match = await attempt(null, () => api(`/api/sydeby/${id}`)); if (!match) return;
  const bar = el("section", { class: "live" }), box = el("div"), post = (what, body) => attempt(null, () => api(`/api/sydeby/${id}/${what}`, body || {}));
  const again = (m) => [m.revealed && m.status !== "running" ? key("Save it as a page", () => { location.href = `/api/sydeby/${id}/page`; }) : null];
  fill(root, bar, box);
  view = { id, match, bar, seen: -1, bout: bout(box, match, { back: home, vote: (rung, pick) => post("vote", { rung, pick }), keep: (rung, place, results) => post("tested", { rung, place, results }), more: again, reveal: async (done, all) => (done < all && !await ask(`${many(all - done, "prompt")} aren’t judged yet, and votes close once the names are out. Show who’s who anyway?`, "Show names") ? null : post("reveal")) }) };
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
  add(prompt) { if (prompt.voice != null) options.voice = prompt.voice; editing = { ...(ladder && typeof ladder.id === "number" ? { ...copy(ladder), id: ladder.id } : { id: null, name: "", about: "", rungs: [] }) }; editing.rungs.push({ ...empty(), ...Object.fromEntries(["name", "role", "task", "source", "shape", "checks", "build"].map((k) => [k, structuredClone(prompt[k])])) }); },
};
