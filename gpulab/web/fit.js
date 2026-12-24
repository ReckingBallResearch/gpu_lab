// Fit: each build of a model laid out against a card. Left of the crack is the card, right of it system RAM.
import { api, attempt, el, gb, GIB, hint, key, svg, tokens } from "/web/ui.js";

const chosen = { card: null, name: "", context: 32768, kv: "int8" };
const CONTEXTS = [8192, 32768, 65536, 131072, 262144, 1048576];
let root, state, shown, looked = null;

export function short(p) {  // a build's name within its family
  const stq = /STQ-([\d.]+)bpw/i.exec(p.file);
  return stq ? `STQ ${(+stq[1]).toFixed(2)}` : p.quant || p.file.replace(/\.(basalt|gguf)$/, "");
}

function cards() {  // the cards on hand, then common sizes
  const own = [];
  for (const m of state.machines) {
    const has = (m.now.cards || []).filter((c) => c.total);
    has.forEach((c, i) => own.push({ gib: c.total, name: `${m.name}${has.length > 1 ? `, card ${i + 1}` : ""}` }));
  }
  const seen = new Set(), few = own.filter((c) => { const k = `${c.name}`; if (seen.has(k)) return false; seen.add(k); return true; });
  return [few, (shown ? shown.sizes : [6, 8, 10, 12, 16, 24, 32, 48, 96]).map((g) => ({ gib: g, name: `${g} GB` }))];
}

function jagged() {  // the crack: the same every time, so it doesn't jump about as figures change
  let x = 8, seed = 7; const left = [], right = [];
  for (let y = 0; y <= 100; y += 4) {
    seed = (seed * 48271) % 2147483647; x = 8 + ((seed % 100) / 100 - 0.5) * 11;
    const w = 1.2 + ((seed >> 8) % 100) / 45;
    left.push(`${(x - w).toFixed(1)},${y}`); right.unshift(`${(x + w).toFixed(1)},${y}`);
  }
  return svg("svg", { viewBox: "0 0 16 100", preserveAspectRatio: "none", "aria-hidden": "true" }, svg("polygon", { points: [...left, ...right].join(" "), fill: "#150F10" }));
}

function says(f) {
  if (f.verdict === "fits") return ["Fits whole", `${gb(f.free)} free`];
  if (f.verdict === "spills") return ["Runs, partly in RAM", `${gb(f.spill)} of experts in RAM`];
  return ["Doesn’t fit", `needs about ${gb(f.need)}`];
}

function bar(f, scale, cutName) {
  const box = el("div", { class: "bar", style: { "--at": `${(100 * shown.card) / scale}%` } }), pct = (n) => (100 * n) / scale;
  let at = 0;
  const parts = [[f.fixed, "fixed", "The same in every size"], [f.context, "kv", `${tokens(f.tokens)} of context`], [f.cut, "cutpart", `${cutName} on the card`]];
  for (const [size, cls, label] of parts) {
    if (size > 0) box.append(hint(el("i", { class: cls, tabindex: "0", role: "img", style: { left: `${pct(at)}%`, width: `calc(${pct(size)}% - 2px)` } }), gb(size), label));
    at += size;
  }
  const from = Math.max(at, shown.card);  // what doesn't fit starts at the crack
  if (f.spill > 0) box.append(hint(el("i", { class: f.verdict === "no" ? "over" : "spill", tabindex: "0", role: "img", style: { left: `calc(${pct(from)}% + 5px)`, width: `${pct(f.spill)}%` } }), gb(f.spill), f.verdict === "no" ? "Too much for the card" : `${cutName} in system RAM`));
  return box;
}

function best(packs) {  // the least lost of those that fit whole; if none does, the one that spills least
  const lost = (p) => (p.kld == null ? 9 : p.kld), fits = packs.filter((p) => p.fit.verdict === "fits"), spills = packs.filter((p) => p.fit.verdict === "spills");
  return fits.sort((a, b) => lost(a) - lost(b))[0] || spills.sort((a, b) => a.fit.spill - b.fit.spill)[0] || null;
}

