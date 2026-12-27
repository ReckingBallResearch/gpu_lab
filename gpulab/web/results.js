// Results: the runs kept, and any of them side by side. One run at a time is in maroon; the rest stay grey behind it.
import { api, ask, attempt, choices, el, fill, gb, hint, hideHint, key, many, readFile, svg, toast, tokens, when, whole } from "/web/ui.js";
import { answersOf } from "/web/custom.js";
import { drop, foldTo } from "/web/parts.js";
import { oneIn, prose } from "/web/replay.js";

const KINDS = [["conversation", "Conversation"], ["code", "Code"], ["story", "Story"]];
const GREY = "#838A8C", MAROON = "#95232D", INK = "#1C1617";
let root, runs = [], picked = [], data = null, focus = null, count = 0;

const quant = (r) => { const m = /STQ-([\d.]+)bpw/i.exec(r.file || "") || /(NVFP4|MXFP\d|IQ\d\w*|Q\d\w*)/i.exec(r.file || ""); return m ? (m[0].startsWith("STQ") ? `STQ ${(+m[1]).toFixed(2)}` : m[1]) : ""; };
const cardsOf = (r) => { const c = r.cards || []; return !c.length ? "Card not known" : c.length > 1 && c.every((x) => x.name === c[0].name) ? `${c.length} x ${c[0].name}` : c.map((x) => x.name).join(", "); };
const label = (r) => { const same = picked.map((id) => runs.find((x) => x.id === id)).filter((x) => x && x.model === r.model); return same.length > 1 ? `${r.model}, run ${r.id}` : r.model; };
const mid = (v) => (v ? v.mid : null);
const color = (r) => (r.id === focus ? MAROON : GREY);
function aim(id) { if (focus !== id) { focus = id; hideHint(); draw(); } }

function ticks(most, n = 4) { const raw = most / n, p = 10 ** Math.floor(Math.log10(raw || 1)), step = [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw); return Array.from({ length: Math.ceil(most / step) + 1 }, (_, i) => +(i * step).toFixed(6)); }
function chart(title, about, width, height, body) { const s = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "group", "aria-label": title }); s.append(...body.flat(3).filter(Boolean)); return el("section", { class: "chart" }, el("h3", null, title), about ? el("p", { class: "soft" }, about) : null, s); }
const text = (x, y, words, attrs) => { const t = svg("text", { x, y, ...attrs }); t.textContent = words; return t; };
const range = (v, unit) => (v && v.n > 1 ? `${whole(v.low)} to ${whole(v.high)} over ${v.n} tries` : `${unit || "One try"}`);

function kindsChart(list, W) {  // writing speed: a panel for each kind of writing, a bar for each run
  const has = list.filter((r) => r.results.speed && r.results.speed.kinds);
  if (!has.length) return null;
  const most = Math.max(...has.flatMap((r) => KINDS.map(([k]) => mid((r.results.speed.kinds[k] || {}).write) || 0))), row = 30, name = Math.min(170, W * 0.32), H = KINDS.length * (has.length * row + 44);
  const x = (v) => name + (v / most) * (W - name - 70), body = [];
  KINDS.forEach(([k, title], p) => {
    const top = p * (has.length * row + 44);
    body.push(text(0, top + 16, title, { class: "on" }));
    has.forEach((r, i) => {
      const v = (r.results.speed.kinds[k] || {}).write, y = top + 28 + i * row;
      if (!v) return;
      const g = svg("g", { class: "mark", tabindex: "0", role: "img" }, svg("rect", { class: "hit", x: 0, y: y - 2, width: W, height: row }), svg("path", { d: `M${name} ${y}H${x(v.mid)}L${Math.max(name, x(v.mid) - 6)} ${y + 20}H${name}Z`, fill: color(r) }),
        text(name - 12, y + 15, label(r).slice(0, 22), { "text-anchor": "end", class: r.id === focus ? "on" : "" }), text(x(v.mid) + 8, y + 15, whole(v.mid), { class: r.id === focus ? "on" : "" }));
      body.push(hint(g, `${whole(v.mid)} tokens a second`, `${label(r)}, ${title.toLowerCase()}. ${range(v)}`)); g.addEventListener("click", () => aim(r.id));
    });
  });
  return chart("Writing speed", "Tokens a second, by what’s being written. Engines that draft ahead guess code more easily than prose.", W, H, body);
}

