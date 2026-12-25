// What every page shares: the command menu, short messages, copying, and the N and ⌘K keys.
const $ = q => document.querySelector(q), palette = $("#palette"), field = $("#palette input"), list = $("#found");
/** Pages add their own commands here: { label, hint, run }. */
export const commands = [];
const everywhere = [
  { label: "New test", hint: "N", run: () => $("#new").requestSubmit() }, { label: "New project", run: () => $("#new-project").showModal() }, { label: "All projects", run: () => { location.href = "/"; } }, { label: "Your settings", run: () => { location.href = "/account"; } }, { label: "Track record", run: () => { location.href = "/record"; } },
  ...JSON.parse($("#names").textContent).map(([label, href, hint, more]) => ({ label, hint, more, run: () => { location.href = href; } })),
];
let found = [], at = 0, timer;

export function toast(text, label, act) {
  const el = $("#toast"); el.textContent = text; el.hidden = true; void el.offsetWidth; el.hidden = false;
  if (label) { const b = document.createElement("button"); b.textContent = label; b.onclick = () => { el.hidden = true; act(); }; el.append(b); }
  clearTimeout(timer); timer = setTimeout(() => { el.hidden = true; }, label ? 7000 : 3500);
}
export async function copy(text, what) {
  try { await navigator.clipboard.writeText(text); toast(`${what} copied`); } catch { toast("Your browser blocked copying. Click the page and try again."); }
}
/** Post fields and get JSON back. Problems are shown and come back as { error }. */
export async function post(path, fields = {}) {
  const body = fields instanceof FormData ? fields : new FormData(); if (body !== fields) for (const [k, v] of Object.entries(fields)) body.append(k, v);
  let answer;
  try { const r = await fetch(path, { method: "POST", body }); answer = await r.json().catch(() => ({ error: "Something went wrong. Please try again." })); }
  catch { answer = { error: "Pretest isn’t running. Start it again, then retry." }; }
  if (answer.error) toast(answer.error); else forget(); return answer;
}
// Pages the browser fetched while you pointed at a link (#ahead in base.html). Once something changed they are out of date, so it lets go of them.
function forget() { const old = $("#ahead"); if (!old) return; const now = document.createElement("script"); now.type = old.type; now.id = old.id; now.nonce = old.nonce; now.textContent = old.textContent; old.remove(); setTimeout(() => document.head.append(now), 60); }
// ---------- "It's done", wherever you are by then ----------
const awaited = list => { try { if (list) localStorage.setItem("awaited", JSON.stringify(list)); return JSON.parse(localStorage.getItem("awaited") ?? "[]"); } catch { return []; } };
/** Call with the address of a test that is running. Any page of Pretest then says when it is done. */
export function expect(url) { if (!awaited().includes(url)) awaited([...awaited(), url]); clearTimeout(watching); watching = setTimeout(check, 2500); }
let watching;
async function check() {
  let now; try { const r = await fetch("/running"); if (!r.ok) return awaited([]); now = await r.json(); } catch { watching = setTimeout(check, 15000); return; }
  for (const url of awaited()) {
    const run = now.find(r => r.url === url); if (run?.state === "running") continue;
    awaited(awaited().filter(u => u !== url)); forget(); if (!run || run.state === "idle") continue;
    const words = run.state === "done" ? `“${run.name}” is done` : `“${run.name}” stopped halfway`, open = () => { location.href = url; };
    if (location.pathname !== url) toast(words, "Open", open);
    if (document.hidden && document.documentElement.dataset.alerts === "on" && window.Notification?.permission === "granted") { const n = new Notification(words, { body: "Click to see the result." }); n.onclick = () => { focus(); open(); }; }
  }
  if (awaited().length) watching = setTimeout(check, 2500);
}
if (awaited().length) check();

function show() {
  const words = field.value.toLowerCase().split(/\s+/).filter(Boolean);
  found = [...commands.filter(c => !c.when || c.when()), ...everywhere].filter(c => words.every(w => `${c.label} ${c.more ?? ""}`.toLowerCase().includes(w))); at = Math.max(0, Math.min(at, found.length - 1));
  list.replaceChildren(...found.map((c, i) => { const li = document.createElement("li"), a = document.createElement("span"), b = document.createElement("span"); a.textContent = c.label; b.textContent = c.hint ?? ""; li.append(a, b); li.id = `c${i}`; li.role = "option"; li.ariaSelected = i === at; li.onpointermove = () => { if (at !== i) { at = i; mark(); } }; li.onclick = () => pick(i); return li; }));
  if (!found.length) { const li = document.createElement("li"); li.textContent = "Nothing by that name."; list.append(li); } mark();
}
function mark() { [...list.children].forEach((li, i) => { li.ariaSelected = i === at; }); field.setAttribute("aria-activedescendant", `c${at}`); list.children[at]?.scrollIntoView({ block: "nearest" }); }
function pick(i) { const c = found[i]; palette.close(); c?.run(); }
export function openPalette() { field.value = ""; at = 0; show(); palette.showModal(); }

