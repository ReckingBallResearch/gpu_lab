// Standardize: the lab's own tests, for raw numbers. Benchmarks: published ones, fetched from the web.
import { api, ask, attempt, choices, el, fill, key, many, toast, whole } from "/web/ui.js";
import { begin, lab, live, picker, startWords, tellJob, thinking } from "/web/parts.js";

export const Standardize = (() => {
  let root, panel, pick, start;
  const tests = new Set(["speed", "exam", "drift"]), options = { thinking: "off", size: "standard", reps: 3, sizes: null };
  const lengths = [["Up to 8K", [2048, 8192]], ["Up to 32K", [2048, 8192, 32768]], ["Up to 128K", [2048, 8192, 32768, 131072]], ["Up to 512K", [2048, 8192, 32768, 131072, 524288]]];
  options.sizes = lengths[1][1];
  function ready() { start.disabled = lab.state.busy || !pick.count() || !tests.size; start.textContent = startWords(pick.count(), "Start testing", "Test # models"); }
  function build() {
    panel = live("standard"); pick = picker(ready); start = key("Start testing", () => begin(start, root, { entries: pick.entries(), tests: [...tests], options }), { class: "key go large" });
    const what = el("ul", { class: "pick" }, lab.state.tests.map((t) => el("li", null, el("label", null, el("input", { type: "checkbox", checked: tests.has(t.id), on: { change: (e) => { if (e.target.checked) tests.add(t.id); else tests.delete(t.id); ready(); } } }), el("span", null, el("b", null, t.name), el("small", null, t.what))))));
    fill(root, panel.node, el("p", { class: "answer" }, "Raw numbers: how fast each model is, how often it’s right, and how far a smaller build drifts from a bigger one."), el("div", { class: "setup" }, el("div", null, el("h2", null, "Models"), pick.node),
      el("div", null, el("div", { class: "stack tight" }, el("h2", null, "Tests"), what), choices("Exam", [["60 questions", "quick"], ["150", "standard"], ["360", "long"]], options.size, (v) => { options.size = v; }), choices("Prompts", lengths, options.sizes, (v) => { options.sizes = v; }), thinking(options), choices("Times each is timed", [["1", 1], ["3", 3], ["5", 5]], options.reps, (v) => { options.reps = v; }), el("div", null, start))));
    update();
  }
  function update() { if (!root) return; pick.update(); panel.update(); ready(); }
  return { id: "standardize", name: "Standardize", tells: () => tellJob("standard", "Speed, exam, drift, recall, tools"), open(node) { root = node; build(); }, update };
})();