function contextChart(list, W) {  // writing speed as the prompt grows
  const has = list.filter((r) => ((r.results.speed || {}).ladder || []).some((p) => p.write));
  if (!has.length) return null;
  const sizes = [...new Set(has.flatMap((r) => r.results.speed.ladder.map((p) => p.size)))].sort((a, b) => a - b), H = 330, low = H - 34, high = 16, left = 46, right = W - Math.min(W * 0.5, 26 + 8.8 * Math.max(...has.map((r) => label(r).slice(0, 18).length)));
  const most = Math.max(...has.flatMap((r) => r.results.speed.ladder.map((p) => mid(p.write) || 0))), steps = ticks(most), top = steps[steps.length - 1];
  const x = (s) => (sizes.length < 2 ? (left + right) / 2 : left + 14 + (sizes.indexOf(s) * (right - left - 14)) / (sizes.length - 1)), y = (v) => low - (v / top) * (low - high), body = [];
  for (const t of steps) body.push(svg("line", { class: "grid", x1: left, x2: right, y1: y(t), y2: y(t) }), text(left - 8, y(t) + 5, whole(t), { "text-anchor": "end" }));
  for (const s of sizes) body.push(text(x(s), H - 8, tokens(s), { "text-anchor": "middle" }));
  const ends = [];
  for (const r of [...has].sort((a, b) => (a.id === focus) - (b.id === focus))) {
    const points = r.results.speed.ladder.filter((p) => p.write);
    if (points.length > 1) body.push(svg("polyline", { points: points.map((p) => `${x(p.size)},${y(p.write.mid)}`).join(" "), fill: "none", stroke: color(r), "stroke-width": r.id === focus ? 4 : 2, "stroke-linejoin": "round" }));
    for (const p of points) {
      const g = svg("g", { class: "mark", tabindex: "0", role: "img" }, svg("circle", { class: "hit", cx: x(p.size), cy: y(p.write.mid), r: 13 }), svg("circle", { cx: x(p.size), cy: y(p.write.mid), r: r.id === focus ? 6 : 4.5, fill: color(r), stroke: "#EEF0F0", "stroke-width": 2 }));
      body.push(hint(g, `${whole(p.write.mid)} tokens a second`, `${label(r)} after ${whole(p.prompt_tokens)} tokens. Read at ${whole(mid(p.read))} a second, first word in ${(mid(p.first_s) || 0).toFixed(2)} s`)); g.addEventListener("click", () => aim(r.id));
    }
    const last = points[points.length - 1]; ends.push({ r, x: x(last.size) + 14, y: y(last.write.mid) + 5 });
  }
  ends.sort((a, b) => a.y - b.y).forEach((e, i) => { e.at = i ? Math.max(e.y, ends[i - 1].at + 18) : e.y; });
  const over = Math.max(0, ends[ends.length - 1].at - low); ends.forEach((e) => { e.at -= over; if (Math.abs(e.at - e.y) > 6) body.push(svg("path", { d: `M${e.x - 6} ${e.y - 5}L${e.x + 2} ${e.at - 5}`, stroke: GREY, fill: "none" })); body.push(text(e.x + 5, e.at, label(e.r).slice(0, 18), { class: e.r.id === focus ? "on" : "" })); });
  return chart("Writing speed as the context fills", "Tokens a second, after a prompt of each length.", W, H, body);
}

