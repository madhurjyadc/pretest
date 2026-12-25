// One test, from writing options to talking with the crowd. One state object from the server draws everything.
import { Crowd, dice, drawing, look, pencil, still } from "./people.js";
import { paintPlaces } from "./places.js";
import { commands, copy, expect, post, toast, views } from "./app.js";
import { openLink } from "./links.js";
import { made } from "./audience.js";

const $ = (q, el = document) => el.querySelector(q);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const cut = (s, n) => s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "").replace(/[,;:.]$/, "") + "…" : s;
const pause = ms => new Promise(r => setTimeout(r, ms));
const SIDE = { yes: "would", torn: "torn", no: "wouldn’t" }, QUICK = ["What would change your mind?", "What is missing here?"];
const HEAD = "130 -110 760 760";
const svg = d => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const ICON = { close: svg("m6 6 12 12M18 6 6 18"), left: svg("m15 5-7 7 7 7"), right: svg("m9 5 7 7-7 7"), plus: svg("M12 5v14M5 12h14"), picture: svg("M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15.500 9h.01") };
const main = $("#main");
// R is what the server sent. S is the same, seen through the one audience on screen.
let R = JSON.parse($("#state").textContent), S, crowdId = null, mode = "", chosen = null, talking = null, show = 0;
function take(answer) { R = answer; const c = R.crowds.find(x => x.id === crowdId) ?? R.crowds[0]; crowdId = c.id; S = { ...R, ...c, brief: { ...R.brief, audience: c.audience, age_min: c.age_min, age_max: c.age_max } }; }
take(R);
const unfinished = () => R.crowds.some(c => c.changed || c.options.some(o => !o.done));
const url = `/p/${S.slug}`, thinking = new Map();

const option = name => S.options.find(o => o.name === name), person = id => S.people.find(p => p.id === id);
const letter = o => "ABCDEF"[S.options.indexOf(o)], known = () => S.options.filter(o => o.in_100 !== null), running = () => S.run.state === "running";
const looks = p => look((S.seed ?? S.slug) + (p.face ?? p.name), { age: p.age, text: `${p.budget_note} ${p.traits}` });
const voiceOf = (o, id) => o?.voices.find(v => v.person === id), lineFor = stance => stance === "yes" ? null : stance === "torn" ? "#141414" : pencil(document.body);
const title = o => o.words == null ? o.label : `“${cut(tidy(o.words), 70)}”`, tidy = s => s.trim().replace(/\.$/, "");
const put = (el, html) => { if (el._html !== html) { el._html = html; el.innerHTML = html; } };

async function send(path, fields = {}) { const answer = await post(url + path, fields); if (!answer.error) take(answer); return answer; }

// ---------- A hundred people. After a run, ten of them are the ones who were interviewed. ----------
const crowd = new Crowd($("#crowd")), luck = dice(S.slug);
let seats = [];
function measure() {
  const { w, h } = crowd, rows = w > 900 ? 4 : w > 560 ? 5 : 8, sign = $(".count.yes"), top = mode === "result" ? Math.max(h * .42, sign.offsetTop + sign.offsetHeight + 12) : h * (mode === "run" ? .4 : .34), r = dice("seats"), weight = i => 1.13 - .26 * i / (rows - 1);
  const sum = [...Array(rows)].reduce((s, _, i) => s + weight(i), 0); seats = []; let left = 100;
  for (let i = 0; i < rows; i++) {
    const n = i === rows - 1 ? left : Math.round(100 * weight(i) / sum), tall = Math.max(w / n * 7.1, 120), edge = tall * .1, last = Math.max(top + (rows - 1) * tall * .07, h - tall * .25); left -= n;
    for (let k = 0; k < n; k++) seats.push({ x: edge + (w - 2 * edge) * ((k + .5) / n + (r() - .5) * .3 / n), top: top + (last - top) * i / (rows - 1) + (r() - .5) * 8, h: tall * (.96 + r() * .07), row: i });
  }
}
measure();
for (let n = 0; n < 100; n++) { const s = seats[n]; crowd.add({ ...s, n, seat: n, own: look(`${S.slug}#${n}`), who: look(`${S.slug}#${n}`), depth: s.row, nerve: luck(), flip: s.x > crowd.w / 2 }); }
const hundred = [...crowd.people];
function introduce() {
  hundred.forEach(p => { const x = S.people[p.n]; p.id = x?.id ?? null; p.who = x ? looks(x) : p.own; });
}
/** Give everyone a place: interviewed people in front, everyone else as close to where they stand as possible. */
function settle(quick) {
  const o = mode === "result" ? option(chosen) : null, n = o?.in_100 ?? 100, byX = seats.map((_, i) => i).sort((a, b) => seats[a].x - seats[b].x), front = Math.max(...seats.map(s => s.row));
  const lean = p => { const s = o && voiceOf(o, p.id)?.stance; return s === "yes" ? -9 : s === "no" ? 9 : p.nerve + .25 * dice(p.n + (o?.name ?? ""))(); };
  const order = [...hundred].sort((a, b) => lean(a) - lean(b)), yes = new Set(o ? byX.slice(0, n) : byX), taken = new Set(), later = [];
  order.forEach((p, i) => { p.side = !o ? null : i < n ? "yes" : "no"; p.met = !!p.id && (!o || p.side === (voiceOf(o, p.id)?.stance === "torn" ? p.side : voiceOf(o, p.id)?.stance)); });
  const fits = (p, s) => !o || yes.has(s) === (p.side === "yes");
  for (const side of o ? ["yes", "no"] : [null]) {
    const list = order.filter(p => p.id && p.side === side), places = byX.filter(s => seats[s].row >= front - 1 && (!o || yes.has(s) === (side === "yes"))).filter((s, i, all) => seats[s].row === front || all.length < list.length * 3);
    list.forEach((p, i) => { p.seat = places[Math.floor((i + .5) * places.length / list.length)] ?? p.seat; while (taken.has(p.seat) || !fits(p, p.seat)) p.seat = byX.find(s => !taken.has(s) && fits(p, s)); taken.add(p.seat); });
  }
  for (const p of order) if (!p.id) { if (!taken.has(p.seat) && fits(p, p.seat)) taken.add(p.seat); else later.push(p); }
  for (const p of later) { const here = seats[p.seat].x; p.seat = byX.filter(s => !taken.has(s) && fits(p, s)).reduce((a, b) => Math.abs(seats[b].x - here) < Math.abs(seats[a].x - here) ? b : a); taken.add(p.seat); }
  for (const p of hundred) {
    const s = seats[p.seat], wait = quick ? 0 : 420 * s.x / crowd.w; p.depth = s.row + (p.seat % 5) * .1;
    crowd.send(p, { x: s.x + (o ? (p.side === "yes" ? -8 : 8) : 0), top: s.top, h: s.h, flip: o ? p.side === "no" : s.x > crowd.w / 2 }, { quick, wait: wait * .5 });
    // Colour sweeps in from the left and stops exactly at the number.
    clearTimeout(p.timer); const turn = () => { const now = p.side === "yes"; if (now && !p.yes && !quick) crowd.hop(p); p.yes = now; p.mood = p.side ?? "calm"; crowd.wake(); };
    quick || still ? turn() : p.timer = setTimeout(turn, 120 + wait);
  }
}

