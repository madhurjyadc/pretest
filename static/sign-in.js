// The crowd on the sign-in page: sketches, until you point at a way in and the colour runs through them.
import { Crowd, dice, look, still } from "./people.js";

const canvas = document.querySelector(".view canvas"), crowd = new Crowd(canvas), luck = dice(canvas.parentElement.dataset.place), ways = document.querySelectorAll(".ways > .btn");
const stand = () => {
  const { w, h } = crowd, each = w > 700 ? 11 : 6, tall = Math.min(h * 1.25, w / each * 5.4), n = each * 2;
  while (crowd.people.length < n) { const i = crowd.people.length; crowd.add({ i, depth: i % 2, who: look(`door${i}`), yes: false }); }
  for (const p of crowd.people) { const at = (p.i + .5) / n; Object.assign(p, p.i < n ? { x: w * (at * 1.04 - .02), top: h - tall * (p.i % 2 ? .3 : .42), h: tall, flip: at > .5 } : { x: -w }); }
  crowd.wake();
};
stand(); crowd.onresize = stand;
let timers = [];
const colour = on => { timers.forEach(clearTimeout); timers = crowd.people.map(p => setTimeout(() => { if (p.yes === on) return; p.yes = on; p.mood = on ? "yes" : "calm"; crowd.hop(p); crowd.wake(); }, still ? 0 : Math.abs(p.x - crowd.w / 2) * .45 + luck() * 60)); };
for (const way of ways) { for (const e of ["pointerenter", "focus", "click"]) way.addEventListener(e, () => colour(true)); for (const e of ["pointerleave", "blur"]) way.addEventListener(e, () => colour(false)); }
addEventListener("pageshow", e => { if (e.persisted) colour(false); });
canvas.addEventListener("click", e => { const r = canvas.getBoundingClientRect(), p = crowd.at(e.clientX - r.left, e.clientY - r.top); if (p) crowd.ripple(p); });
for (const b of document.querySelectorAll(".copy")) b.addEventListener("click", async () => { try { await navigator.clipboard.writeText(b.textContent); b.title = "Copied"; b.animate([{ opacity: .3 }, { opacity: 1 }], 200); } catch { getSelection().selectAllChildren(b); } });