export const Benchmarks = (() => {
  let root, panel, pick, start, list = [], shelf, fetching = "", getting = false, adding = null;
  const chosen = new Set(), options = { thinking: "off", count: 100 };
  const asks = (b) => Math.min(options.count, b.counts[b.counts.length - 1] || options.count);
  function ready() {
    const picked = list.filter((b) => chosen.has(b.id)), total = picked.reduce((n, b) => n + asks(b), 0);
    start.disabled = getting || lab.state.busy || !pick.count() || !picked.length; start.textContent = getting ? "Fetching the questions" : lab.state.busy ? "Something is running" : total && pick.count() ? `Ask ${pick.count() > 1 ? `${pick.count()} models ` : ""}${whole(total)} questions${pick.count() > 1 ? " each" : ""}` : "Start";
  }
  function row(b) {
    const got = lab.state.fetching[b.id], here = b.have ? `${whole(b.have)} here` : "";
    return el("li", null, el("label", null, el("input", { type: "checkbox", checked: chosen.has(b.id), on: { change: (e) => { if (e.target.checked) chosen.add(b.id); else chosen.delete(b.id); ready(); } } }), el("span", null, el("b", null, b.name), el("small", null, b.what), b.limits ? el("small", null, el("span", { class: "tag" }, b.limits)) : null), el("span", { class: "soft num" }, got ? `Fetching, ${whole(got[0])} of ${whole(got[1])}` : here)),
      el("div", { class: "from" }, el("a", { href: b.source, target: "_blank", rel: "noreferrer" }, b.dataset), el("span", null, `${whole(b.rows)} questions. License: ${b.licence}`), b.added ? key("Remove", async (e) => { if (await ask(`Remove ${b.name}? Results you have stay.`, "Remove benchmark")) { await attempt(e.target, () => api(`/api/benchmarks/${b.id}`, undefined, "DELETE"), "Removed"); chosen.delete(b.id); load(); } }) : null));
  }
  function drawShelf() { const groups = [...new Set(list.map((b) => b.group))]; fill(shelf, groups.map((g) => el("fieldset", null, el("legend", null, el("h3", null, g)), el("ul", { class: "pick" }, list.filter((b) => b.group === g).map(row))))); }
  async function load() { const got = await attempt(null, () => api("/api/benchmarks")); if (got) { list = got.benchmarks; drawShelf(); ready(); } }
  async function go() {
    getting = true; ready();
    const wanted = list.filter((b) => chosen.has(b.id));
    const here = await attempt(null, async () => { for (const b of wanted) if (b.have < asks(b)) await api(`/api/benchmarks/${b.id}/fetch`, { count: asks(b) }); return true; });
    getting = false; await load();
    if (here) await begin(start, root, { entries: pick.entries(), tests: ["benchmarks"], options: { thinking: options.thinking, benchmarks: wanted.map((b) => ({ id: b.id, count: asks(b) })) } });
    ready();
  }
  function own() {  // any dataset on Hugging Face: look inside, say which column is which
    const where = el("input", { id: "own-where", placeholder: "openai/gsm8k", autocomplete: "off", spellcheck: "false", value: adding ? adding.dataset : "" }), rest = el("div", { class: "stack" });
    const look = (button, part) => attempt(button, async () => { adding = await api("/api/benchmarks/look", { dataset: where.value, ...part }); show(); });
    function show() {
      if (!adding) return; const g = adding.guess, from = (name, title, options, value, help) => el("div", { class: "field" }, el("label", { for: `own-${name}` }, title), el("select", { id: `own-${name}`, on: { change: (e) => { if (name === "part") { const [config, split] = adding.parts[e.target.value]; look(e.target, { config, split }); } else g[name] = e.target.value; } } }, options.map(([v, t]) => el("option", { value: v, selected: v === value }, t))), help ? el("small", null, help) : null);
      const columns = adding.columns.map((c) => [c, c]), name = el("input", { id: "own-name", value: adding.dataset.split("/")[1], maxlength: "60" });
      fill(rest, el("p", null, `${whole(adding.rows)} rows. The first one:`), el("div", { class: "scroll" }, el("table", null, el("tbody", null, Object.entries(adding.sample).map(([k, v]) => el("tr", null, el("th", { scope: "row" }, k), el("td", { class: "wrap" }, v)))))),
        el("div", { class: "grid2" }, from("part", "Part", adding.parts.map(([c, s], i) => [String(i), `${c}, ${s}`]), String(adding.parts.findIndex(([c, s]) => c === adding.config && s === adding.split))), from("question", "The question is in", [["", "Pick a column"], ...columns], g.question), from("answer", "The right answer is in", [["", "Pick a column"], ...columns], g.answer), from("choices", "Options to choose from are in", [["", "There are none"], ...columns], g.choices),
          from("how", "It’s right when the answer", [["letter", "picks the right option"], ["number", "ends on the right number"], ["exact", "is exactly the right text"], ["has", "has the right text in it"]], g.how), el("div", { class: "field" }, el("label", { for: "own-name" }, "Call it"), name)),
        el("div", { class: "keys" }, key("Add it", async (e) => { const got = await attempt(e.target, () => api("/api/benchmarks", { ...g, name: name.value, dataset: adding.dataset, config: adding.config, split: adding.split })); if (got) { toast(`Added. Its first answer is ${got.answer}`); chosen.add(got.id); adding = null; fill(rest); where.value = ""; load(); } }, { class: "key go" }), key("Never mind", () => { adding = null; fill(rest); })));
    }
    show();
    return el("details", { open: !!adding }, el("summary", null, "Use another dataset"), el("div", { class: "stack", style: { "margin-top": "14px" } }, el("div", { class: "field" }, el("label", { for: "own-where" }, "A dataset on Hugging Face"), el("div", { class: "beside" }, where, key("Look inside", (e) => look(e.target, {}))), el("small", null, "Its questions are fetched to this computer. Only its name is sent, never your models or results.")), rest));
  }
  function build() {
    panel = live("benchmarks"); pick = picker(ready); shelf = el("div", { class: "stack" }); start = key("Start", go, { class: "key go large" });
    fill(root, panel.node, el("p", { class: "answer" }, "Published tests, asked the same way of each of your models. Compare your models with each other, not with a published leaderboard: the lab asks a sample, in its own words."), el("div", { class: "setup" }, el("div", null, el("h2", null, "Models"), pick.node),
      el("div", null, el("h2", null, "Benchmarks"), shelf, own(), choices("Questions from each", [["50", 50], ["100", 100], ["300", 300], ["1,000", 1000]], options.count, (v) => { options.count = v; ready(); }), thinking(options), el("p", { class: "soft" }, "Questions are fetched when you start, and kept here for next time. Models may have seen these in training. A benchmark tells your builds apart better than it says how clever they are."), el("div", null, start))));
    update(); load();
  }
  function update() { if (!root) return; pick.update(); panel.update(); const now = JSON.stringify(lab.state.fetching); if (now !== fetching) { fetching = now; drawShelf(); } ready(); }
  return { id: "benchmarks", name: "Benchmarks", tells: () => { const f = Object.values(lab.state.fetching); return f.length ? `Fetching, ${whole(f[0][0])} of ${whole(f[0][1])}` : tellJob("benchmarks", list.length ? `${many(list.length, "benchmark")} to pick from` : "Published tests from the web"); }, open(node) { root = node; build(); }, update };
})();