// ---------- What someone says, above their head ----------
let bubble = null;
function hush() { if (!bubble) return; const b = bubble; bubble = null; clearTimeout(b.timer); b.el.classList.add("bye"); setTimeout(() => b.el.remove(), 200); }
function speak(p, text, ms) {
  const x = person(p?.id); if (!x) return; hush();
  const el = document.createElement("div"), spot = p.from ? p.to : p; el.className = "bubble"; el.innerHTML = `<b>${esc(x.name)}, ${x.age}</b>${esc(cut(text.split(/(?<=[.!?])\s+/)[0], 130))}`; $("#bubbles").append(el);
  const half = el.offsetWidth / 2, left = Math.min(crowd.w - half, Math.max(half, spot.x)); el.style.left = left + "px"; el.style.top = spot.top - 14 + "px"; el.style.setProperty("--tip", Math.max(18 - half, Math.min(half - 18, spot.x - left)) + "px");
  bubble = { el, timer: ms && setTimeout(hush, ms) }; crowd.hop(p);
}

// ---------- The three states of a test ----------
function go(to, name = chosen, quick) {
  playing++; const was = mode; mode = to; main.dataset.mode = to; chosen = option(name) ? name : S.leader ?? S.options[0]?.name ?? null; hush();
  if (to !== "result") closeTalk(); if (was !== to) { main.scrollTop = 0; crowd.size(); measure(); }
  introduce(); settle(quick); ({ compose, run: drawRun, result })[to](was); drawBar();
}
function compose() {
  $("#head h1").textContent = "What are you testing?"; put($("#head p"), "Write two versions of anything, or paste a link or a screenshot.");
  for (const id of ["situation", "action"]) if ($(`#${id}`) !== document.activeElement) $(`#${id}`).value = S.brief[id];
  drawAsked(); drawOptions();
}
function drawAsked() {
  put($("#asked"), R.audiences.map(a => `<label class="pick"><input type="checkbox" value="${esc(a.id)}"${R.brief.audiences.includes(a.id) ? " checked" : ""}>${drawing(look(a.id + 3), "calm", HEAD, R.brief.audiences.includes(a.id) ? "#141414" : pencil(document.body))}<span><b>${esc(a.name)}</b><small>${a.people ? `${a.people} people, aged` : "Aged"} ${a.age_min} to ${a.age_max}</small></span></label>`).join(""));
  const on = R.audiences.filter(a => R.brief.audiences.includes(a.id));
  put($("#asking summary"), on.length ? `<span class="faces">${on.map(a => drawing(look(a.id + 3), "calm", HEAD, "#141414")).join("")}</span><span>${esc(on.map(a => cut(a.name, 28)).join(" and "))}</span>` : "<span>pick an audience</span>");
}
async function choose(ids) { if (ids.length > 3) { drawAsked(); $("#asked")._html = ""; drawAsked(); return toast("A test asks up to three audiences."); } if ((await send("/brief", { audiences: ids.join(",") })).error) return; $("#asked")._html = ""; drawAsked(); introduce(); drawOptions(); }
function drawOptions() {
  const list = $("#options"), n = S.options.length, items = [...S.options, ...Array(Math.min(S.room, n >= 2 ? 1 : 2 - n)).fill(null)];
  while (list.children.length > items.length) list.lastChild.remove();
  items.forEach((o, i) => {
    const li = list.children[i] ?? list.appendChild(document.createElement("li")), key = "ABCDEF"[i]; li.dataset.option = o?.name ?? ""; li.classList.toggle("blank", !o);
    if (li.contains(document.activeElement) && document.activeElement.matches("textarea") && li.dataset.kind === "words" && (o || document.activeElement.value)) { if (o && !$("[data-act=remove]", li)) $(".btn", li)?.replaceWith(Object.assign(document.createElement("template"), { innerHTML: takeOff(key) }).content); return; }
    li.dataset.kind = o && o.words == null ? "picture" : "words";
    put(li, `<span class="key">${key}</span>${o && o.words == null ? `<img src="${esc(o.src)}" alt=""><span class="label">${esc(o.label)}</span>` : `<textarea rows="1" maxlength="600" aria-label="Option ${key}" placeholder="${i ? "Another version" : "A headline, a price, a name"}">${esc(o?.words ?? "")}</textarea>`}${o ? takeOff(key) : `<button class="btn" type="button" data-act="picture">${ICON.picture}Picture</button>`}`);
    const box = $("textarea", li); if (box) box.value = o?.words ?? "";
  });
  const any = known().length, todo = unfinished() ? R.crowds.some(c => c.changed) ? n : S.options.filter((x, i) => R.crowds.some(c => !c.options[i].done)).length || 1 : 0;
  put($("#go"), `${any ? '<button class="btn" type="button" data-act="results">Back to results</button>' : ""}${todo || !any ? `<button class="btn main" type="button" data-act="run">${any && todo < n ? `Run ${todo} new` : "Run test"}<kbd>⌘↵</kbd></button>` : ""}`);
}
const takeOff = key => `<button class="icon" type="button" data-act="remove" aria-label="Remove option ${key}">${ICON.close}</button>`;
function drawRun() {
  const { done = 0, total = 0, state, error } = S.run, bad = state === "error", all = Math.max(total - 1, 1);
  $("#head h1").textContent = bad ? "The run stopped" : !S.people.length ? "Finding your crowd" : done < all ? "Asking your crowd" : "Working out the result";
  put($("#head p"), bad ? esc(error) : S.people.length && total ? `${Math.min(done, all)} of ${all} answers in.` : `Getting “${esc(cut(tidy(S.brief.audience), 80))}” together.`);
  let bar = $(".progress"); if (!bar) { bar = document.createElement("div"); bar.className = "progress"; bar.innerHTML = "<i></i>"; $("#head").append(bar); } $("i", bar).style.width = `${total ? Math.max(3, 100 * done / total) : 3}%`;
}
let writing = false, counting = 0, shown = 0;
function countTo(n, quick) {
  cancelAnimationFrame(counting); const from = shown, t0 = performance.now(), set = v => { shown = v; $(".yes strong").textContent = Math.round(v); };
  if (quick || still) return set(n);
  const step = now => { const t = Math.max(0, Math.min(1, (now - t0) / 600)); set(from + (n - from) * (1 - (1 - t) ** 3)); if (t < 1) counting = requestAnimationFrame(step); }; counting = requestAnimationFrame(step);
}
function verdictText() {
  const v = S.verdict, top = option(S.leader), act = S.brief.action, next = known().filter(o => o !== top).sort((a, b) => b.in_100 - a.in_100)[0];
  if (R.crowds.length > 1) {
    const wins = R.crowds.filter(c => c.verdict?.kind === "clear").map(c => [c, c.options.find(o => o.name === c.leader)]);
    if (new Set(wins.map(([, o]) => o.name)).size > 1) return ["Your audiences disagree", wins.map(([c, o]) => `${c.name}: go with ${title(o)}.`).join(" ")];
  }
  const best = c => Math.max(...c.options.map(o => o.in_100 ?? 0)), others = R.crowds.length > 1 ? ` Best result with each audience: ${R.crowds.map(c => `${c.name} ${best(c)}`).join(", ")}.` : "";
  if (v?.kind === "clear") return [`Go with ${title(top)}`, `${top.in_100} in 100 would ${act}, against ${next.in_100} for ${title(next)}. It should win about ${v.chance} launches in 100.${others}`];
  if (v?.kind === "close") return ["Too close to call", `${v.lead ? `Only ${v.lead} point${v.lead === 1 ? "" : "s"} between the top two` : "The top two came out level"}. ${v.chance > 55 ? `${title(top)} would win about ${v.chance} launches in 100. ` : ""}Let real visitors decide below, or test something bolder.${others}`];
  return [`${top.in_100} in 100 would ${act}`, "Add a second option to see which one wins."];
}
// ---------- A forecast is a guess about the future, so let the crowd act out ten futures ----------
let playing = 0;
const rivals = () => [...known()].sort((a, b) => b.in_100 - a.in_100).slice(0, 2);
function drawLaunch(done) {
  const el = $("#launch"); el.hidden = !S.launches.length; if (el.hidden) return; el.classList.remove("on");
  put(el, `${done ? `<p><b>${esc(done)}</b></p>` : ""}<button class="btn" type="button" data-act="launch">${svg("M7 5v14l12-7z")}${done ? "Play again" : "Play out 10 launches"}</button>`);
}
async function launch() {
  const mine = ++playing, el = $("#launch"), two = rivals(), all = known(), wins = new Map(all.map(o => [o.name, 0])), byX = [...hundred].sort((a, b) => seats[a.seat].x - seats[b.seat].x), dots = []; closeTalk(); hush(); el.classList.add("on");
  for (const [i, future] of S.launches.entries()) {
    const won = all.reduce((a, b) => future[b.name] > future[a.name] ? b : a).name; wins.set(won, wins.get(won) + 1); dots.push(won === S.leader);
    put(el, `<p>Launch ${i + 1} of 10</p><ul>${two.map(o => `<li${o.name === won ? ' class="won"' : ""}><span>${esc(o.label)}</span><i style="--n:${future[o.name]}"></i><b>${future[o.name]}</b></li>`).join("")}</ul><div class="dots10">${S.launches.map((_, k) => `<i class="${k > i ? "" : dots[k] ? "yes" : "no"}"></i>`).join("")}</div>`);
    // The line between yes and no slides through the crowd.
    byX.forEach((p, k) => { const now = k < future[chosen]; if (now !== p.yes) { p.yes = now; p.mood = now ? "yes" : "no"; crowd.hop(p, 0, 1.4); } }); crowd.wake(); countTo(future[chosen]);
    await pause(still ? 900 : 620); if (mine !== playing) return;
  }
  const n = wins.get(S.leader), name = cut(option(S.leader).label, 34); hundred.forEach(p => { p.yes = p.side === "yes"; p.mood = p.side ?? "calm"; crowd.hop(p, seats[p.seat].x / crowd.w * 220); }); countTo(option(chosen).in_100);
  drawLaunch(`${name} won ${n} of 10`);
}

