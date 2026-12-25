// Custom: a prompt of your own, built in steps, sent to the models you pick, and their answers beside each other.
import { api, area, ask, attempt, choices, el, fill, key, many, toast } from "/web/ui.js";
import { begin, checksEditor, drop, goBar, howSaid, lab, live, mine, picker, room, startWords, tellJob, thinking, variety, voicePicker } from "/web/parts.js";
import { checkList, facts, pageOf, prose, running } from "/web/replay.js";

const PURPOSES = [
  ["Write something", { task: "Write a two-minute script that explains to a beginner why a model has to fit on the graphics card.", shape: "Plain words, no headings.", checks: [{ kind: "most", value: 350 }] }],
  ["Rewrite", { task: "Rewrite this so it’s half as long and sounds like a person. Keep every fact.", source: true, shape: "Only the new version.", checks: [] }],
  ["Sum up", { task: "Sum this up for someone who has ten seconds.", source: true, shape: "Three bullet points.", checks: [{ kind: "most", value: 60 }] }],
  ["Pull out facts", { task: "List everyone in this text and what they agreed to do.", source: true, shape: "A JSON array of objects with the keys who and what. JSON only.", checks: [{ kind: "json", value: "who, what" }] }],
  ["Work something out", { task: "A tank holds 90 liters and leaks 4 liters an hour. A pump adds 10 liters an hour. It starts empty. After how many hours is it full?", shape: "Give your answer on the last line, as ANSWER: and then a number.", checks: [{ kind: "number", value: "15" }] }],
  ["Build a page", { task: "Make a stopwatch: a large time, and buttons to start, stop and put it back to zero.", shape: "One HTML file with everything in it: no libraries, and nothing from the internet. Code only.", build: "page", room: 16000, checks: [{ kind: "has", value: "</html>" }] }],
  ["Code", { task: "Write a Python function that takes a list of file names and returns the ones that are pictures.", shape: "Code only.", checks: [{ kind: "has", value: "def " }] }],
];
const SHAPES = ["One sentence.", "Three bullet points.", "A table.", "JSON only.", "Under 100 words."];
const blank = () => ({ name: "", role: "", task: "", source: "", shape: "", build: "", checks: [], voice: null, thinking: "off", temperature: 0, room: 1500, tries: 1 });
let one = blank(), purpose = null, saved = [];

export function answersOf(runs, title) {  // the same prompt's answers, a column for each run
  const has = runs.filter((r) => r.results.custom && r.results.custom.answers); if (!has.length) return null;
  const marks = [...new Set(has.map((r) => r.results.custom.mark))];
  return el("div", { class: "stack" }, marks.map((mark) => {
    const same = has.filter((r) => r.results.custom.mark === mark), test = same[0].results.custom.test, tries = Math.max(...same.map((r) => r.results.custom.answers.length)); let at = 0;
    const sheets = el("div", { class: "sheets" }), name = (r) => (same.filter((x) => x.model === r.model).length > 1 ? `${r.model}, run ${r.id}` : r.model);
    const body = (a) => {  // what it wrote, or the page it built, running
      const words = el("div", { class: `words ${test.build ? "long" : ""}` }, a.text ? prose(a.text) : el("p", { class: "soft" }, "It said nothing.")), page = test.build === "page" && pageOf(a.text); if (!page) return words;
      let on = false; const run = key("Run it", () => { on = !on; run.textContent = on ? "Show the code" : "Run it"; words.classList.toggle("long", !on); fill(words, on ? running(page) : prose(a.text)); if (on) words.firstChild.addEventListener("broke", (e) => words.append(el("p", { class: "fault-note" }, `Its code went wrong: ${e.target.broke}`))); }, { class: "key dark" }); return [words, el("div", null, run)];
    };
    const paint = () => fill(sheets, same.map((r) => { const kept = r.results.custom, a = kept.answers[at]; return el("article", { class: "sheet" }, el("h3", { class: "wrap" }, name(r)), a ? [body(a), el("div", { class: "foot" }, el("p", { class: "num" }, facts(a)), a.used && a.used.length ? el("p", null, `Used ${[...new Set(a.used)].join(", ")}`) : null, a.cut ? el("p", null, el("span", { class: "tag" }, "Cut off: it ran out of room")) : null, test.checks.length ? checkList(test.checks, a.passed) : null, tries > 1 && test.checks.length ? el("p", { class: "soft" }, `Passed every check in ${kept.answers.filter((x) => x.passed.every(Boolean)).length} of ${many(kept.answers.length, "try", "tries")}`) : null)] : el("p", { class: "soft" }, "It wasn’t asked this often.")); }));
    paint();
    return el("section", { class: "stack" }, el("div", null, el(title ? "h2" : "h3", null, test.name), same[0].results.custom.voice ? el("p", { class: "soft" }, `As ${same[0].results.custom.voice}`) : null, test.task !== test.name ? el("p", { class: "wrap" }, test.task) : null), tries > 1 ? choices("Try", Array.from({ length: tries }, (_, i) => [String(i + 1), i]), 0, (v) => { at = v; paint(); }) : null, sheets);
  }));
}

