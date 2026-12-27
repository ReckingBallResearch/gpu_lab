// Standardize: the lab's own tests and published ones from the web, asked of any models, for raw numbers.
import { api, ask, attempt, choices, el, fill, key, list as listed, many, toast, whole } from "/web/ui.js";
import { begin, drop, goBar, lab, live, picker, startWords, tellJob, thinking } from "/web/parts.js";

export const Standardize = (() => {
  let root, panel, pick, start, note, shelf, mine, web, how, list = [], fetching = "", getting = false, adding = null;
  const tests = new Set(["speed", "exam", "drift"]), chosen = new Set(), options = { thinking: "off", size: "standard", reps: 3, sizes: null, count: 100 };
  const lengths = [["Up to 8K", [2048, 8192]], ["Up to 32K", [2048, 8192, 32768]], ["Up to 128K", [2048, 8192, 32768, 131072]], ["Up to 512K", [2048, 8192, 32768, 131072, 524288]]];
  options.sizes = lengths[1][1];
  const asks = (b) => Math.min(options.count, b.counts[b.counts.length - 1] || options.count), names = (all) => (all.length > 3 ? `${all.length} picked` : all.length ? listed(all) : "None picked");
  function ready() {
    const web2 = list.filter((b) => chosen.has(b.id)), n = tests.size + web2.length, asked = web2.reduce((sum, b) => sum + asks(b), 0);
    start.disabled = getting || lab.state.busy || !pick.count() || !n; start.textContent = getting ? "Fetching the questions" : startWords(pick.count(), "Start testing", "Test # models");
    note.textContent = !pick.count() ? "Pick a model" : !n ? "Pick a test" : `${many(n, "test")}${asked ? `, ${whole(asked)} questions from the web` : ""}`;
    mine.tell(names(lab.state.tests.filter((t) => tests.has(t.id)).map((t) => t.name))); web.tell(names(web2.map((b) => b.name)));
    how.tell(`${{ quick: 60, standard: 150, long: 360 }[options.size]} exam questions, prompts ${lengths.find((l) => l[1] === options.sizes)[0].toLowerCase().replace("k", "K")}, thinking ${options.thinking}`);
  }
  function row(b) {
    const got = lab.state.fetching[b.id], here = b.have ? `${whole(b.have)} here` : "";
    return el("li", null, el("label", null, el("input", { type: "checkbox", checked: chosen.has(b.id), on: { change: (e) => { if (e.target.checked) chosen.add(b.id); else chosen.delete(b.id); ready(); } } }), el("span", null, el("b", null, b.name), el("small", null, b.what), b.limits ? el("small", null, el("span", { class: "tag" }, b.limits)) : null), el("span", { class: "soft num" }, got ? `Fetching, ${whole(got[0])} of ${whole(got[1])}` : here)),
      el("div", { class: "from" }, el("a", { href: b.source, target: "_blank", rel: "noreferrer" }, b.dataset), el("span", null, `${whole(b.rows)} questions. License: ${b.licence}`), b.added ? key("Remove", async (e) => { if (await ask(`Remove ${b.name}? Results you have stay.`, "Remove benchmark")) { await attempt(e.target, () => api(`/api/benchmarks/${b.id}`, undefined, "DELETE"), "Removed"); chosen.delete(b.id); load(); } }) : null));
  }
  function drawShelf() { const groups = [...new Set(list.map((b) => b.group))]; fill(shelf, groups.map((g) => el("fieldset", null, el("legend", null, el("h3", null, g)), el("ul", { class: "pick" }, list.filter((b) => b.group === g).map(row))))); }
  async function load() { const got = await attempt(null, () => api("/api/benchmarks")); if (got) { list = got.benchmarks; drawShelf(); ready(); } }
  async function go() {
    const wanted = list.filter((b) => chosen.has(b.id)); let here = true;
    if (wanted.length) { getting = true; ready(); here = await attempt(null, async () => { for (const b of wanted) if (b.have < asks(b)) await api(`/api/benchmarks/${b.id}/fetch`, { count: asks(b) }); return true; }); getting = false; await load(); }
    if (here) await begin(start, root, { entries: pick.entries(), tests: [...tests, ...(wanted.length ? ["benchmarks"] : [])], options: { ...options, benchmarks: wanted.map((b) => ({ id: b.id, count: asks(b) })) } });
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
    panel = live("standard"); pick = picker(ready); shelf = el("div", { class: "stack" }); start = key("Start testing", go, { class: "key go large" }); note = el("span", { class: "soft" });
    mine = drop("t-lab", "The lab’s own tests", "", el("ul", { class: "pick" }, lab.state.tests.map((t) => el("li", null, el("label", null, el("input", { type: "checkbox", checked: tests.has(t.id), on: { change: (e) => { if (e.target.checked) tests.add(t.id); else tests.delete(t.id); ready(); } } }), el("span", null, el("b", null, t.name), el("small", null, t.what)))))), true);
    web = drop("t-web", "Benchmarks from the web", "", [el("p", { class: "soft" }, "Published tests, fetched when you start and kept here. Models may have seen these in training, and the lab asks a sample in its own words: compare your models with each other, not with a leaderboard."), shelf, own(), choices("Questions from each", [["50", 50], ["100", 100], ["300", 300], ["1,000", 1000]], options.count, (v) => { options.count = v; ready(); })]);
    how = drop("t-how", "How they’re asked", "", [choices("Exam", [["60 questions", "quick"], ["150", "standard"], ["360", "long"]], options.size, (v) => { options.size = v; ready(); }), choices("Prompts", lengths, options.sizes, (v) => { options.sizes = v; ready(); }), thinking(options, () => ready()), choices("Times each is timed", [["1", 1], ["3", 3], ["5", 5]], options.reps, (v) => { options.reps = v; })]);
    fill(root, panel.node, el("p", { class: "lead" }, "Raw numbers: how fast each model is, how often it’s right, and how far a smaller build drifts from a bigger one."), el("div", { class: "setup" }, el("div", null, el("h2", null, "Models"), pick.node), el("div", null, el("h2", null, "Tests"), el("div", null, mine, web, how))), goBar(start, note));
    update(); load();
  }
  function update() { if (!root) return; pick.update(); panel.update(); const now = JSON.stringify(lab.state.fetching); if (now !== fetching) { fetching = now; drawShelf(); } ready(); }
  return { id: "standardize", name: "Standardize", tells: () => { const f = Object.values(lab.state.fetching); return f.length ? `Fetching, ${whole(f[0][0])} of ${whole(f[0][1])}` : tellJob("standard", ""); }, open(node) { root = node; build(); }, update };
})();