// ---------- Real visitors ----------
function realCheck() {
  const list = known(), c = S.check, best = c && option(c.best), top = c?.chances[c.best];
  const said = !c ? ["Settle it with real people", `Show ${list.length === 2 ? "both versions" : "every version"} to real visitors and type in what happened. The forecast gives them a head start, so you need fewer.`]
    : c.more === 0 ? [`Ship ${title(best)}`, `With your real visitors counted, it is the best one ${top} times out of 100.`]
    : c.more === null ? ["These are practically level", "Even thousands of visitors might not separate them. Ship the one you like best."]
    : [`${title(best)} is ahead, not settled`, `It is the best one ${top} times out of 100 so far. About ${c.more.toLocaleString("en")} more people for each version should settle it.`];
  return list.length < 2 ? ["After you ship", "Type in what really happened. Later tests with this audience learn from it."] : said;
}
function drawReal() {
  const [big, small] = realCheck(), c = S.check;
  put($("#check"), `<h2>${esc(big)}</h2><p class="soft">${esc(small)}</p>`);
  $("#check").insertAdjacentHTML("beforeend", `<button class="btn" type="button" data-act="people">${R.links.some(l => l.kind === "vote" && l.on && l.audience === crowdId) ? "Your link for real people" : "Ask real people with a link"}</button><button class="btn" type="button" data-act="sheet">Fill in from a spreadsheet</button>`);
  $("#real").classList.toggle("open", !!c); known().forEach((o, i) => { const bar = $(`#odds-${i}`); if (!bar) return; const n = c?.chances[o.name]; bar.style.setProperty("--n", n ?? 0); bar.dataset.n = n ?? ""; bar.classList.toggle("top", c?.best === o.name); });
}
async function saveReal(row) {
  const [saw, yes] = [...row.querySelectorAll("input")].map(x => x.value.trim()); if (saw && !yes || !saw) if (saw || yes) return;   // wait for the other box
  const d = await send(`/options/${encodeURIComponent(row.dataset.option)}/real`, { yes, saw, audience: crowdId }); if (!d.error) drawReal();
}
function result() {
  $(".progress")?.remove(); const [big, small] = verdictText(), o = option(chosen), why = o.why, todo = S.options.some(x => !x.done);
  const short = c => c.verdict?.kind === "clear" ? cut(c.options.find(o => o.name === c.leader).label, 22) : c.verdict?.kind === "close" ? "close" : "";
  put($("#who"), R.crowds.length > 1 ? R.crowds.map(c => `<button type="button" data-act="audience" data-id="${esc(c.id)}" aria-pressed="${c.id === crowdId}">${esc(c.name)} <span>${esc(short(c))}</span></button>`).join("") : "");
  $("#head h1").textContent = big; put($("#head p"), esc(small) + (S.changed && !running() ? ` This audience has changed since. <button class="link" type="button" data-act="run">Run it again</button>` : ""));
  $("#tabs").style.setProperty("--n", known().length); put($("#tabs"), known().map(x => `<button type="button" class="tab" role="tab" aria-selected="${x === o}" data-act="option" data-option="${esc(x.name)}">${x.words == null ? `<img src="${esc(x.src)}" alt="">` : ""}<span>${esc(x.label)}</span><b>${x.in_100}</b></button>`).join("") + (todo ? '<button type="button" class="tab add" data-act="run"><span>Finish this run</span></button>' : S.room > 0 && known().length < 5 ? '<button type="button" class="tab add" data-act="add"><span>Add an option</span></button>' : ""));
  $(".yes span").textContent = `in 100 would ${S.brief.action}`; $(".yes small").textContent = `likely ${o.likely[0]} to ${o.likely[1]}`; countTo(o.in_100); drawLaunch();
  const voices = [...o.voices].sort((a, b) => ["yes", "torn", "no"].indexOf(a.stance) - ["yes", "torn", "no"].indexOf(b.stance)), points = (h, list) => list?.length ? `<div><h2>${h}</h2><ul>${list.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
  const sides = ["yes", "torn", "no"].map(k => [k, voices.filter(v => v.stance === k)]).filter(([, list]) => list.length);
  $("#asked-who").textContent = `${S.name}, ${S.brief.age_min} to ${S.brief.age_max}`; $("#asked-who").href = `/a/${crowdId}`;
  put($("#detail"), `<div data-part="sure"><section class="range"><h2>Where it could land</h2><p class="soft">The dot is the forecast. Ask real people, and the share who say they would should fall inside the bar about 3 times out of 4. Fewer will actually do it.</p><ul>${known().map(x => `<li${x === o ? ' class="on"' : ""}><span>${esc(x.label)}</span><div style="--low:${x.likely[0]};--high:${x.likely[1]};--at:${x.in_100}"><i></i><b></b></div><em>${x.likely[0]} to ${x.likely[1]}</em></li>`).join("")}<li class="axis" aria-hidden="true"><span></span><div><s>0</s><s>50</s><s>100</s></div><em></em></li></ul></section><section class="sure"><h2>How sure is this?</h2><p class="soft">${o.felt ? "First the AI rates what this crowd feels: how much they need it, how much the price stings, any guilt. Then our own formula turns that into the number, without seeing any real answers. Checked against real shoppers on products it had never seen, it was about 8 points off on average, and when it named a winner, that version really won about 98% of the time. Those were supermarket products, so treat anything else as a first read." : S.alike ? "This is the kind of test Pretest knows best. The forecast first learned from what 712 real shoppers said about other products. Checked on 20 products it had never seen, the number was about 7 points off on average, and when it named a winner, that version really won about 97% of the time." : "Treat it as a first read. Checked against real grocery shoppers, the number was about 9 points off on average. When it named a winner, that version really won about 94% of the time. Other products, sign-ups and headlines are less tested, which is why real visitors get the last word."}${S.learned_from ? ` This forecast learned from ${S.learned_from} real result${S.learned_from === 1 ? "" : "s"} of yours.` : ""}</p></section></div>
    ${why ? `<div class="why" data-part="why">${points("Why they would", why.pull)}${points("Why they wouldn’t", why.push)}<div><h2>Try next</h2><p>${esc(why.next)}</p>${S.room > 0 ? '<button class="btn" type="button" data-act="variant">Write that version</button>' : ""}${o.words ? '<button class="btn" type="button" data-act="better">Write and test four more</button>' : ""}</div></div>` : ""}
    <section data-part="said"><p class="soft">Ten simulated people${Math.abs(voices.filter(v => v.stance === "yes").length * 100 / voices.length - o.in_100) <= 15 ? ", split the way the forecast is" : ""}. Click one to read it all and ask more.</p><div class="sides">${sides.map(([k, list]) => `<div class="${k}"><h2>${list.length} ${SIDE[k]}</h2><ul>${list.map(v => { const p = person(v.person); return `<li><button type="button" class="person" data-act="meet" data-person="${p.id}">${drawing(looks(p), v.stance, HEAD, lineFor(v.stance))}<span><b>${esc(p.name)}</b><span class="soft">${p.age}, ${esc(p.occupation)}</span><p>${esc(v.text)}</p></span></button></li>`; }).join("")}</ul></div>`).join("")}</div></section>
    <section class="after" data-part="real"><div id="check" aria-live="polite"></div><table id="real"><thead><tr><th>Version</th><th>People who saw it</th><th>Who said yes</th>${known().length > 1 ? "<th><span>Chance it’s the best</span></th>" : ""}</tr></thead><tbody>${known().map((x, i) => `<tr data-option="${esc(x.name)}"><td>${esc(cut(x.label, 70))}</td>${[["saw", 1], ["yes", 0]].map(([k, at]) => `<td><input inputmode="numeric" maxlength="11" aria-label="${k === "saw" ? "People who saw" : "Yeses for"} ${esc(cut(x.label, 40))}" value="${x.counts?.[at] ?? ""}" placeholder="0"></td>`).join("")}${known().length > 1 ? `<td><div class="odds" id="odds-${i}"></div></td>` : ""}</tr>`).join("")}</tbody></table></section>`);
  views($("#below"), [...(why ? [["why", "Why"]] : []), ["said", "What they said", voices.length], ["sure", "How sure"], ["real", "Real people"]]); drawReal(); if (talking) drawTalk();
}

// ---------- A conversation with one of the ten ----------
const closeTalk = () => { talking = null; $("#talk").hidden = true; };
function drawTalk(keep) {
  const p = person(talking), o = option(chosen), v = voiceOf(o, talking), key = `${chosen}|${talking}`, el = $("#talk"), typed = keep ? $("input", el)?.value : ""; if (!p) return closeTalk();
  el.hidden = false;
  el.innerHTML = `<div class="portrait" data-place="${esc(main.dataset.at)}" data-crop="${esc(p.id)}"><nav><button class="icon" type="button" data-act="before" aria-label="Previous person">${ICON.left}</button><button class="icon" type="button" data-act="after" aria-label="Next person">${ICON.right}</button><button class="icon" type="button" data-act="close-talk" aria-label="Close">${ICON.close}</button></nav>${drawing(looks(p), v?.stance ?? "calm", "-250 -150 1500 1500", lineFor(v?.stance))}</div>
    <div class="about"><h2>${esc(p.name)}</h2><p class="soft">${p.age}, ${esc(p.occupation)}. ${esc(p.budget_note)}</p></div>
    <div class="thread" aria-live="polite">${v ? `<p class="say">${esc(v.text)}</p>${v.chat.map(c => `<p class="say me">${esc(c.question)}</p><p class="say">${esc(c.answer)}</p>`).join("")}` : '<p class="say soft">They haven’t seen this option yet.</p>'}${thinking.has(key) ? `<p class="say me">${esc(thinking.get(key))}</p><p class="say dots" aria-label="Thinking"><i></i><i></i><i></i></p>` : ""}</div>
    ${v ? `${v.chat.length || thinking.has(key) ? "" : `<div class="quick">${QUICK.map(q => `<button class="btn" type="button" data-act="quick">${q}</button>`).join("")}</div>`}<form><input name="question" maxlength="500" autocomplete="off" aria-label="Ask ${esc(p.name)}" placeholder="Ask a follow-up" value="${esc(typed)}"><button class="btn main">Ask</button></form>` : ""}`;
  const t = $(".thread", el); t.scrollTop = v?.chat.length || thinking.has(key) ? t.scrollHeight : 0;
  paintPlaces(el);
}
async function askThem(question) {
  question = question.trim(); const name = chosen, id = talking, key = `${name}|${id}`; if (!question || thinking.has(key)) return;
  thinking.set(key, question); drawTalk(); const done = await send("/ask", { option: name, person: id, question, audience: crowdId }); thinking.delete(key);
  if (`${chosen}|${talking}` !== key) return; drawTalk(); const box = $("#talk input"); if (done.error) box.value = question; if (crowd.w > 500) box.focus();
}
const step = by => { const list = $("#detail").querySelectorAll(".person"), ids = [...list].map(x => x.dataset.person); talking = ids[(ids.indexOf(talking) + by + ids.length) % ids.length]; drawTalk(); };

// ---------- Running ----------
async function run() {
  if (mode === "compose") { await saveOptions(); if (!S.options.length) { $("#options textarea")?.focus(); return toast("Write at least one option first."); } if (!R.brief.audiences.length) { if (!R.audiences.length) return $("#new-audience").showModal(); $("#asking").open = true; $("#asked input").focus(); return toast("Pick who to ask first."); } }
  const fresh = S.options.find(o => o.in_100 === null) ?? S.options[0]; if ((await send("/run")).error) return;
  crowdId = R.crowds[0].id; take(R); shown = 0; go("run", fresh.name); watch();
}
async function watch() { expect(url);
  const mine = ++show, every = () => R.crowds.flatMap(c => c.options.flatMap(o => o.voices.map(v => ({ ...v, crowd: c.id, key: c.id + o.name + v.person })))), heard = new Set(every().map(v => v.key)), queue = []; let busy = true;
  (async () => { while (busy) { const v = queue.shift(); if (v && mode === "run") { if (v.crowd !== crowdId) { crowdId = v.crowd; take(R); introduce(); hundred.forEach(x => { x.yes = false; }); settle(); } const p = hundred.find(x => x.id === v.person); if (p) { p.yes = v.stance === "yes"; p.mood = v.stance ?? "calm"; speak(p, v.text, 3200); } } await pause(queue.length > 6 ? 500 : 1100); } })();
  let met = S.people.length;
  while (running()) {
    await pause(800); try { take(await (await fetch(`${url}/state`)).json()); } catch { toast("Pretest stopped. Start it again and reload this page."); break; }
    if (S.people.length !== met) { met = S.people.length; introduce(); settle(); }
    for (const v of every()) if (!heard.has(v.key)) { heard.add(v.key); queue.push(v); }
    if (mode === "run") drawRun();
  }
  busy = false; if (mode !== "run" || show !== mine) return; drawBar(); if (S.run.state === "error") return;
  crowdId = R.crowds[0].id; take(R); if (!known().length) return go("compose"); go("result", S.leader); if (S.verdict?.kind === "clear") celebrate();
}
/** Paper falls over the people who said yes, once, when a run ends with a clear winner. */
function celebrate() {
  if (still) return; const wide = crowd.w * option(chosen).in_100 / 100, colours = ["#ff5c35", "#2f6bff", "#ff9ecb", "#1fb866", "#ffc61a"];
  hundred.filter(p => p.side === "yes").forEach(p => crowd.hop(p, 900 + seats[p.seat].x * .5, 1.6));
  for (let i = 0; i < 80; i++) {
    const el = document.createElement("i"), r = Math.random; el.className = "paper"; el.style.left = `${r() * wide}px`; el.style.background = colours[i % 5]; $("#bubbles").append(el);
    el.animate([{ transform: "translateY(-6px)", opacity: 0 }, { opacity: 1, offset: .06 }, { opacity: 1, offset: .75 }, { transform: `translate(${(r() - .5) * 120}px,${crowd.h * (.55 + r() * .4)}px) rotate(${(r() - .5) * 900}deg) rotateX(${r() * 700}deg)`, opacity: 0 }], { duration: 1300 + r() * 900, delay: 350 + r() * 450, easing: "cubic-bezier(.3,.3,.6,1)", fill: "both" }).finished.finally(() => el.remove());
  }
}

// ---------- Everything saves itself ----------
async function saveBrief(id) {
  const value = $(`#${id}`).value; if (value.trim() === S.brief[id]) return;
  await send("/brief", { [id]: value }); drawBar(); if (mode === "compose") drawOptions();
}
let saving = Promise.resolve();
const saveOption = li => saving = saving.then(async () => {
  const box = $("textarea", li), text = box?.value.trim(), name = li.dataset.option; if (!box || text === (option(name)?.words ?? "")) return; if (!text) { box.value = option(name)?.words ?? ""; return; }
  if (/^https?:\/\/\S+$/.test(text)) { toast("Opening the page to take a picture of it"); if (name) await send(`/options/${encodeURIComponent(name)}/remove`); const got = await send("/options", { words: text }); if (got.error && name) await send(`/options/${encodeURIComponent(name)}/restore`); if (!got.error) { document.activeElement?.blur(); $("#toast").hidden = true; } drawOptions(); drawBar(); return; }
  const done = await send(name ? `/options/${encodeURIComponent(name)}` : "/options", name ? { text } : { words: text }); if (done.error) return; if (done.added) li.dataset.option = done.added; drawOptions(); drawBar();
});
const saveOptions = async () => { for (const li of [...$("#options").children]) await saveOption(li); };
async function addPicture(file) {
  if (!file) return; if (!file.type.startsWith("image/")) return toast("That isn’t a picture. PNG, JPG and WebP work.");
  if (mode === "compose") await saveOptions(); const done = await send("/options", { file: new File([file], file.name && file.name !== "image.png" ? file.name : `paste-${Date.now()}.png`, { type: file.type }) }); if (!done.error) { document.activeElement?.blur(); go("compose"); }
}

