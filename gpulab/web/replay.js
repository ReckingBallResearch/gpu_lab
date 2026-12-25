// A SydeBy match: two answers either side of the crack, while they're written, while they're judged, and played back.
// The page a match is saved as runs this same code, so it asks nobody for anything.
import { el, fill, jagged, key, many, tokens, whole } from "/web/ui.js";

// ---------- words, laid out ----------
function inline(text) {
  const out = []; let last = 0;
  for (const m of text.matchAll(/`([^`\n]+)`|\*\*([^*\n]+)\*\*/g)) { out.push(text.slice(last, m.index), m[1] != null ? el("code", null, m[1]) : el("b", null, m[2])); last = m.index + m[0].length; }
  return [...out, text.slice(last)];
}
const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
export function prose(text) {  // the few marks models use, made into elements; anything else stays as it was written
  const lines = text.replace(/\s+$/, "").split("\n"), out = []; let words = [], items = null;
  const close = () => { if (words.length) out.push(el("p", null, words.flatMap((w, i) => (i ? [el("br"), ...inline(w)] : inline(w))))); words = []; items = null; };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i], item = /^\s*(?:[-*•]|(\d+)[.)])\s+(.*)/.exec(line);
    if (/^\s*```/.test(line)) { close(); const code = []; while (++i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i]); out.push(el("pre", null, code.join("\n"))); }
    else if (/^\s*\|/.test(line) && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1] || "")) {
      close(); const rows = []; const head = cells(line); i += 1; while (/^\s*\|/.test(lines[i + 1] || "")) rows.push(cells(lines[++i]));
      out.push(el("div", { class: "scroll" }, el("table", null, el("thead", null, el("tr", null, head.map((c) => el("th", null, inline(c))))), el("tbody", null, rows.map((r) => el("tr", null, r.map((c) => el("td", null, inline(c)))))))));
    } else if (/^#{1,6}\s/.test(line)) { close(); out.push(el("p", { class: "hd" }, inline(line.replace(/^#+\s+/, "")))); }
    else if (item) { if (!items) { close(); items = el("ul", { class: "said" }); out.push(items); } items.append(el("li", null, el("span", { class: "num" }, item[1] ? `${item[1]}.` : ""), el("span", null, inline(item[2])))); }
    else if (!line.trim()) close(); else { if (items) items = null; words.push(line); }
  }
  close(); return out;
}

// ---------- checks, in words ----------
export const CHECKS = { has: "Has this text", any: "Has any of these", lacks: "Doesn’t have this text", exact: "Is exactly this", number: "Ends on this number", letter: "Picks this letter", json: "Is JSON with these keys", least: "At least this many words", most: "At most this many words", sentences: "At most this many sentences", calls: "Uses any of these tools", alone: "Uses no tool" };
const SAID = { has: (v) => `Has “${v}”`, any: (v) => `Has one of: ${v}`, lacks: (v) => `Doesn’t have “${v}”`, exact: (v) => `Is “${v}”`, number: (v) => `Ends on ${v}`, letter: (v) => `Picks ${v}`, json: (v) => (v ? `Is JSON with ${v}` : "Is JSON"), least: (v) => `${v} words or more`, most: (v) => `${v} words or fewer`, sentences: (v) => (v === 1 ? "One sentence" : `${v} sentences or fewer`), calls: (v) => `Uses ${v.replace(/, /g, " or ")}`, alone: () => "Uses no tool" };
export const checkList = (checks, passed) => el("ul", { class: "checks" }, checks.map((c, i) => { const ok = passed && passed[i]; return el("li", null, el("i", { class: `lamp ${passed ? (ok ? "on" : "bad") : ""}` }), el("span", { class: "wrap" }, SAID[c.kind](c.value), passed && !ok ? el("b", null, ", missed") : null)); }));
export const oneIn = (p) => (p < 0.0001 ? "less than 1 time in 10,000" : p > 0.995 ? "every time" : p < 0.1 ? `about 1 time in ${whole(1 / p)}` : `${Math.round(p * 100)} times in 100`);
export const facts = (a) => [a.write ? `${whole(a.write)} tokens a second` : "", a.first_s != null ? `first word in ${a.first_s.toFixed(2)} s` : "", a.seconds != null ? `done in ${a.seconds.toFixed(1)} s` : "", a.tokens ? many(a.tokens, "token") : ""].filter(Boolean).join(", ");