field.addEventListener("input", () => { at = 0; show(); });
field.addEventListener("keydown", e => { const by = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (by && found.length) { e.preventDefault(); at = (at + by + found.length) % found.length; mark(); } else if (e.key === "Enter") { e.preventDefault(); pick(at); } });
$("#search").addEventListener("click", openPalette);
addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); palette.open ? palette.close() : openPalette(); }
  else if (e.key.toLowerCase() === "n" && !e.metaKey && !e.ctrlKey && !e.altKey && !e.target.matches("input,textarea,select") && !$("dialog[open]")) { e.preventDefault(); $("#new").requestSubmit(); }
});
// Anything with data-open="id" opens that dialog; data-close and a click outside close it.
document.addEventListener("click", e => {
  const open = e.target.closest("[data-open]"), box = e.target.closest("dialog");
  if (open) $(`#${open.dataset.open}`).showModal(); else if (box && (e.target === box || e.target.closest("[data-close]"))) box.close();
});
document.addEventListener("click", e => { const me = $("#me[open]"); if (me && !me.contains(e.target)) me.open = false; });
// Anything with data-menu="id" opens that small menu under itself. Picking something, clicking away or Escape closes it.
document.addEventListener("click", e => {
  const b = e.target.closest("[data-menu]"), was = document.querySelector(".menu[data-by]:not([hidden])"); if (was) { was.hidden = true; document.querySelector(`[data-menu=${was.id}]`).ariaExpanded = false; }
  const m = b && $(`#${b.dataset.menu}`); if (!m || m === was) return; const r = b.getBoundingClientRect(); m.style.top = r.bottom + 6 + "px"; m.style.right = innerWidth - r.right + "px"; m.hidden = false; b.ariaExpanded = true; m.querySelector("a,button").focus({ focusVisible: false });
});
addEventListener("keydown", e => { const m = e.key === "Escape" && document.querySelector(".menu[data-by]:not([hidden])"); if (m) { m.hidden = true; const b = document.querySelector(`[data-menu=${m.id}]`); b.ariaExpanded = false; b.focus(); } });
/** A result in parts, one on screen at a time. tabs: [[id, name, count]], one for each [data-part] inside root. Which one is open survives a redraw. */
export function views(root, tabs, at = root.dataset.at) {
  const bar = root.querySelector(".views"), html = tabs.map(([id, name, n]) => `<button type="button" data-view="${id}">${name}${n ? ` <small>${n}</small>` : ""}</button>`).join(""); if (bar._html !== html) bar.innerHTML = bar._html = html;
  const ids = tabs.map(t => t[0]), now = ids.includes(at) ? at : ids[0], was = root.dataset.at; root.dataset.at = now;
  for (const b of bar.children) b.ariaPressed = b.dataset.view === now;
  for (const p of root.querySelectorAll("[data-part]")) { p.hidden = p.dataset.part !== now; p.classList.toggle("coming", !p.hidden && !!was && was !== now); p.style.setProperty("--from", ids.indexOf(now) < ids.indexOf(was) ? -1 : 1); }
  bar.onclick = e => { const b = e.target.closest("[data-view]"); if (b && b.dataset.view !== root.dataset.at) { views(root, tabs, b.dataset.view); b.scrollIntoView({ block: "nearest", inline: "nearest" }); } };
}
// Naming a new project: its people move to wherever the words suggest, unless you picked a place yourself.
const naming = $("#new-project");
naming.addEventListener("focusin", async () => {
  const [{ Crowd, look, dice }, { paintPlaces }] = await Promise.all([import("./people.js"), import("./places.js")]), art = naming.querySelector(".art"), places = [...naming.querySelectorAll("[name=place]")], roll = dice(Date.now());
  const crowd = new Crowd(naming.querySelector("canvas")), stand = () => { const { w, h } = crowd; crowd.people.forEach(p => Object.assign(p, { x: w * (p.i + .7) / 8.4, top: h * (p.i % 2 ? .3 : .16), h: h * 2.7 })); crowd.wake(); }; let picked = false;
  for (let i = 0; i < 8; i++) crowd.add({ i, depth: i % 2, who: look(`new${roll()}`), flip: i > 3, yes: false }); stand(); crowd.onresize = stand;
  const move = to => { if (art.dataset.place === to) return; art.dataset.place = to; paintPlaces(naming); crowd.people.forEach(p => crowd.hop(p, p.i * 35, 1.3)); };
  naming.addEventListener("input", e => {
    if (e.target.name === "place") { picked = true; return move(e.target.value); }
    crowd.hop(roll.of(crowd.people)); if (picked) return;
    const words = `${naming.querySelector("[name=name]").value} ${naming.querySelector("[name=about]").value}`.toLowerCase().match(/[a-z]+/g) ?? [], fits = x => words.filter(w => x.dataset.hints.split(" ").some(hint => w.startsWith(hint))).length;
    const best = places.reduce((a, b) => fits(b) > fits(a) ? b : a); if (fits(best)) { best.checked = true; move(best.value); }
  });
}, { once: true });
// A small face for each project, the first person of its first audience.
const faces = document.querySelectorAll("[data-face]");
if (faces.length) import("./people.js").then(({ drawing, look }) => faces.forEach(el => { const { seed, mood = "calm", ...about } = JSON.parse(el.dataset.face); el.innerHTML = drawing(look(seed, about.text === undefined ? undefined : about), mood, "130 -110 760 760", "#141414"); }));