// ---------- Taking results elsewhere ----------
const markdown = () => [`## ${verdictText()[0]}`, "", verdictText()[1], "", `Audience: ${tidy(S.brief.audience)}.`, "", `| Option | Would ${S.brief.action} (in 100) | Likely |`, "| --- | ---: | ---: |", ...[...known()].sort((a, b) => b.in_100 - a.in_100).map(o => `| ${o.label.replace(/\|/g, "\\|").replace(/\s+/g, " ")} | ${o.in_100} | ${o.likely[0]} to ${o.likely[1]} |`),
  ...known().filter(o => o.why).flatMap(o => ["", `**${o.label.replace(/\s+/g, " ")}**`, ...o.why.pull.map(x => `- Would: ${x}`), ...o.why.push.map(x => `- Wouldn’t: ${x}`), `- Try next: ${o.why.next}`]), "", "_A forecast from simulated people, made with Pretest Labs._"].join("\n");
const json = () => JSON.stringify({ name: S.brief.name, crowd: S.brief, verdict: S.verdict, options: known().map(o => ({ option: o.label, in_100: o.in_100, likely: o.likely, real: o.real, why: o.why, interviews: o.voices.map(v => ({ person: person(v.person)?.name, stance: v.stance, said: v.text })) })) }, null, 2);