export const Custom = (() => {
  let root, panel, pick, start, sent, how, note, shown = "", results, steps, waiting = 0;
  function ready() { start.disabled = lab.state.busy || !pick.count() || !one.task.trim(); start.textContent = one.task.trim() ? startWords(pick.count(), "Ask it", "Ask # models") : "Say what it should do first"; note.textContent = pick.count() ? "" : "Pick a model"; how.tell(`${one.tries > 1 ? `${one.tries} tries, ` : ""}${howSaid(one)}`); for (const s of steps.querySelectorAll(".drop")) s.now(); }
  function changed() { ready(); clearTimeout(waiting); waiting = setTimeout(preview, 300); }
  async function preview() {
    if (!one.task.trim()) { fill(sent, el("p", { class: "soft" }, "What’s sent shows here, word for word.")); return; }
    try {
      const got = await api("/api/custom/preview", { ...one, checks: [] });
      fill(sent, got.messages.map((m) => el("div", null, el("b", null, m.role === "system" ? "Instructions" : "Message"), el("pre", null, m.content))), got.tools.length ? el("p", { class: "soft wrap" }, `With these tools: ${got.tools.join(", ")}`) : null);
    } catch (error) { fill(sent, el("p", { class: "fault-note" }, error.message)); }
  }
  const step = (id, title, says, open, ...inside) => { const node = drop(`c-${id}`, title, "", el("div", { class: "stack tight" }, inside), open); node.now = () => node.tell(says()); return el("li", null, node); };
  const cut = (t) => { const line = t.replace(/\s+/g, " ").trim(); return line.length > 70 ? `${line.slice(0, 68)}…` : line; };
  const asRole = () => (one.voice != null ? "Anything to add to that" : "Or say so yourself");
  function drawSteps() {
    const role = area(asRole(), one.role, (v) => { one.role = v; changed(); }, null, { rows: 2, placeholder: "You’re an editor who cuts every word that isn’t working." });
    const open = purpose && purpose[1].source, shape = area("How it should answer", one.shape, (v) => { one.shape = v; changed(); }, null, { rows: 2 }), box = shape.querySelector("textarea");
    fill(steps, step("for", "What’s it for?", () => (purpose ? purpose[0] : one.id ? one.name : "Pick one, or go straight to the task"), true, el("div", { class: "keys", role: "group", "aria-label": "What it’s for" }, PURPOSES.map((p) => key(p[0], () => { const old = purpose && purpose[1]; purpose = p; one.build = p[1].build || ""; if (p[1].room) one.room = p[1].room; if (!one.shape || (old && one.shape === old.shape)) one.shape = p[1].shape; if (!one.checks.length || (old && JSON.stringify(one.checks) === JSON.stringify(old.checks))) one.checks = structuredClone(p[1].checks); drawSteps(); changed(); }, { "aria-pressed": String(purpose === p) }))), saved.length ? el("div", { class: "field" }, el("label", { for: "c-saved" }, "Or one you kept"), el("div", { class: "beside" }, el("select", { id: "c-saved", on: { change: (e) => { const got = saved.find((s) => String(s.id) === e.target.value); if (got) { one = structuredClone(got); purpose = null; build(); } } } }, el("option", { value: "" }, "Pick a prompt"), saved.map((s) => el("option", { value: String(s.id), selected: s.id === one.id }, s.name))), one.id ? key("Delete", async (e) => { if (await ask(`Delete “${one.name}”? Its results stay.`, "Delete prompt")) { await attempt(e.target, () => api(`/api/custom/${one.id}`, undefined, "DELETE"), "Deleted"); delete one.id; load(); } }) : null)) : null),
      step("who", "Who should it be?", () => (one.voice != null ? "A voice you brought in" : cut(one.role) || "Nobody in particular"), false, voicePicker(one.voice, (v) => { one.voice = v ? v.id : null; role.querySelector("label").textContent = asRole(); changed(); }), role),
      step("task", "What should it do?", () => cut(one.task) || "Not said yet", true, area("The task", one.task, (v) => { one.task = v; changed(); }, null, { rows: 4, placeholder: purpose ? purpose[1].task : "One clear thing to do" }), purpose && !one.task.trim() ? el("div", null, key("Use this example", () => { one.task = purpose[1].task; drawSteps(); changed(); })) : null,
        el("details", { open: !!(open || one.source) }, el("summary", null, "Text to work from"), area("Pasted in after the task", one.source, (v) => { one.source = v; changed(); }, null, { rows: 5 }))),
      step("shape", "What shape should the answer take?", () => cut(one.shape) || "Any", false, shape, el("div", { class: "keys" }, SHAPES.map((s) => key(s.replace(".", ""), () => { one.shape = [one.shape.trim(), s].filter(Boolean).join(" "); box.value = one.shape; changed(); })))),
      step("checks", "What must a good answer have?", () => (one.checks.length ? many(one.checks.length, "check") : "No checks"), false, checksEditor(one.checks, changed), el("small", { class: "soft" }, "Only what can be counted. Whether it’s good is for you to say, or put the prompt in SydeBy and judge it blind.")));
  }
  async function load() { const got = await attempt(null, () => api("/api/custom")); if (got) { saved = got.saved; drawSteps(); } }
  async function keep(button, fresh) {
    const name = fresh || !one.id ? await ask("What’s this prompt called?", "Keep prompt", one.name || one.task.trim().slice(0, 60)) : one.name; if (!name) return;
    const got = await attempt(button, () => api("/api/custom", { ...one, name, id: fresh ? null : one.id }), "Kept"); if (got) { one.id = got.id; one.name = name; load(); }
  }
  async function drawResults() {
    const job = mine("custom"), runs = job ? job.entries.filter((e) => e.run).map((e) => e.run) : [], done = job ? job.entries.filter((e) => ["done", "failed", "stopped"].includes(e.state) && e.run).length : 0, next = JSON.stringify([runs, done, job && job.state]);
    if (next === shown) return; shown = next; results.hidden = !done; if (!done) return;
    const got = await attempt(null, () => api(`/api/compare?ids=${runs}`)); if (got) fill(results, answersOf(got.runs, true));
  }
  function build() {
    clearTimeout(waiting); panel = live("custom", "Open in Results"); pick = picker(ready); steps = el("ol", { class: "steps" }); sent = el("div", { class: "sent" }); results = el("div", { hidden: true }); shown = "";
    start = key("Ask it", () => begin(start, root, { entries: pick.entries(), tests: ["custom"], options: { custom: one } }), { class: "key go large" });
    how = drop("c-how", "How they’re asked", "", [choices("Tries", [["1", 1], ["3", 3], ["5", 5], ["10", 10]], one.tries, (v) => { one.tries = v; ready(); }), thinking(one, () => ready()), variety(one, () => ready()), room(one, () => ready())]); note = el("span", { class: "soft" });
    fill(root, panel.node, results, el("p", { class: "lead" }, "Your own prompt, put to several models at once. Everything but the model stays the same."), el("div", { class: "setup" }, el("div", null, steps),
      el("div", null, el("h2", null, "Models"), pick.node, el("div", null, how, drop("c-sent", "What’s sent", "Word for word", sent)),
        el("div", { class: "keys" }, key("Keep this prompt", (e) => { if (one.task.trim()) keep(e.target); else toast("Say what it should do first", true); }), one.id ? key("Keep as a new one", (e) => keep(e.target, true)) : null, key("Put it in SydeBy", () => { if (one.task.trim()) lab.match({ ...one }); else toast("Say what it should do first", true); }), key("Start over", () => { one = blank(); purpose = null; build(); })))), goBar(start, note));
    drawSteps(); load(); preview(); update();
  }
  function update() { if (!root) return; pick.update(); panel.update(); ready(); drawResults(); }
  return { id: "custom", name: "Custom", tells: () => tellJob("custom", saved.length ? `${many(saved.length, "prompt")} kept` : "A prompt of your own, on any models"), open(node) { root = node; build(); }, update };
})();