function tradeChart(list, W) {  // what's given up for speed
  const has = list.filter((r) => r.headlines.exam && r.headlines.speed && r.headlines.speed.write);
  if (has.length < 2) return null;
  const H = 330, left = 52, right = W - 24, low = H - 48, high = 24, fast = ticks(Math.max(...has.map((r) => r.headlines.speed.write))), top = fast[fast.length - 1];
  const worst = Math.min(...has.map((r) => r.headlines.exam.pct)), from = Math.max(0, Math.floor((worst - 5) / 10) * 10), x = (v) => left + (v / top) * (right - left), y = (v) => low - ((v - from) / (100 - from)) * (low - high), body = [];
  for (let t = from; t <= 100; t += from > 60 ? 10 : 20) body.push(svg("line", { class: "grid", x1: left, x2: right, y1: y(t), y2: y(t) }), text(left - 8, y(t) + 5, `${t}%`, { "text-anchor": "end" }));
  for (const t of fast) body.push(text(x(t), low + 22, whole(t), { "text-anchor": "middle" }));
  body.push(text((left + right) / 2, H - 4, "Tokens a second, conversation", { "text-anchor": "middle" }));
  const dots = has.map((r) => ({ r, cx: x(r.headlines.speed.write), cy: y(r.headlines.exam.pct), size: r.id === focus ? 9 : 7 })), placed = dots.map((d) => ({ x: d.cx - d.size - 2, y: d.cy - d.size - 2, w: 2 * d.size + 4, h: 2 * d.size + 4 }));
  for (const { r, cx, cy, size } of dots.sort((a, b) => (b.r.id === focus) - (a.r.id === focus))) {
    const words = label(r).slice(0, 22), w = words.length * (r.id === focus ? 8.8 : 8.2), gap = size + 5;  // beside its dot if there's room, else above or below it, else further off with a line to it
    const tries = [[cx + gap, cy], [cx - gap - w, cy]]; for (const far of [22, 40, 58, 76]) for (const over of [cy - far, cy + far]) tries.push([cx - w / 2, over], [cx + 4, over], [cx - w - 4, over]);
    const clear = ([tx, ty]) => tx >= left && tx + w <= W && ty > 10 && ty < low - 8 && !placed.some((p) => tx < p.x + p.w && p.x < tx + w && ty - 9 < p.y + p.h && p.y < ty + 9);
    const [tx, ty] = tries.find(clear) || tries[0]; placed.push({ x: tx, y: ty - 9, w, h: 18 });
    if (Math.abs(ty - cy) > 30) body.push(svg("line", { x1: cx, y1: cy, x2: Math.min(Math.max(cx, tx), tx + w), y2: ty + (ty > cy ? -9 : 7), stroke: GREY }));
    const g = svg("g", { class: "mark", tabindex: "0", role: "img" }, svg("circle", { class: "hit", cx, cy, r: 15 }), svg("circle", { cx, cy, r: size, fill: color(r), stroke: "#EEF0F0", "stroke-width": 2 }));
    body.push(text(tx, ty + 5, words, { class: r.id === focus ? "on" : "" }), hint(g, `${r.headlines.exam.right} of ${r.headlines.exam.asked} right, ${whole(r.headlines.speed.write)} tokens a second`, label(r))); g.addEventListener("click", () => aim(r.id));
  }
  return chart("Right answers against speed", `Up and to the right is better.${from ? ` The scale starts at ${from}%.` : ""}`, W, H, body);
}

function verdicts() {
  const [base, ...others] = data.runs;
  if (!others.length) return el("p", { class: "answer" }, "Tick another run to compare it with this one.");
  return el("div", { class: "verdicts" }, others.map((r, i) => {
    const a = data.against[i], e = a.exam, d = a.drift, words = [];
    const sets = Object.values(a.benchmarks || {}), told = sets.filter((x) => x.verdict !== "close");
    const head = !e && sets.length ? (told.length ? (told.every((x) => x.verdict === told[0].verdict) ? (told[0].verdict === "worse" ? "Worse" : "Better") : "Mixed") : "Too close to call") : !e ? "No shared exam" : e.verdict === "close" ? "Too close to call" : e.verdict === "worse" ? "Worse" : "Better";
    if (e) {
      const luck = `If the two were equally good, a split like that would come up ${oneIn(e.chance)}.`;
      words.push(`${e.right} of ${e.shared} right, against ${e.reference}. ${e.lost} went wrong that ${label(base)} got, and ${e.won} went right that it missed. ${e.lost + e.won ? luck : ""} ${e.verdict === "close" && e.shared < 360 ? "A longer exam could tell them apart." : ""}`);
    }
    for (const x of Object.values(a.benchmarks || {})) words.push(`${x.name}: ${x.right} of ${x.shared} right, against ${x.reference}, ${x.verdict === "close" ? "too close to call" : x.verdict}.`);
    if (d) words.push(`Its answers stay word for word the same for ${whole(d.until)} ${d.unit} in the middle case; ${d.whole} of ${d.answers} never part.`);
    if (a.faster) words.push(a.faster >= 1 ? `Writes ${a.faster.toFixed(2)} times as fast.` : `Writes at ${Math.round(a.faster * 100)}% of the speed.`);
    return el("div", { class: "verdict" }, el("div", null, el("b", null, label(r)), el("div", { class: "big" }, head)), el("p", null, words.join(" ")), key("Highlight", () => aim(r.id), { "aria-pressed": String(focus === r.id) }));
  }));
}

