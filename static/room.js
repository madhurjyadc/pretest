// The people of one or more audiences, standing together on a dashboard. On the home page they stand still. Inside a project they walk in, talk and react.
import { Crowd, dice, look, still } from "./people.js";

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const cut = (s, n) => s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "").replace(/[,;:.]$/, "") + "…" : s;

/** On a card (data-quiet) nobody moves, and the card is the link. groups: [{ id, name, seed, about, test, people: [{ id, name, age, occupation, look, said, stance }] }] */
export function room(el, groups) {
  const crowd = new Crowd(el.querySelector("canvas")), signs = el.querySelector(".names"), quiet = "quiet" in el.dataset, all = [], luck = dice(groups.map(g => g.id).join());
  groups.forEach((g, at) => {
    // An audience nobody has met yet is ten sketches of nobody in particular.
    const people = g.people.length ? g.people : Array.from({ length: 10 }, (_, i) => ({ id: null, i }));
    people.forEach((x, i) => all.push(crowd.add({ x: 0, top: 0, h: 100, at, i, of: people.length, person: x, group: g, depth: i % 2, who: x.id ? look(g.seed + (x.face ?? x.name), { age: x.age, text: x.look }) : look(`${g.id}${i}`), yes: x.stance === "yes", line: x.stance === "torn" ? "#141414" : null, mood: x.stance ?? "calm" })));
  });
  function place(first) {
    const { w, h } = crowd, n = groups.length, gap = n > 1 ? Math.min(56, w * .04) : 0, wide = (w - gap * (n - 1)) / n;
    for (const p of all) {
      const tall = Math.min(h * 1.5, wide / p.of / (n > 3 || w < 560 ? .105 : .15) * (quiet ? 1.18 : 1)), from = p.at * (wide + gap), edge = tall * (quiet ? .16 : .2), r = dice(p.group.id + p.i);
      const to = { x: from + edge + (wide - 2 * edge) * (p.i + .5) / p.of, top: h - tall * (p.i % 2 ? .3 : .4) - r() * 6, h: tall * (p.i % 2 ? 1 : .94), flip: p.i >= p.of / 2 };
      if (first && !still && !quiet) { Object.assign(p, to, { x: p.i < p.of / 2 ? to.x - w * .16 - 40 : to.x + w * .16 + 40 }); crowd.send(p, to, { wait: luck() * 160 }); } else crowd.send(p, to, { quick: true });
    }
    if (signs) signs.style.gridTemplateColumns = `repeat(${n},minmax(0,1fr))`; if (signs) signs.style.columnGap = gap + "px";
  }
  let bubble = null, over = null, lit = false;
  const hush = () => { if (!bubble) return; const b = bubble; bubble = null; clearTimeout(b.timer); b.classList.add("bye"); setTimeout(() => b.remove(), 200); };
  function speak(p, ms) {
    hush(); if (!p.person.id) return; const x = p.person, b = document.createElement("div"); b.className = "bubble";
    b.innerHTML = `<b>${esc(x.name)}, ${x.age}</b>${x.said ? esc(cut(x.said.split(/(?<=[.!?])\s+/)[0], 78)) : esc(x.occupation)}${x.said ? `<span class="soft">on “${esc(cut(x.about ?? p.group.about, 24))}”</span>` : ""}`; el.append(b);
    const spot = p.from ? p.to : p, half = b.offsetWidth / 2, left = Math.min(crowd.w - half, Math.max(half, spot.x)); b.style.left = left + "px"; b.style.top = spot.top - 12 + "px"; b.style.setProperty("--tip", Math.max(18 - half, Math.min(half - 18, spot.x - left)) + "px");
    bubble = b; if (ms) b.timer = setTimeout(hush, ms); crowd.hop(p);
  }
  place(true); crowd.onresize = () => { hush(); place(); };
  // Now and then someone says what they last thought.
  const talkers = all.filter(p => p.person.said), rest = all.filter(p => p.person.id); let turn = Math.floor(Math.random() * 10);
  const next = () => { if (document.hidden || over || lit) return; const list = talkers.length ? talkers : rest; if (list.length) speak(list[turn++ * 7 % list.length], 4600); };
  if (!still && !quiet) { setTimeout(next, 1400); setInterval(next, 7000); }
  const c = crowd.canvas, find = e => { const r = c.getBoundingClientRect(); return crowd.at(e.clientX - r.left, e.clientY - r.top) ?? null; };
  const wave = () => all.forEach(p => crowd.hop(p, p.x / crowd.w * 260, 1.3));
  if (quiet) return el.closest("a")?.addEventListener("pointerenter", e => { if (e.pointerType !== "touch") wave(); });
  // A page can ask who gave an answer: "light" with a set of "audience/person" puts just them in colour, and with nothing puts everyone back.
  el.addEventListener("light", ({ detail }) => {
    lit = !!detail; if (lit) hush();
    for (const p of all) { const yes = lit ? detail.has(`${p.group.id}/${p.person.id}`) : p.person.stance === "yes", was = p.yes; p.yes = yes; p.line = lit || p.person.stance !== "torn" ? null : "#141414"; p.mood = lit ? (yes ? "yes" : "no") : p.person.stance ?? "calm"; if (yes && !was) crowd.hop(p, p.x / crowd.w * 90, 1.2); }
    crowd.wake();
  });
  c.addEventListener("pointermove", e => { if (e.pointerType === "touch") return; const p = find(e); if (p === over) return; over = p; c.style.cursor = p ? "pointer" : ""; p ? speak(p) : hush(); });
  c.addEventListener("pointerleave", () => { over = null; hush(); });
  // Click someone: the row jumps, and you are taken to them.
  c.addEventListener("click", e => { const p = find(e); if (!p) return; crowd.ripple(p); setTimeout(() => { location.href = p.group.test && p.person.id ? `/p/${p.group.test}#${p.group.id}/${p.person.id}` : `/a/${p.group.id}`; }, still ? 0 : 380); });
  // They notice what you do: someone looks up as you type, and everyone jumps when it is sent.
  let strokes = 0;
  el.addEventListener("input", () => { if (++strokes % 2) crowd.hop(all[Math.floor(Math.random() * all.length)]); });
  for (const what of ["paste", "drop", "submit"]) el.addEventListener(what, wave);
}
for (const el of document.querySelectorAll(".room")) room(el, JSON.parse(el.querySelector("script").textContent));