function drawBar() {
  if (document.activeElement !== $("#name")) $("#name").value = S.brief.name; document.title = `${S.brief.name} · Pretest Labs`; let here = $(".rail-sub [aria-current]"); if (!here && S.options.length) { here = Object.assign(document.createElement("a"), { className: "rail-row", href: url, innerHTML: "<span></span>" }); here.setAttribute("aria-current", "page"); $(".rail-sub").prepend(here); }
  if (here) { $("span", here).textContent = S.brief.name; $("b", here)?.remove(); if (known().length && !running()) here.insertAdjacentHTML("beforeend", `<b>${Math.max(...known().map(o => o.in_100))}</b>`); }
  const b = (act, text, cls = "") => `<button class="btn ${cls}" type="button" data-act="${act}">${text}</button>`;
  put($("#does"), mode === "compose" ? b("delete", "Delete") : mode === "run" ? (running() ? b("stop", "Stop") : b("edit", "Edit") + b("run", "Carry on", "main")) : b("share", "Share") + b("edit", "Edit test"));
}
const keep = link => { R.links = [...R.links.filter(l => l.id !== link.id), ...(link.on ? [link] : [])]; };
const acts = {
  run, launch, async stop() { await send("/stop"); toast("Stopping after the current answers"); }, results: () => go("result", S.leader), edit: () => go("compose"),
  option(b, e) { const o = option(b.dataset.option); if (o.name === chosen && e?.target.matches("img")) { $("#big img").src = o.src; return $("#big").showModal(); } hush(); go("result", o.name); },
  add() { go("compose"); $("#options").lastChild.querySelector("textarea")?.focus(); }, variant() { const words = option(chosen).words; go("compose"); const box = $("#options").lastChild.querySelector("textarea"); if (box) { box.value = words ?? ""; box.focus(); box.select(); } },
  meet(b) { talking = b.dataset.person; hush(); drawTalk(); }, "close-talk": closeTalk, before: () => step(-1), after: () => step(1), quick: b => askThem(b.textContent),
  picture: () => $("#file").click(), async better() { if (writing) return; writing = true; toast("Writing four new versions…"); const a = await post(`${url}/better`, { audience: crowdId }); writing = false; if (!a.error) location.href = a.url; }, async again() { const a = await post(`${url}/copy`); if (!a.error) location.href = a.url; }, delete: () => $("#gone").showModal(),
  audience(b) { crowdId = b.dataset.id; take(R); closeTalk(); hundred.forEach(p => { p.yes = false; }); go("result", option(chosen)?.name); },
  share(b) { const talk = R.links.reduce((n, l) => n + l.comments.length, 0), m = $("#share"), r = b.getBoundingClientRect(); if (!m.hidden) { m.hidden = true; return; } m.innerHTML = `<button type="button" data-act="public">Share a link${talk ? ` (${talk} comment${talk === 1 ? "" : "s"})` : ""}</button><button type="button" data-act="people">Ask real people</button><button type="button" data-act="again">Make a copy</button><button type="button" data-act="md">Copy as Markdown</button><button type="button" data-act="json">Copy as JSON</button><a href="${url}/results.csv">Download as a spreadsheet</a><a href="${url}/report" target="_blank">Open the report</a>`; m.style.top = r.bottom + 6 + "px"; m.style.right = innerWidth - r.right + "px"; m.hidden = false; },
  people: () => openLink(`${url}/links`, { kind: "vote", audience: crowdId }, keep), public: () => openLink(`${url}/links`, { kind: "result" }, keep),
  sheet() {
    const pick = Object.assign(document.createElement("input"), { type: "file", accept: ".csv,.tsv,.txt,text/csv" });
    pick.onchange = async () => { const body = new FormData(); body.append("file", pick.files[0]); body.append("audience", crowdId); const a = await post(`${url}/import`, body); if (a.error) return; take(a); result(); toast(a.lost.length ? `Filled in ${a.matched}. Not a version here: ${a.lost.join(", ")}` : `Filled in ${a.matched} version${a.matched === 1 ? "" : "s"}`); };
    pick.click();
  },
  md: () => copy(markdown(), "Markdown"), json: () => copy(json(), "JSON"),
  async remove(b) { const name = b.closest("li").dataset.option, label = cut(option(name).label, 30); if ((await send(`/options/${encodeURIComponent(name)}/remove`)).error) return; drawOptions(); drawBar(); toast(`Removed “${label}”`, "Undo", async () => { await send(`/options/${encodeURIComponent(name)}/restore`); if (mode === "compose") drawOptions(); }); },
};
const done = () => mode === "result";
commands.push({ label: "Play out 10 launches", when: () => mode === "result" && S.launches.length, run: () => { main.scrollTop = 0; launch(); } }, { label: "Run test", hint: "⌘↵", when: () => mode === "compose", run }, { label: "Edit this test", hint: "E", when: done, run: acts.edit }, { label: "Copy result as Markdown", when: done, run: acts.md }, { label: "Copy result as JSON", when: done, run: acts.json }, { label: "Open the report", when: done, run: () => open(`${url}/report`) }, { label: "Make a copy", run: acts.again }, { label: "Write and test four more versions", when: () => done() && known().some(o => o.words), run: acts.better }, { label: "Delete this test", run: acts.delete });