function figures(list) {  // every figure, for reading and copying
  const mem = (r) => ((r.memory || {}).cards || []).map((c) => (c.peak != null ? c.peak.toFixed(1) : null)).filter(Boolean).join(" + ");
  const rows = [["Build", (r) => r.file || "Not said"], ["Card", cardsOf], ["Engine", (r) => [r.engine, r.kv && `context kept as ${r.kv}`].filter(Boolean).join(", ")], ["Context", (r) => (r.context ? tokens(r.context) : "")],
    ...KINDS.map(([k, t]) => [`${t}, tokens a second`, (r) => whole(mid((((r.results.speed || {}).kinds || {})[k] || {}).write))]), ["Reading, tokens a second", (r) => whole((r.headlines.speed || {}).read)], ["First word", (r) => { const s = (r.headlines.speed || {}).first_s; return s == null ? "" : `${s.toFixed(2)} s`; }],
    ["Exam", (r) => { const h = r.headlines.exam; return h ? `${h.right} of ${h.asked}${h.cut ? `, ${h.cut} cut short` : ""}` : ""; }], ...[...new Map(list.flatMap((r) => Object.entries(r.headlines.benchmarks || {}).map(([id, b]) => [id, b.name])))].map(([id, name]) => [name, (r) => { const b = (r.headlines.benchmarks || {})[id]; return b ? `${b.right} of ${b.asked}${b.cut ? `, ${b.cut} cut short` : ""}` : ""; }]),
    ["Your checks", (r) => { const c = r.headlines.custom; return c && c.asked ? `${c.passed} of ${c.asked}` : ""; }], ["Recall", (r) => { const h = r.headlines.recall; return h ? `${h.found} of ${h.asked}` : ""; }], ["Tool calls", (r) => { const h = r.headlines.tools; return h ? `${h.right} of ${h.asked}` : ""; }],
    ["Several at once, best tokens a second", (r) => whole((r.headlines.together || {}).best)], ["Card memory at its peak, GB", mem], ["Experts in system RAM, GB", (r) => { const v = (r.memory || {}).ram_experts; return v == null ? "" : v.toFixed(1); }], ["Power while working", (r) => { const w = ((r.memory || {}).cards || []).reduce((n, c) => n + (c.watts || 0), 0); return w ? `${whole(w)} W` : ""; }], ["Time to load", (r) => (r.load_s ? `${whole(r.load_s)} s` : "")], ["Thinking", (r) => (r.options || {}).thinking || ""],
    ["Went wrong", (r) => Object.entries(r.results).filter(([, v]) => v.problem).map(([k, v]) => `${k}: ${v.problem}`).join("; ") || r.problem || ""]].filter(([, f]) => list.some((r) => f(r)));
  return el("div", { class: "scroll" }, el("table", null, el("thead", null, el("tr", null, el("th", null, ""), list.map((r, i) => el("th", { scope: "col" }, el("b", { style: { color: INK } }, label(r)), i === 0 && list.length > 1 ? el("small", null, "The others are measured from this") : null)))),
    el("tbody", null, rows.map(([name, f]) => el("tr", null, el("th", { scope: "row" }, name), list.map((r) => el("td", { class: "num wrap" }, f(r))))))));
}

function side() {
  if (!data) return null;
  const list = data.runs, W = Math.max(300, Math.min(680, (root.clientWidth - 80 - 56) / (root.clientWidth > 1080 ? 2 : 1)));
  const charts = [tradeChart(list, W), kindsChart(list, W), contextChart(list, W)].filter(Boolean);
  return [el("section", { style: { display: "grid", gap: "16px" } }, el("h2", null, list.length > 1 ? `Measured from ${label(list[0])}` : label(list[0])), list.some((r) => r.simulated) ? el("p", null, el("span", { class: "tag" }, "Simulated"), " Invented numbers from a pretend machine.") : null, verdicts()),
    charts.length ? el("div", { class: "charts" }, charts) : null, answersOf(list), el("div", null, drop("r-figures", "Every figure", "", figures(list)), everyAnswer(list))];
}

