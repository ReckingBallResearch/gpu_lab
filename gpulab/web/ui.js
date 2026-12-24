// Small helpers. Everything from a server or a file is put on the page as text, never as HTML.
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "on") for (const [name, run] of Object.entries(v)) node.addEventListener(name, run);
    else if (k === "style") for (const [name, value] of Object.entries(v)) node.style.setProperty(name, value);
    else if (k === "value" || k === "checked") node[k] = v;
    else node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...children.flat(3).filter((c) => c != null && c !== false && c !== "").map((c) => (c instanceof Node ? c : String(c))));
  return node;
}
export function svg(tag, attrs, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v != null) node.setAttribute(k, v);
  node.append(...children.flat(3).filter((c) => c != null));
  return node;
}
export const fill = (node, ...children) => node.replaceChildren(...children.flat(3).filter((c) => c != null && c !== false && c !== ""));
export const key = (text, run, attrs) => el("button", { type: "button", class: "key", on: { click: run }, ...attrs }, text);

export class NeedsToken extends Error {}
export async function api(path, body, method) {
  let response;
  try {
    response = await fetch(path, body === undefined && !method ? {} : { method: method || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  } catch { throw new Error("The lab isn’t answering. Is gpulab still running?"); }
  const got = await response.json().catch(() => ({}));
  if (response.status === 401) throw new NeedsToken(got.error);
  if (!response.ok) throw new Error(got.error || `The lab answered HTTP ${response.status}`);
  return got;
}

// Asking, inside the page: resolves to what was typed (or true), or null when it's put off.
export function ask(question, yes, typed) {
  return new Promise((done) => {
    const input = typed == null ? null : el("input", { value: typed, "aria-label": question, maxlength: "500" });
    const box = el("dialog", { on: { close: () => { box.remove(); done(box.returnValue === "yes" ? (input ? input.value : true) : null); } } },
      el("form", { method: "dialog" }, el("p", null, question), input, el("div", { class: "keys" }, el("button", { class: "key go", value: "yes" }, yes), el("button", { class: "key", value: "no", type: "button", on: { click: () => box.close("no") } }, "Cancel"))));
    document.body.append(box); box.showModal();
  });
}

let fading = 0;
export function toast(text, bad) {
  const box = document.getElementById("toast");
  box.textContent = text; box.className = bad ? "on bad" : "on";
  clearTimeout(fading); fading = setTimeout(() => { box.className = bad ? "bad" : ""; }, bad ? 8000 : 3500);
}
export async function attempt(button, work, done) {  // runs `work` with its button off, and says how it went
  if (button) button.disabled = true;
  try { const got = await work(); if (done) toast(done); return got; }
  catch (error) { toast(error.message, true); return undefined; }
  finally { if (button) button.disabled = false; }
}

const tip = document.getElementById("tip");
export function hint(node, value, label) {  // what a mark is, on hover and on keyboard focus
  const show = (x, y) => {
    tip.replaceChildren(el("b", null, value), label || ""); tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, x + 14))}px`; tip.style.top = `${y - h - 12 < 4 ? y + 18 : y - h - 12}px`;
  };
  node.addEventListener("pointermove", (e) => show(e.clientX, e.clientY));
  node.addEventListener("focus", () => { const r = node.getBoundingClientRect(); show(r.left + r.width / 2, r.top); });
  for (const name of ["pointerleave", "blur"]) node.addEventListener(name, () => { tip.hidden = true; });
  node.setAttribute("aria-label", `${label ? label + ": " : ""}${value}`);
  return node;
}
export const hideHint = () => { tip.hidden = true; };

export const GIB = 2 ** 30;
export const gb = (n, places = 1) => (n == null ? "?" : `${n.toFixed(places)} GB`);
export const whole = (n) => (n == null ? "" : Math.round(n).toLocaleString("en-US"));
export const tokens = (n) => (n == null ? "?" : n >= 1 << 20 ? `${+(n / (1 << 20)).toFixed(1)}M` : n >= 1024 ? `${Math.round(n / 1024)}K` : String(n));
export const many = (n, one, more) => `${n} ${n === 1 ? one : more || one + "s"}`;
export const when = (at) => new Date(at * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
export const list = (words) => (words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`);