document.addEventListener("click", e => { if (!e.target.closest("#asking,dialog")) $("#asking").open = false; const b = e.target.closest("[data-act]"); if (b?.dataset.act !== "share") $("#share").hidden = true; if (b) acts[b.dataset.act](b, e); else if (e.target.closest("#big")) $("#big").close(); });
document.addEventListener("submit", e => { if (e.target.closest("#talk")) { e.preventDefault(); askThem(e.target.question.value); } });
document.addEventListener("focusout", e => { const li = e.target.closest?.("#options li"); if (e.target.id === "situation") saveBrief(e.target.id); else if (li && e.target.matches("textarea")) saveOption(li); });
document.addEventListener("change", e => {
  const { id, value } = e.target;
  if (["action", "name"].includes(id)) saveBrief(id);
  else if (e.target.closest("#asked")) choose([...document.querySelectorAll("#asked input:checked")].map(x => x.value));
  else if (e.target.closest("#real")) saveReal(e.target.closest("tr"));
  else if (id === "file") { addPicture(e.target.files[0]); e.target.value = ""; }
});
made.then = async a => { R.audiences.push(a); await choose([...R.brief.audiences, a.id]); toast(`${a.name} will be asked`); };
document.addEventListener("keydown", e => {
  const t = e.target, typing = t.matches("input,textarea,select"); if ($("dialog[open]")) return;
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && mode === "compose") { e.preventDefault(); return run(); }
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && t.matches("#options textarea")) { e.preventDefault(); const li = t.closest("li"), i = [...li.parentNode.children].indexOf(li); return saveOption(li).then(() => $("#options").children[i + 1]?.querySelector("textarea")?.focus()); }
  if (e.key === "Enter" && t.id === "name") { e.preventDefault(); return t.blur(); }
  if (e.key === "Escape" && $("#asking").open) { $("#asking").open = false; return $("#asking summary").focus(); }
  if (e.key === "Escape") { if (!$("#share").hidden) { $("#share").hidden = true; return; } if (typing && !t.closest("#talk")) return t.blur(); if (talking) closeTalk(); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey || mode !== "result") return;
  const list = known(), by = { ArrowRight: 1, ArrowLeft: -1 }[e.key], n = "123456".indexOf(e.key), walk = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (by) go("result", list[(list.indexOf(option(chosen)) + by + list.length) % list.length].name); else if (n >= 0 && list[n]) go("result", list[n].name); else if (walk && talking) { e.preventDefault(); step(walk); } else if (e.key.toLowerCase() === "e") go("compose");
});
addEventListener("paste", e => { const f = [...e.clipboardData.files][0]; if (f && !running()) { e.preventDefault(); addPicture(f); } });
addEventListener("dragover", e => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); main.classList.add("drop"); } }); addEventListener("dragleave", e => { if (!e.relatedTarget) main.classList.remove("drop"); });
addEventListener("drop", async e => { if (!e.dataTransfer.types.includes("Files")) return; e.preventDefault(); main.classList.remove("drop"); for (const f of e.dataTransfer.files) await addPicture(f); });