// ---------- every answer: what they were asked and what each said ----------
let reading = "", only = "differ", read = null;
function answerList(box, list) {
  const rows = read.filter((r) => only === "all" || (only === "differ" ? r.differ : !r.right && !r.differ));
  const several = list.length > 1, shown = rows.slice(0, 60);
  fill(box, choices("Show", [...(several ? [["Where they differ", "differ"]] : []), [several ? "All got wrong" : "Wrong", "wrong"], ["All", "all"]], only, (v) => { only = v; answerList(box, list); }), el("p", { class: "soft" }, rows.length > shown.length ? `The first ${shown.length} of ${whole(rows.length)}.` : `${many(rows.length, "question")}.`),
    shown.length ? el("ul", { class: "qa" }, shown.map((r) => el("li", null, el("details", { on: { toggle: (e) => { if (e.target.open && !e.target.dataset.on) { e.target.dataset.on = "1"; e.target.append(el("div", { class: "stack" }, el("pre", null, r.prompt || "Its question isn’t on this computer."), r.want ? el("p", null, el("b", null, "Right answer: "), r.want) : null, el("div", { class: "sheets" }, r.answers.map((a, i) => el("article", { class: "sheet" }, el("h3", { class: "wrap" }, label(list[i])), a ? [el("p", null, el("i", { class: `lamp ${a.right ? "on" : "bad"}` }), a.right ? " Right" : " Wrong", a.cut ? ", cut off: it ran out of room" : ""), el("div", { class: "words" }, a.text ? prose(a.text) : el("p", { class: "soft" }, a.said || "Its words weren’t kept."))] : el("p", { class: "soft" }, "Not asked")))))); } } } },
      el("summary", null, el("span", { class: "marks" }, r.answers.map((a) => el("i", { class: `lamp ${a ? (a.right ? "on" : "bad") : ""}` }))), el("span", { class: "wrap" }, (r.prompt || r.id).replace(/\s+/g, " ").slice(0, 150))))))) : el("p", { class: "answer" }, only === "differ" ? "They got the same ones right and wrong." : "None."));
}
function everyAnswer(list) {
  if (!data.answers || !data.answers.length) return null;
  if (!data.answers.some((a) => a.id === reading)) reading = data.answers[0].id; if (list.length < 2 && only === "differ") only = "wrong";
  const box = el("div", { class: "stack" }), ids = list.map((r) => r.id), get = async () => { const got = await attempt(null, () => api(`/api/answers?ids=${ids}&of=${encodeURIComponent(reading)}`)); if (got && data && String(data.runs.map((r) => r.id)) === String(ids)) { read = got.answers; answerList(box, list); } };
  const node = el("details", { class: "drop every", on: { toggle: (e) => { if (e.target.open) get(); } } }, el("summary", null, el("span", { class: "what" }, "Read the answers"), el("span", { class: "says" }, data.answers.map((a) => a.name).join(", "))), el("div", { class: "stack" }, data.answers.length > 1 ? choices("From", data.answers.map((a) => [a.name, a.id]), reading, (v) => { reading = v; get(); }) : null, box));
  return node;
}

async function pick(id) {
  picked = picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id].slice(-8);
  await compare();
}
async function compare() {
  data = picked.length ? await attempt(null, () => api(`/api/compare?ids=${picked}`)) || null : null;
  if (!picked.includes(focus)) focus = picked[1] || picked[0] || null;
  draw();
}