function family(f, packs, scale) {
  const top = best([...packs]), rows = packs.sort((a, b) => (a.bpw || 99) - (b.bpw || 99) || a.bytes - b.bytes), n = rows.length + 1;
  const name = top && short(top), card = chosen.name.endsWith("GB") ? `a ${chosen.name} card` : chosen.name;
  const answer = !top ? `No build of it fits ${card} with ${tokens(shown.context)} of context.`
    : top.fit.verdict === "fits" ? `${name} is the best that fits whole on ${card} with ${tokens(shown.context)} of context.`
    : `None fits whole on ${card} with ${tokens(shown.context)} of context. ${name} comes closest, with ${gb(top.fit.spill)} in system RAM.`;
  const zones = el("div", { class: "zones", style: { "grid-row": `2 / ${n + 2}` } }, el("div", { class: "ram", style: { left: `${(100 * shown.card) / scale}%` } }));
  const crack = jagged(); crack.style.left = `${(100 * shown.card) / scale}%`; zones.append(crack);
  const grid = el("div", { class: "ladder" }, el("span", { class: "th", style: { "grid-column": "1", "grid-row": "1" } }, "Build"),
    el("span", { class: "th", style: { "grid-column": "2", "grid-row": "1" } }, `The card, ${gb(shown.card)}, then system RAM past the crack`), el("span", { class: "th", style: { "grid-column": "3", "grid-row": "1" } }, "On this card"),
    el("span", { class: "th q right", style: { "grid-column": "4", "grid-row": "1" } }, "Loss (KLD)"), el("span", { class: "th q right", style: { "grid-column": "5", "grid-row": "1" } }, "Same next word"), zones);
  rows.forEach((p, i) => {
    const [head, more] = says(p.fit), at = { "grid-row": String(i + 2) };
    const line = el("div", { class: `rung${p === top ? " best" : ""}` }, el("div", { class: "name", style: at, title: p.file }, el("b", null, short(p)), el("small", null, p.where.length ? `On ${p.where.join(", ")}` : p.tier ? `Made for ${p.tier}` : "")),
      bar(p.fit, scale, f.cut_name), el("div", { class: "says", style: at }, head, el("small", null, more), p.kld == null ? "" : el("small", { class: "loss" }, `Loss ${p.kld.toFixed(3)}`)),
      el("div", { class: "q num", style: at }, p.kld == null ? "" : p.kld.toFixed(3)), el("div", { class: "q num", style: at }, p.top1 == null ? "" : `${p.top1.toFixed(1)}%`));
    line.children[1].style.gridRow = String(i + 2);
    grid.append(line);
  });
  return el("section", null, el("h2", null, f.name), el("p", { class: "answer", style: { "margin-top": "8px" } }, answer), grid,
    el("details", { style: { "margin-top": "16px" } }, el("summary", null, "How this is worked out"), (rows[0].fit.notes || []).map((t) => el("p", null, t)),
      f.sources && f.sources.length ? el("p", null, "Loss and sizes are published figures, not the lab’s: ", f.sources.map((s, i) => [i ? ", " : "", el("a", { href: s, target: "_blank", rel: "noreferrer" }, s.split("/").pop().split("#")[0])]), ".") : null));
}

const legend = () => el("div", { class: "legend" }, [["fixed", "The same in every size"], ["kv", "Context"], ["cutpart", "The part cut to size"], ["spill", "Runs from system RAM"], ["over", "Too much for the card"]]
  .map(([cls, text]) => el("span", null, el("i", { class: cls }), text)));

function inspected() {
  if (!looked) return null;
  return el("div", { style: { display: "grid", gap: "0" } }, looked.packs.map((p) => {
    const parts = Object.entries(p.sections).sort((a, b) => b[1] - a[1]).filter(([, b]) => b > GIB / 20).slice(0, 6), [head, more] = says(p.fit);
    return el("div", { class: "verdict" }, el("div", null, el("b", null, head), el("div", { class: "soft" }, `${more}${p.fit.sure === "rough" ? ", roughly" : ""}`)),
      el("div", { class: "wrap" }, el("b", null, p.file), el("div", { class: "soft" }, parts.length ? parts.map(([n, b]) => `${n} ${gb(b / GIB)}`).join(", ") : "Only its size is read")), el("span", { class: "num" }, gb(p.bytes / GIB)));
  }), looked.problems.map((t) => el("p", { class: "fault-note" }, t)));
}