// ---------- Point at people, pick them up, talk to the ones who were interviewed ----------
let over = null, grab = null; const canvas = crowd.canvas, spot = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
canvas.addEventListener("pointermove", e => {
  const [x, y] = spot(e);
  if (grab) { if (!grab.up && Math.hypot(x - grab.x, y - grab.y) > 8) { grab.up = true; grab.p.held = true; grab.p.from = null; grab.p.depth = 99; hush(); canvas.setPointerCapture(e.pointerId); } if (grab.up) { grab.p.x = x; grab.p.top = y - grab.p.h * .04; crowd.wake(); } return; }
  if (e.pointerType === "touch" || mode === "run") return; const p = crowd.at(x, y) ?? null; if (p === over) return; over = p; canvas.style.cursor = p ? "pointer" : ""; hush(); if (!p) return;
  const v = mode === "result" && p.met && voiceOf(option(chosen), p.id); v ? speak(p, v.text) : crowd.hop(p);
});
canvas.addEventListener("pointerleave", () => { if (!grab) { over = null; if (mode !== "run") hush(); } });
canvas.addEventListener("pointerdown", e => { const [x, y] = spot(e), p = crowd.at(x, y); if (p && mode !== "run" && e.pointerType !== "touch") grab = { p, x, y, depth: p.depth, home: p.from ? p.to : { x: p.x, top: p.top, h: p.h, flip: p.flip } }; });
const drop = () => { if (!grab) return; const { p, up, home, depth } = grab; grab = null; if (up) { p.held = false; p.depth = depth; crowd.send(p, home); } };
canvas.addEventListener("pointerup", drop); canvas.addEventListener("pointercancel", drop);
canvas.addEventListener("click", e => { const p = crowd.at(...spot(e)); if (mode === "result" && p?.met) { talking = p.id; hush(); drawTalk(); } if (p) crowd.ripple(p); });
let strokes = 0; $("#options").addEventListener("input", () => { if (++strokes % 2) crowd.hop(luck.of(hundred)); });   // someone looks up while you type
crowd.onresize = () => { measure(); settle(true); };

if (running() || S.run.state === "error") { go("run", chosen, true); if (running()) watch(); } else known().length ? go("result", S.leader) : go("compose", null, true);
// Links from the dashboard: #audience/person opens a conversation, #real goes to the result box.
const [to, who] = location.hash.slice(1).split("/");
if (mode === "result" && who) { if (R.crowds.some(c => c.id === to)) { crowdId = to; take(R); go("result", S.leader, true); } if (person(who)) { talking = who; drawTalk(); } } else if (mode === "result" && to === "real") { $("#below [data-view=real]").click(); $("#real").scrollIntoView({ block: "center" }); $("#real input").focus({ preventScroll: true }); }
