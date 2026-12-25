// The people: hand-drawn parts (Open Peeps by Pablo Stanley, CC0) put together, coloured and moved.
const INK = "#141414";
// People who are not a yes are only a sketch, in the pencil colour of the place they stand in.
export const pencil = el => getComputedStyle(el).getPropertyValue("--pencil").trim();
const WARDROBE = {   // every list is as long as the others, so someone keeps the same place in it
  bright: ["#ff5c35", "#2f6bff", "#ffffff", "#ff9ecb", "#1fb866", "#8ecbff", "#ffc61a", "#e8382c", "#2f6bff", "#ffffff"],
  soft: ["#f0b8a0", "#a9bfe6", "#ffffff", "#f1cddc", "#b4d6bd", "#cfe2f2", "#f2deA0", "#e2aaa2", "#b9c3dd", "#ffffff"],
  mono: ["#141414", "#8d8d96", "#ffffff", "#d6d6db", "#4a4a52", "#ffffff", "#b9b9c0", "#141414", "#e6e6ea", "#ffffff"],
};
let clothes = WARDROBE[document.documentElement.dataset.clothes] ?? WARDROBE.bright;
/** What everyone drawn from now on wears: bright, soft or mono. */
export const dress = name => { clothes = WARDROBE[name] ?? WARDROBE.bright; };
const SKIN = ["#ffdcc2", "#f4ba93", "#cf8a5b", "#94593a", "#603a29"];
const BODIES = "BlazerBW BlazerPantsBW BlazerPantsWB BlazerWB CrossedArmsWB EasingBW EasingWB PolkaDots RestingWB RestingBW ShirtWB ShirtPantsWB ShirtPantsBW WalkingWB WalkingBW RoboDanceOutline".split(" ");
const LONG = "Bangs BangsFilled Bun BunCurly BunFancy Buns BantuKnots CornRows CornRowsFilled Long LongBangs LongCurly Medium MediumBangs MediumBangsFilled MediumLong MediumShade MediumShort MediumStraight".split(" ");
const SHORT = "FlatTop Pomp ShavedRight ShavedSides ShavedWavy Short ShortCurly ShortMessy ShortScratch ShortVolumed ShortWavy Bald Twists TwistsVolumed Beanie".split(" ");
const ANY = ["Afro", "HatHip", "Hijab", "Turban", "FlatTopLong", "BaldTop", "GrayMedium", "GrayShort"];
const UNITS = 2900, MID = 480, TOP = -60;   // one person is 2900 units tall in the drawings

const parts = await (await fetch(new URL("people.json", import.meta.url))).json();
export const still = matchMedia("(prefers-reduced-motion: reduce)").matches || document.documentElement.dataset.motion === "still";

export function dice(seed) {
  let s = 7; for (const c of String(seed)) s = (s * 31 + c.charCodeAt(0)) % 2147483647;
  const roll = () => (s = s * 16807 % 2147483647) / 2147483647;
  for (let i = 0; i < 4; i++) roll();
  roll.of = list => list[Math.floor(roll() * list.length)];
  return roll;
}

/** How someone looks. The same seed is always the same person. */
export function look(seed, about) {
  const r = dice(seed), her = about && /\b(she|her|hers)\b/i.test(about.text), his = about && /\b(he|his|him)\b/i.test(about.text);
  const old = about?.age >= 60;
  const hair = old ? r.of(her ? ["GrayMedium", "GrayBun", "GrayMedium"] : his ? ["GrayShort", "BaldSides", "BaldTop"] : ["GrayShort", "GrayMedium"])
    : r.of(her ? LONG : his ? SHORT : about ? [...LONG, ...SHORT] : [...LONG, ...SHORT, ...ANY]);
  return {
    body: r() < .012 && !about ? "Wheelchair" : r.of(BODIES), cloth: r.of(clothes), hair, skin: r.of(SKIN),
    beard: his && r() < .4 ? r.of(["Full", "FullMedium", "Chin", "GoateeCircle"]) : "",
    glasses: r() < .22 ? r.of(["GlassRound", "GlassAviator", "GlassRoundThick", "GlassButterfly"]) : "", face: r(),
  };
}
const faceOf = (who, mood) => { const list = parts.moods[mood] ?? parts.moods.calm; return list[Math.floor(who.face * list.length)]; };
const ink = (s, fill, line = INK) => s.replaceAll("@S", line).replaceAll("@B", fill);