const right = (r) => [r.headlines.exam ? [`${r.headlines.exam.pct}%`, `of ${r.headlines.exam.asked}, exam`] : null, ...Object.values(r.headlines.benchmarks || {}).map((b) => [`${b.pct}%`, `of ${b.asked}, ${b.name}`]), r.headlines.custom ? [r.headlines.custom.asked ? `${r.headlines.custom.passed} of ${r.headlines.custom.asked}` : "", `${r.headlines.custom.name}`] : null].filter(Boolean);
function kept() {
  if (!runs.length) return el("p", { class: "answer" }, "Nothing here yet. Runs show up as tests finish, and you can bring in someone else’s.");
  return el("div", { class: "scroll" }, el("table", null, el("thead", null, el("tr", null, ["", "Model", "Card", "Right", "Tokens a second", "When", ""].map((t, i) => el("th", { class: i === 3 || i === 4 ? "n" : "" }, t)))),
    el("tbody", null, runs.map((r) => el("tr", null, el("td", null, el("input", { type: "checkbox", checked: picked.includes(r.id), "aria-label": `Compare ${r.model}, run ${r.id}`, on: { change: () => pick(r.id) } })),
      el("th", { scope: "row", class: "wrap" }, r.model, " ", r.simulated ? el("span", { class: "tag" }, "Simulated") : null, r.origin ? el("span", { class: "tag" }, "Brought in") : null, el("small", null, [quant(r), r.status === "done" ? "" : r.status === "running" ? "running now" : r.status, r.note].filter(Boolean).join(", "))),
      el("td", null, cardsOf(r), el("small", null, r.origin ? "" : r.machine)), el("td", { class: "n" }, right(r).map(([pct, of]) => el("div", null, pct, el("small", null, of)))), el("td", { class: "n" }, whole((r.headlines.speed || {}).write)), el("td", null, when(r.at)),
      el("td", null, el("div", { class: "keys" }, key("Note", () => note(r)), key("Delete", (e) => remove(e, r), { disabled: r.status === "running" }))))))));
}
async function note(r) { const said = await ask(`A note for ${r.model}, run ${r.id}. It stays here: exports leave it out.`, "Save note", r.note); if (said != null) { await attempt(null, () => api(`/api/runs/${r.id}`, { note: said })); load(); } }
async function remove(e, r) { if (!await ask(`Delete run ${r.id}, ${r.model}? Its answers and figures go with it.`, "Delete run")) return; await attempt(e.target, () => api(`/api/runs/${r.id}`, undefined, "DELETE"), "Deleted"); picked = picked.filter((x) => x !== r.id); await load(); compare(); }

function draw() {
  if (!root) return;
  const bring = () => readFile(".json,application/json", async (raw) => { const got = await api("/api/import", { runs: Array.isArray(raw) ? raw : [raw] }); toast(`Brought in ${many(got.added, "run")}`); load(); });
  const which = picked.length ? `&ids=${picked}` : "", saves = [["JSON", "json"], ["Spreadsheet", "csv"], ["Markdown", "md"]];
  root.replaceChildren(...[drop("r-runs", "Runs", picked.length ? `${many(runs.length, "run")}, ${picked.length} ticked` : many(runs.length, "run"), [runs.length && !picked.length ? el("p", { class: "answer" }, "Tick runs to compare them. The first one ticked is what the others are measured from.") : null, kept(), el("div", { class: "keys" }, runs.length ? el("span", { style: { "margin-right": "8px" } }, picked.length ? `Save ${many(picked.length, "ticked run")} as` : "Save every run as") : null, runs.length ? saves.map(([t, k]) => key(t, () => { location.href = `/api/export?as=${k}${which}`; })) : null, key("Bring in someone’s run", bring)),
      runs.length ? el("p", { class: "soft" }, "A saved run has the results and the cards’ names. It leaves out your machines’ names, your notes, your own prompts and what the models wrote.") : null], true, true), side()].flat().filter(Boolean));
}
async function load() { const got = await attempt(null, () => api("/api/runs")); if (got) { runs = got.runs; count = runs.length; } draw(); }

let resizing = 0;
addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(() => { if (root && root.isConnected && data) draw(); }, 200); });
export const Results = {
  id: "results", name: "Results", tells: () => (count ? `${many(count, "run")} kept` : "Nothing tested yet"),
  async open(node) { root = node; await load(); if (picked.length) compare(); },
  async refresh() { if (root) { await load(); } else { try { count = (await api("/api/runs")).runs.length; } catch { /* the frame says so */ } } },
  update() {},
  async show(ids) { picked = ids; foldTo("r-runs", false); if (root) await compare(); },
};