// ---------- the match ----------
const SPEEDS = [1, 2, 4, 8], PICKS = ["left", "right"];
const cardOf = (s) => (s.cards || []).map((c) => `${c.name}${c.number ? `, card ${c.number}` : ""}${c.total ? ` (${whole(c.total)} GB)` : ""}`).join(" + ");

export function bout(root, first, { vote, reveal, more } = {}) {
  let match = first, job = null, at = 0, follow = true, speed = 1, play = null, frame = 0, drawn = 0;
  const top = el("div", { class: "bout-top" }), strip = el("div", { class: "keys strip", role: "group", "aria-label": "Prompts" }), asked = el("div", { class: "asked" }), judge = el("div", { class: "judge" }), bar = el("div", { class: "keys playbar" }), tally = el("div", { class: "tally" });
  const panes = [0, 1].map(() => { const p = { name: el("h3", null), clock: el("span", { class: "num soft" }), body: el("div", { class: "words" }), foot: el("div", { class: "foot" }) }; p.box = el("article", { class: "pane" }, el("div", { class: "split" }, p.name, p.clock), p.body, p.foot); return p; });
  root.classList.add("bout"); fill(root, top, strip, asked, el("div", { class: "two" }, panes[0].box, el("div", { class: "crack" }, jagged()), panes[1].box), judge, bar, tally);

  const n = () => match.rungs.length, blind = () => !match.revealed;
  const places = (r) => (r.order ? [r.order.indexOf(0), r.order.indexOf(1)] : [0, 1]);  // once the names are out, each model keeps its side
  const answers = (r) => places(r).map((p) => r.answers[p]);
  const names = () => (blind() ? ["Left", "Right"] : match.sides.map((s, i) => (match.sides[0].model === match.sides[1].model ? `${s.model} on ${s.machine || (i ? "the second" : "the first")}` : s.model)));
  const chosen = (r) => (r.vote === "left" || r.vote === "right" ? places(r).indexOf(PICKS.indexOf(r.vote)) : null);
  const ended = (a) => (a && a.beat && a.beat.length ? a.beat[a.beat.length - 1][0] : 0);
  const canPlay = (r) => answers(r).every((a) => a && a.beat) && answers(r).some((a) => ended(a));

  function upto(a, t) {  // how much of it was there after t milliseconds
    const beat = a.beat || []; let seen = 0, was = 0, to = null;
    for (const b of beat) { if (b[0] > t) { to = b; break; } [was, seen] = b; }
    if (!to) return a.text; if (!seen && !was) return "";
    return a.text.slice(0, Math.round(seen + ((to[1] - seen) * (t - was)) / Math.max(1, to[0] - was)));
  }
  function words(p, text, live) { const low = p.body.scrollHeight - p.body.scrollTop - p.body.clientHeight < 60; fill(p.body, prose(text)); if (live && low) p.body.scrollTop = p.body.scrollHeight; }
  function drawPanes() {
    const r = match.rungs[at], both = answers(r), who = names(), won = chosen(r);
    panes.forEach((p, i) => {
      const a = both[i], live = job && job.live && job.rung === at + 1 ? job.live[i] : null;
      fill(p.name, who[i], !blind() && won === i ? el("span", { class: "won" }, "Picked") : null); p.clock.textContent = ""; fill(p.foot);
      if (play && a) { const t = Math.min(play.t, ended(a)); p.clock.textContent = `${(t / 1000).toFixed(1)} s`; words(p, a.problem ? "" : upto(a, play.t), true); if (play.t < ended(a)) return; }
      else if (a) words(p, a.text);
      else if (live) { p.clock.textContent = `${live.seconds.toFixed(1)} s`; if (live.text) words(p, live.text, true); else fill(p.body, el("p", { class: "soft" }, live.thinking ? "Thinking" : "Reading")); return; }
      else { fill(p.body, el("p", { class: "soft" }, job ? (blind() ? "Answers show here once both are in." : "Its turn is coming.") : "No answer: the match ended before this one.")); return; }
      if (a.problem) fill(p.body, el("p", { class: "fault-note" }, a.problem)); else if (!a.text) fill(p.body, el("p", { class: "soft" }, "It said nothing."));
      fill(p.foot, blind() ? null : el("p", { class: "num" }, facts(a)), a.used && a.used.length ? el("p", null, `Used ${[...new Set(a.used)].join(", ")}`) : null, a.cut ? el("p", null, el("span", { class: "tag" }, "Cut off: it ran out of room")) : null, r.checks.length ? checkList(r.checks, a.passed) : null);
    });
  }
  function drawBar() {
    const r = match.rungs[at];
    fill(bar, canPlay(r) ? [play ? key("Stop playing", stop, { class: "key dark" }) : [key("Play it back", () => start(false), { class: "key dark" }), n() > 1 ? key("Play them all", () => start(true)) : null], SPEEDS.map((s) => key(s === 1 ? "True speed" : `${s} times`, () => { speed = s; drawBar(); }, { "aria-pressed": String(speed === s) }))] : null,
      key(root.classList.contains("stage") ? "Leave full view" : "Fill the window", () => { stage(!root.classList.contains("stage")); }), more && !play ? more(match) : null);
  }
  function drawJudge() {
    const r = match.rungs[at], both = r.answers.every(Boolean), who = names(), done = match.rungs.filter((x) => x.vote != null).length, can = match.rungs.filter((x) => x.answers.every(Boolean)).length;
    const shut = !vote || (match.options.blind && match.revealed);
    const mine = chosen(r), pick = (value) => async () => { const next = await vote(at, value); if (!next) return; match = next; const left = match.rungs.findIndex((x, i) => i > at && x.vote == null && x.answers.every(Boolean)); if (match.options.blind && left > 0) at = left; draw(); };
    const side = (i) => PICKS[places(r)[i]];
    judge.hidden = shut || !both; if (judge.hidden) return;
    fill(judge, el("div", { class: "split" }, el("h3", null, "Which is better?"), el("span", { class: "soft" }, `${done} of ${can} judged`)), el("div", { class: "keys" }, [0, 1].map((i) => key(who[i], pick(side(i)), { "aria-pressed": String(mine === i), class: "key large" })), key("A tie", pick("tie"), { "aria-pressed": String(r.vote === "tie"), class: "key large" }), key("Neither will do", pick("neither"), { "aria-pressed": String(r.vote === "neither"), class: "key large" })),
      blind() && !job && reveal ? el("div", null, key("Show who’s who", async () => { const next = await reveal(done, can); if (next) { match = next; draw(); } }, { class: done >= can ? "key go large" : "key" })) : null);
  }
  function drawTally() {
    const t = match.tally; tally.hidden = !t || blind() || !!job; if (tally.hidden) return;
    const who = names(), total = t.votes[0] + t.votes[1], lead = t.votes[1] > t.votes[0] ? 1 : 0, others = [t.ties ? many(t.ties, "tie") : "", t.neither ? `neither ${t.neither === 1 ? "once" : `${t.neither} times`}` : ""].filter(Boolean).join(", ");
    const said = !t.voted ? "" : !total ? "No side was picked." : t.votes[0] === t.votes[1] ? `Level: each was picked ${many(t.votes[0], "time")}.` : `${who[lead]} was picked ${t.votes[lead]} of ${total} times. If the two were equally good, a split that uneven would come up ${oneIn(t.chance)}${t.called == null ? ", so it’s too close to call" : ""}.`;
    const row = (name, f) => { const got = [0, 1].map(f); return got.some((x) => x !== "" && x != null) ? el("tr", null, el("th", { scope: "row" }, name), got.map((x) => el("td", { class: "num wrap" }, x))) : null; }, s = match.sides;
    fill(tally, el("h2", null, t.voted ? (t.called != null ? `${who[t.called]} is better` : total ? "Too close to call" : "Judged") : "How they did"), said ? el("p", { class: "answer" }, said, others ? ` Also ${others}.` : "") : null,
      el("div", { class: "scroll" }, el("table", null, el("thead", null, el("tr", null, el("th", null, ""), who.map((w) => el("th", { scope: "col" }, el("b", null, w))))), el("tbody", null,
        t.voted ? row("Picked", (i) => String(t.votes[i])) : null, row("Checks passed", (i) => (t.asked[i] ? `${t.passed[i]} of ${t.asked[i]}` : "")), row("Tokens a second, middle prompt", (i) => whole(t.write[i])), row("First word, middle prompt", (i) => (t.first_s[i] == null ? "" : `${t.first_s[i].toFixed(2)} s`)), row("All of it", (i) => (t.seconds[i] ? `${t.seconds[i].toFixed(1)} s` : "")),
        row("Build", (i) => s[i].file || ""), row("Card", (i) => cardOf(s[i])), row("Engine", (i) => [s[i].engine, s[i].kv && `context kept as ${s[i].kv}`].filter(Boolean).join(", ")), row("Context", (i) => (s[i].context ? tokens(s[i].context) : ""))))),
      el("p", { class: "soft" }, `${match.mode === "turns" ? "They took turns, since both couldn’t stay loaded at once. Played back, both start together." : "Both were asked at the same moment."} Same words, seed and settings: thinking ${match.options.thinking}, temperature ${match.options.temperature}, up to ${whole(match.options.room)} tokens.${t.asked[0] ? " Checks see only what can be counted, not which answer is better." : ""}`));
  }
  function draw() {
    const r = match.rungs[at];
    fill(top, el("h2", null, match.ladder.name), match.simulated ? el("span", { class: "tag" }, "Simulated") : null, match.voice ? el("span", null, `As ${match.voice}`) : null, job && blind() ? el("span", null, "Blind") : null);
    fill(strip, match.rungs.map((x, i) => key(String(i + 1), () => { stop(); at = i; follow = !!job && job.rung === i + 1; draw(); }, { "aria-pressed": String(i === at), "aria-label": `Prompt ${i + 1}, ${x.name}${x.vote != null ? ", judged" : ""}`, class: `key ${x.vote != null ? "judged" : ""} ${x.answers.every(Boolean) ? "" : "empty"}` })));
    fill(asked, el("h3", null, r.name), r.task.trim() !== r.name.trim() ? el("p", { class: "wrap" }, r.task) : null, r.shape ? el("p", { class: "soft wrap" }, r.shape) : null, r.source ? el("details", null, el("summary", null, "What it had to work from"), el("pre", null, r.source)) : null);
    if (match.problem) asked.append(el("p", { class: "fault-note" }, match.problem));
    drawPanes(); drawJudge(); drawBar(); drawTally();
  }
  function tick(now) {
    if (!play) return;
    play.t += (now - play.last) * speed; play.last = now;
    const both = answers(match.rungs[at]), end = Math.max(...both.map(ended));
    if (now - drawn > 30) { drawn = now; drawPanes(); }
    if (play.t >= end + (play.all ? 1800 * speed : 0)) {
      if (play.all && at < n() - 1) { let next = at + 1; while (next < n() && !canPlay(match.rungs[next])) next += 1; if (next < n()) { at = next; play.t = 0; const keep = play; draw(); play = keep; frame = requestAnimationFrame(tick); return; } }
      stop(); return;
    }
    frame = requestAnimationFrame(tick);
  }
  function start(all) { cancelAnimationFrame(frame); play = { t: 0, last: performance.now(), all }; if (all) at = Math.max(0, match.rungs.findIndex(canPlay)); draw(); frame = requestAnimationFrame(tick); }
  function stop() { cancelAnimationFrame(frame); if (play) { play = null; draw(); } }
  function stage(on) { root.classList.toggle("stage", on); document.documentElement.classList.toggle("staged", on); drawBar(); }
  const keysOf = (e) => { if (!root.isConnected) { removeEventListener("keydown", keysOf); return; } if (e.key === "Escape" && root.classList.contains("stage")) stage(false); };
  addEventListener("keydown", keysOf);
  draw();
  return {
    set(next, now) { match = next; const was = job; job = now; if (job && follow && job.rung) at = Math.min(n(), job.rung) - 1; if (was && !job && match.options.blind) at = Math.max(0, match.rungs.findIndex((r) => r.vote == null && r.answers.every(Boolean))); if (!play) draw(); },
    beat(now) { job = now; if (follow && job.rung && job.rung - 1 !== at) { at = job.rung - 1; draw(); } else if (!play && job.rung === at + 1) drawPanes(); },
    end() { stop(); stage(false); },
  };
}
export const replay = (root, match) => bout(root, match);