/** One person as crisp svg markup. With a `line` colour they are a sketch, without one they are in full colour. */
export function drawing(who, mood, box = "-250 -140 1500 2900", line = null) {
  const part = (kind, name, fill) => name ? ink(parts[kind][name], line ? "#fff" : fill, line ?? INK) : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${box}" aria-hidden="true">${part("body", who.body, who.cloth)}<g transform="translate(225 0)">${part("hair", who.hair, who.skin)}
    <g transform="translate(159 186)">${part("face", faceOf(who, mood), "#fff")}</g><g transform="translate(123 338)">${part("beard", who.beard, who.skin)}</g><g transform="translate(47 241)">${part("glasses", who.glasses, "#ffffff66")}</g></g></svg>`;
}

// ---------- Fast drawing for a full room: every part is painted once and reused ----------
const SCALE = devicePixelRatio > 1 ? .28 : .2, cache = new Map();
const BOX = { body: [-250, -20, 1500, 2780], hair: [90, -200, 860, 860], face: [340, 160, 330, 330], beard: [320, 320, 340, 260], glasses: [240, 210, 460, 260] };
const AT = { body: "0 0", hair: "225 0", face: "384 186", beard: "348 338", glasses: "272 241" };
const waiting = new Set();
function layer(kind, name, fill, line = INK) {
  const key = kind + name + fill + line; let l = cache.get(key);
  if (!l) {
    const [x, y, w, h] = BOX[kind], img = new Image();
    cache.set(key, l = { img: null });
    img.onload = () => { const c = document.createElement("canvas"); c.width = w * SCALE; c.height = h * SCALE; c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); l.img = c; waiting.forEach(redraw => redraw()); };
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="${x} ${y} ${w} ${h}" width="${w * SCALE}" height="${h * SCALE}"><g transform="translate(${AT[kind]})">${ink(parts[kind][name], fill, line)}</g></svg>`);
  }
  return l.img;
}
/** x is the middle, top is the top of the head, h the full height. */
export function paint(g, who, mood, x, top, h, flip, tilt = 0, line = null) {
  const k = h / UNITS;
  g.save(); g.translate(x, top); if (tilt) { g.translate(0, h * .5); g.rotate(tilt); g.translate(0, -h * .5); } g.scale(flip ? -k : k, k); g.translate(-MID, -TOP);
  const put = (kind, name, fill) => { if (!name) return; const img = layer(kind, name, line ? "#fff" : fill, line ?? INK), b = BOX[kind]; if (img) g.drawImage(img, ...b); };
  put("body", who.body, who.cloth); put("hair", who.hair, who.skin); put("face", faceOf(who, mood), "#fff"); put("beard", who.beard, who.skin); put("glasses", who.glasses, "#ffffff66");
  g.restore();
}