function draw() {
  if (!shown) return;
  const [own, sizes] = cards(), pick = (c) => () => { chosen.card = c.gib; chosen.name = c.name; refresh(); };
  const choice = (c) => key(c.name, pick(c), { "aria-pressed": String(chosen.name === c.name) });
  const controls = el("div", { class: "controls" }, own.length ? el("div", { class: "field" }, el("span", null, "Your cards"), el("div", { class: "keys" }, own.map(choice))) : null,
    el("div", { class: "field" }, el("span", null, own.length ? "Or any card of" : "A card of"), el("div", { class: "keys" }, sizes.map(choice))),
    el("div", { class: "field" }, el("span", null, "Tokens of context"), el("div", { class: "keys" }, CONTEXTS.map((c) => key(tokens(c), () => { chosen.context = c; refresh(); }, { "aria-pressed": String(chosen.context === c) })))),
    el("div", { class: "field" }, el("span", null, "Context kept as"), el("div", { class: "keys" }, ["nvfp4", "int8", "fp16"].map((k) => key(k, () => { chosen.kv = k; refresh(); }, { "aria-pressed": String(chosen.kv === k) })))));
  const scale = Math.max(shown.card, ...shown.packs.map((p) => (p.fit.spill > 0 ? shown.card + p.fit.spill : 0))) * 1.05;
  const groups = shown.families.map((f) => [f, shown.packs.filter((p) => p.family === f.id)]);
  const others = shown.packs.filter((p) => !p.family);
  if (others.length) groups.push([{ name: "Other files on your machines", cut_name: "Weights", sources: [] }, others]);
  const where = el("input", { id: "where", placeholder: "owner/name, or its address", value: looked ? looked.where : "", autocomplete: "off", spellcheck: "false" });
  const look = el("form", { class: "form", on: { submit: (e) => { e.preventDefault(); const b = e.target.querySelector(".key"); attempt(b, async () => { const basis = { where: where.value.trim(), card: shown.card, context: shown.context, kv: shown.kv }; looked = { ...basis, ...await api("/api/packs/inspect", basis) }; draw(); }); } } },
    el("div", { class: "field" }, el("label", { for: "where" }, "Look inside a model on Hugging Face before downloading it"), el("small", null, "Reads the first 64 KB of each .basalt file, which lists everything in it. This is the only thing the lab asks the internet for."), el("div", { style: { display: "flex", gap: "8px" } }, where, el("button", { class: "key dark" }, "Look inside"))), looked && looked.packs.length ? el("p", { class: "soft" }, `Laid on a card of ${gb(looked.card)} with ${tokens(looked.context)} of context kept as ${looked.kv}.${["card", "context", "kv"].some((k) => looked[k] !== shown[k]) ? " Look inside again for what’s chosen now." : ""}`) : null, inspected());
  root.replaceChildren(controls, legend(), ...groups.filter(([, p]) => p.length).map(([f, p]) => family(f, p, scale)), ...shown.problems.map((t) => el("p", { class: "fault-note" }, t)), look,
    el("p", { class: "soft" }, `An estimate to choose by: a test run measures the real thing. GB here means GiB, as nvidia-smi counts. ${shown.note}`));
}

async function refresh() {
  shown = await attempt(null, () => api(`/api/packs?card=${chosen.card}&context=${chosen.context}&kv=${chosen.kv}`)) || shown;
  draw();
}
export const Fit = {
  id: "fit", name: "Fit", tells: (s) => { const n = s.machines.flatMap((m) => m.now.cards || []).filter((c) => c.total).length; return n ? `Which build suits ${n === 1 ? "your card" : `each of your ${n} cards`}` : "Which build of a model suits a card"; },
  open(node, s) { root = node; state = s; if (!chosen.card) { const [own] = cards(), c = own[0] || { gib: 16, name: "16 GB" }; chosen.card = c.gib; chosen.name = c.name; } refresh(); },
  update(s) { state = s; },
};