/** A canvas full of people who can walk, hop and be picked up. Draws only while something moves. */
export class Crowd {
  constructor(canvas) { this.pencil = pencil(canvas);
    this.canvas = canvas; this.g = canvas.getContext("2d"); this.people = []; this.frame = 0;
    waiting.add(() => this.wake());
    new ResizeObserver(() => { this.size(); this.onresize?.(); }).observe(canvas); this.size();
  }
  size() {
    const d = Math.min(2, devicePixelRatio), { clientWidth: w, clientHeight: h } = this.canvas;
    this.w = w; this.h = h; this.canvas.width = w * d; this.canvas.height = h * d; this.g.setTransform(d, 0, 0, d, 0, 0);
    cancelAnimationFrame(this.frame); this.draw(performance.now());   // resizing wipes a canvas, so paint again before anyone sees it empty
  }
  add(p) { this.people.push(Object.assign(p, { mood: p.mood ?? "calm", from: null, hopAt: 0, lift: 0 })); return p; }
  /** Walk to a place. The further, the longer, and not everyone leaves at once. */
  send(p, to, { wait = 0, quick, ms } = {}) {
    if (quick || still) { Object.assign(p, to); p.from = null; }
    else { const far = Math.hypot(to.x - p.x, to.top - p.top); if (far < 1 && Math.abs(to.h - p.h) < 1) { p.from = null; return this.wake(); } p.from = { x: p.x, top: p.top, h: p.h, at: performance.now() + wait, ms: ms ?? Math.min(850, 260 + far * .8), steady: !!ms, far }; p.to = to; }
    this.wake();
  }
  hop(p, wait = 0, power = 1) { if (!still) { p.hopAt = performance.now() + wait; p.power = power; this.wake(); } }
  /** Poke one person and it runs through everyone near them, like a stone in water. */
  ripple(p) { const me = p.x, up = p.top; for (const q of this.people) { const far = Math.hypot(q.x - me, q.top - up); if (far < 420) this.hop(q, far * .75, 1.5 - far / 330); } }
  wake() { if (!this.frame) this.frame = requestAnimationFrame(t => this.draw(t)); }
  draw(now) {
    let busy = false; const g = this.g; g.clearRect(0, 0, this.w, this.h);
    this.people.sort((a, b) => a.depth - b.depth);
    for (const p of this.people) {
      let bob = 0, tilt = 0;
      if (p.from) {
        busy = true; const t = Math.min(1, Math.max(0, (now - p.from.at) / p.from.ms)), e = p.from.steady ? t : t < .5 ? 2 * t * t : 1 - (2 - 2 * t) ** 2 / 2;
        for (const k of ["x", "top", "h"]) p[k] = p.from[k] + (p.to[k] - p.from[k]) * e;
        const step = p.from.far * e / (p.h * .085); bob = Math.abs(Math.sin(step)) * p.h * .022; tilt = Math.sin(step) * .035;
        if (Math.abs(p.to.x - p.from.x) > 30 && t < .9) p.flip = p.to.x < p.from.x;
        if (t >= 1) { p.from = null; if (p.to.flip !== undefined) p.flip = p.to.flip; p.arrive?.(p); }
      }
      if (p.hopAt) { const t = (now - p.hopAt) / 300; if (t < 1) { busy = true; if (t > 0) bob += Math.sin(Math.PI * t) * p.h * .05 * Math.max(.15, p.power ?? 1); } else p.hopAt = 0; }
      if (p.held) { tilt = p.swing = (p.swing ?? 0) * .88 + Math.max(-.35, Math.min(.35, (p.x - (p.last ?? p.x)) * .02)) * .4; p.last = p.x; busy = true; }
      if (p.x > -p.h * .4 && p.x < this.w + p.h * .4 && p.top < this.h) paint(g, p.who, p.mood, p.x, p.top - bob, p.h, p.flip, tilt, p.yes ? null : p.line ?? this.pencil);
    }
    this.frame = busy ? requestAnimationFrame(t => this.draw(t)) : 0;
  }
  at(x, y) {
    return this.people.findLast(p => { const dx = Math.abs(x - p.x) / p.h, dy = (y - p.top) / p.h; return dy > 0 && (dy < .18 ? dx < .08 : dx < .13); });
  }
}

/** A row of small people, for lists and reports. Every one stands for the same share of a hundred. */
export function strip(canvas, share, seed, count = 20, rows = 1) {
  const draw = () => {
    const d = 2, w = canvas.clientWidth, h = canvas.clientHeight, g = canvas.getContext("2d"), per = count / rows; if (!w) return;
    canvas.width = w * d; canvas.height = h * d; g.setTransform(d, 0, 0, d, 0, 0);
    const tall = Math.min(w / per * 7.4, h / (.24 + .11 * (rows - 1))), r = dice(seed);
    for (let row = 0; row < rows; row++) for (let k = row; k < count; k += rows) {
      const yes = share != null && k < Math.round(share * count / 100);
      paint(g, look(`${seed}#${k}`), share == null ? "calm" : yes ? "yes" : "no", tall * .09 + (w - tall * .18) * (k + .5) / count, h - tall * (.225 + .11 * (rows - 1 - row) + r() * .012), tall, share != null && !yes, 0, yes ? null : pencil(canvas));
    }
  };
  let due = 0; const soon = () => { due ||= requestAnimationFrame(() => { due = 0; draw(); }); };
  waiting.add(soon); new ResizeObserver(soon).observe(canvas); soon();
}
