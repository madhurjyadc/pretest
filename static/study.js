// A question or a search for a price: draws the result, and waits for it while the crowd answers.
import { commands, copy, expect, post, toast, views } from "./app.js";
import { drawing, look } from "./people.js";
import { openLink } from "./links.js";

const $ = q => document.querySelector(q), esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const others = JSON.parse($("#others").textContent), isPrice = () => S.kind === "price", isHeads = () => S.kind === "headline", running = () => S.run.state === "running";
let S = JSON.parse($("#state").textContent); const url = `/s/${S.id}`;
const money = n => { const text = Number.isInteger(n) ? n.toLocaleString("en") : n.toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 }); return /[a-z]$/i.test(S.currency) ? `${S.currency} ${text}` : S.currency + text; };
const many = () => S.crowds.length > 1, act = () => S.action === "buy" ? "buy" : "sign up", tidy = s => s.trim().replace(/[.?]$/, "");

function words() {
  const c = S.crowds[0], left = S.audiences.length - S.crowds.length;
  if (running()) return ["Asking your crowd", S.run.total ? `Step ${Math.min(S.run.done + 1, S.run.total)} of ${S.run.total}. This takes about half a minute for each audience.` : "Getting everyone together."];
  if (S.run.state === "error") return ["The crowd stopped answering", S.run.error];
  if (!c) return ["Nobody has been asked yet", "Run it to see what they say."];
  const who = many() ? `Asked: ${S.crowds.map(x => x.crowd.name).join(" and ")}.` : "", waiting = left > 0 ? ` ${left} audience${left === 1 ? " hasn’t" : "s haven’t"} answered yet.` : "";
  if (isPrice()) {
    if (many()) return [S.headline, `${S.crowds.map(x => `${x.crowd.name}: about ${money(x.price)}`).join(". ")}.${S.crowds.some(x => x.edge === "high") ? " That is the highest price you asked about, so try higher ones too." : ""}${waiting}`];
    const range = c.low === c.high ? "" : ` Anything from ${money(c.low)} to ${money(c.high)} earns nearly as much.`, edge = c.edge === "high" ? " That is the highest price you asked about, so try higher ones too." : c.edge === "low" ? " That is the lowest price you asked about, so try lower ones too." : "";
    return [S.headline, `At that price ${c.share} in 100 would ${act()}.${range}${edge} ${who}${waiting}`];
  }
  const short = /too close to call$/.test(S.headline) ? "Too close to call" : S.headline, best = `“${tidy(S.choices[c.top])}”`;
  if (isHeads() && !many()) return [short, `${c.clear ? `It should win about ${c.chance} times in 100, with about ${c.more}% more clicks than the next one.` : `${best} would win only about ${c.chance} times in 100. Try bolder differences between them.`} ${who}`];
  if (isHeads()) return [short, `${S.crowds.map(x => `${x.crowd.name}: “${tidy(S.choices[x.top])}” wins ${x.chance} times in 100`).join(". ")}.${waiting}`];
  const n = c.in_100[c.top], next = c.in_100[c.second];
  if (S.scale) return [S.headline, `${c.high} in 100 give one of the two highest marks. ${who}${waiting}`];
  if (many()) return [short, `${S.crowds.map(x => `${x.crowd.name}: “${tidy(S.choices[x.top])}”, ${x.in_100[x.top]} in 100`).join(". ")}.${waiting}`];
  return [short, `${n} in 100 pick ${c.clear ? "it" : best}, against ${next} for “${tidy(S.choices[c.second])}”. ${c.clear ? `It should come first about ${c.chance} times in 100.` : "Ask real people before you decide."} ${who}${waiting}`];
}

function answers() {
  const order = S.choices.map((_, i) => i); if (isHeads()) order.sort((i, j) => S.crowds[0].in_100[j] - S.crowds[0].in_100[i]);
  const about = isHeads() ? "How many times in 100 each one would win, if one of them really is better. Click rates are for a big news site, so compare them with each other." : "Out of 100 people. The thin line shows where the real number should land, about 4 times out of 5.";
  const row = (c, i) => `<div class="share${c.top === i ? " top" : ""}">${many() ? `<small>${esc(c.crowd.name)}</small>` : ""}<div class="track" style="--n:${c.in_100[i]}${c.likely ? `;--low:${c.likely[i][0]};--high:${c.likely[i][1]}` : ""}"><i></i>${c.likely ? "<u></u>" : ""}</div><b>${c.in_100[i]}</b>${c.clicks ? `<small>About ${Math.round(c.clicks[i])} clicks per 1,000 visitors</small>` : ""}</div>`;
  return `<section><p class="soft">${about}</p><ul class="answers">${order.map(i => `<li data-answer="${i}"><div><h3>${esc(S.choices[i])}</h3>${many() ? "" : `<p>${esc(S.crowds[0].why[i])}</p>`}</div><div>${S.crowds.map(c => row(c, i)).join("")}</div></li>`).join("")}</ul></section>`;
}
function priceTable() {
  return S.crowds.map(c => `<section class="part"><h2>${many() ? esc(c.crowd.name) : "Every price you asked about"}</h2><table class="prices"><thead><tr><th>Price</th><th>Would ${act()}, in 100</th><th>${S.cost ? "Profit" : "Brings in"} from 100 people</th></tr></thead><tbody>${S.prices.map((p, i) => `<tr${p >= c.low && p <= c.high ? ' class="near"' : ""}><td>${money(p)}</td><td>${c.in_100[i]}</td><td>${money(Math.round(c.earn[i]))}</td></tr>`).join("")}</tbody></table></section>`).join("");
}
const round = n => { const p = 10 ** Math.floor(Math.log10(n)), k = n / p; return (k <= 1 ? 1 : k <= 2 ? 2 : k <= 5 ? 5 : 10) * p; };   // 1, 2, 5, 10, 20, 50 ... read easily
function chart() {
  const el = $("#chart"); if (!el) return; const w = el.clientWidth, h = 300, pad = { l: 52, r: many() ? 130 : 16, t: 34, b: 30 }, all = S.crowds.flatMap(c => c.line.map(p => p[2])), most = Math.max(...all, 1), step = round((most - Math.min(...all, 0)) / 4), top = Math.ceil(most / step) * step, low = Math.floor(Math.min(...all, 0) / step) * step, [a, b] = [S.prices[0], S.prices.at(-1)];
  const x = p => pad.l + (w - pad.l - pad.r) * (p - a) / (b - a), y = e => pad.t + (h - pad.t - pad.b) * (1 - (e - low) / (top - low)), c = S.crowds[0], at = x(c.price), side = at < 180 ? "start" : at > w - 120 ? "end" : "middle";
  const names = S.crowds.map(k => ({ name: k.crowd.name.slice(0, 16), at: y(k.line.at(-1)[2]) + 4 })).sort((p, q) => p.at - q.at); names.forEach((n, i) => { if (i) n.at = Math.max(n.at, names[i - 1].at + 17); });
  const ticks = S.prices.filter((_, i) => w > 560 || i % 2 === 0), lines = Array.from({ length: Math.round((top - low) / step) + 1 }, (_, i) => low + i * step), way = k => k.line.map(p => `${x(p[0]).toFixed(1)} ${y(p[2]).toFixed(1)}`).join("L");
  el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(`What each price brings in from 100 people. The best is about ${money(c.price)}.`)}">${many() ? "" : `<rect class="good" x="${x(c.low)}" y="${pad.t - 6}" width="${Math.max(2, x(c.high) - x(c.low))}" height="${h - pad.t - pad.b + 6}" rx="6"/>`}
    ${lines.map(n => `<line class="grid${n ? "" : " zero"}" x1="${pad.l}" x2="${w - pad.r}" y1="${y(n)}" y2="${y(n)}"/><text x="${pad.l - 10}" y="${y(n) + 4}" text-anchor="end">${money(n)}</text>`).join("")}
    ${S.crowds.map((k, i) => `<path class="${i ? "other" : ""}" pathLength="1" d="M${way(k)}"/>`).join("")}${many() ? names.map(n => `<text x="${w - pad.r + 14}" y="${n.at}">${esc(n.name)}</text>`).join("") : ""}
    <line class="here" y1="${pad.t - 6}" y2="${h - pad.b}" visibility="hidden"/>${S.crowds.map((k, i) => `<circle class="${i ? "other" : ""}" cx="${x(k.price)}" cy="${y(k.earns)}" r="6"/>`).join("")}${many() ? "" : `<text class="say" x="${at}" y="${y(c.earns) - 14}" text-anchor="${side}">${money(c.price)} brings in the most</text>`}
    ${ticks.map((p, i) => `<text x="${x(p)}" y="${h - 6}" text-anchor="${i === ticks.length - 1 && w - x(p) < 30 ? "end" : "middle"}">${money(p)}</text>`).join("")}</svg><div class="read" hidden></div>`;
  // Point anywhere to read that price. The same numbers for the prices you asked about are in the table below.
  const line = el.querySelector(".here"), box = el.querySelector(".read"), off = () => { box.hidden = true; line.setAttribute("visibility", "hidden"); light(null); };
  el.onpointermove = e => {
    const from = el.getBoundingClientRect(), price = a + (b - a) * (e.clientX - from.left - pad.l) / (w - pad.l - pad.r); if (price < a - (b - a) * .02 || price > b + (b - a) * .02) return off();
    const spots = S.crowds.map(k => k.line.reduce((p, q) => Math.abs(q[0] - price) < Math.abs(p[0] - price) ? q : p)), px = x(spots[0][0]);
    line.setAttribute("x1", px); line.setAttribute("x2", px); line.setAttribute("visibility", "visible"); box.hidden = false;
    box.innerHTML = `<b>${money(b - a > 20 ? Math.round(spots[0][0]) : Math.round(spots[0][0] * 100) / 100)}</b>${spots.map((p, i) => `<span>${many() ? `<i class="${i ? "other" : ""}"></i>${esc(S.crowds[i].crowd.name)}: ` : ""}${money(Math.round(p[2]))}</span>`).join("")}<span class="soft">from 100 people</span>${many() ? "" : `<span class="soft">${Math.round(spots[0][1])} of them would ${act()}</span>`}`;
    light(whoSaid(a => a > 0 && S.prices[a - 1] >= price));
    box.style.translate = `${Math.max(0, Math.min(w - box.offsetWidth, px + (px > w / 2 ? -box.offsetWidth - 14 : 14)))}px`;
  };
  el.onpointerleave = off;
}
const faceOf = (c, p) => { const yes = isPrice() ? c.people[p.id].answer > 0 : true; return drawing(look(c.crowd.seed + (p.face ?? p.name), { age: p.age, text: `${p.budget_note} ${p.traits}` }), yes ? "yes" : "no", "130 -110 760 760", yes ? null : pencilOf()); };
const pencilOf = () => getComputedStyle(document.body).getPropertyValue("--pencil").trim();
function people() {
  return `<p class="soft">Ten simulated people, split the way the forecast is. They give the reasons, not the number.</p>${S.crowds.map(c => `<section>${many() ? `<h2>${esc(c.crowd.name)}</h2>` : ""}<ul class="quotes">${c.crowd.people.filter(p => c.people[p.id]).sort((p, q) => c.people[p.id].answer - c.people[q.id].answer).map(p => `<li data-person="${esc(`${c.id}/${p.id}`)}">${faceOf(c, p)}<div><b>${esc(c.asked[c.people[p.id].answer])}</b><span class="soft">${esc(p.name)}, ${p.age}</span><p>${esc(c.people[p.id].said)}</p></div></li>`).join("")}</ul></section>`).join("")}`;
}
/** Everyone who gave an answer, or who would still pay a price. */
const whoSaid = fits => new Set(S.crowds.flatMap(c => Object.entries(c.people).filter(([, said]) => fits(said.answer)).map(([id]) => `${c.id}/${id}`)));
let shining = "";
function light(set) { const key = set ? [...set].join() : ""; if (key === shining && !!set === !!lightOn) return; shining = key; lightOn = !!set; $(".room").dispatchEvent(new CustomEvent("light", { detail: set })); }
let lightOn = false;
function reality() {
  const c = S.crowds, answers = S.crowds.some(k => k.real), ask = S.crowds.map(k => `<button class="btn" type="button" data-real="${esc(k.id)}">${many() ? `Ask real ${esc(k.crowd.name)}` : "Ask real people with a link"}</button>`).join("");
  const all = k => !k.real ? 0 : isPrice() ? k.real.reduce((n, r) => n + r[1], 0) : k.real.reduce((n, r) => n + r, 0);
  const cell = (k, i) => !k.real ? "–" : isPrice() ? (k.real[i][1] ? `${Math.round(100 * k.real[i][0] / k.real[i][1])} <span class="soft">of ${k.real[i][1]} asked</span>` : "–") : all(k) ? Math.round(100 * k.real[i] / all(k)) : "–";
  const table = k => !k.real ? "" : `<table class="prices"><thead><tr><th>${many() ? esc(k.crowd.name) : isPrice() ? "Price" : "Answer"}</th><th>Forecast</th><th>Real people, in 100</th></tr></thead><tbody>${(isPrice() ? S.prices.map(money) : S.choices).map((x, i) => `<tr><td>${esc(x)}</td><td>${isHeads() ? Math.round(100 * k.clicks[i] / k.clicks.reduce((a, b) => a + b, 0)) : k.in_100[i]}</td><td>${cell(k, i)}</td></tr>`).join("")}</tbody></table>`;
  const n = c.reduce((sum, k) => sum + all(k), 0);
  return `<section id="real"><h2>${n ? `${n.toLocaleString("en")} real ${n === 1 ? "person has" : "people have"} answered` : "Settle it with real people"}</h2><p class="soft">${n && n < 50 ? "Too few to go by yet. After about 50 answers the real numbers start to mean something." : n ? "Trust these over the forecast." : isPrice() ? "Everyone who opens the link sees one price and says yes or no." : "Send a link to people like your audience. Their answers show up here next to the forecast."}</p>${answers ? c.map(table).join("") : ""}<div class="ask-more">${ask}</div></section>`;
}
function another() {
  const more = others.filter(o => !S.audiences.includes(o.id));
  return more.length && S.audiences.length < 4 ? `<section class="part"><h2>Would someone else answer differently?</h2><p class="soft">Ask another audience the same thing and see them side by side.</p><div class="ask-more">${more.map(o => `<button class="btn" type="button" data-ask="${esc(o.id)}">Ask ${esc(o.name)}</button>`).join("")}</div></section>` : "";
}
const sure = () => `<section><h2>How sure is this?</h2><p class="soft">${isPrice() ? "Treat it as a strong first guess. On eight real supermarket products it had never seen, the price it picked earned 91% of what the best price would have, on average. The worst pick earned 62%. Other kinds of products are untested, and fewer people buy than say they would, so compare the prices with each other and don’t plan your income on them." : isHeads() ? "On 300 real headline tests it had never seen, each with one clear winner, it picked that winner 9 times out of 10. When it was over 90 in 100 sure, it was right 98 times in 100. Many real headline tests end in a draw though, and those were from one US news site between 2013 and 2015, so check the winner with real visitors. Real tests come from the <a href=\"https://osf.io/jd64p/\" target=\"_blank\" rel=\"noopener\">Upworthy Research Archive</a> (CC BY 4.0)." : "Treat it as a first read. On 47 questions from six real surveys it had never seen, about money, jobs, trust and habits, the forecast was about 6 points off on average. The answer it put first really came first about 2 times out of 3, so look at how far apart the answers are."}</p></section>`;
function draw() {
  const [big, small] = words(), done = S.crowds.length && !running();
  $("#asked").textContent = isPrice() ? S.what : S.text; $("#big").textContent = big; $("#small").textContent = small;
  $("#progress").hidden = !running(); $("#progress i").style.width = `${S.run.total ? Math.max(4, 100 * S.run.done / S.run.total) : 4}%`;
  const b = (what, text, cls = "") => `<button class="btn ${cls}" type="button" data-do="${what}">${text}</button>`, open = S.audiences.length > S.crowds.length;
  $("#does").innerHTML = running() ? "" : `${done ? b("share", "Share") : b("delete", "Delete")}${b("edit", "Change")}${done && isHeads() ? b("better", "Write better ones", "main") : ""}${open ? b("run", S.run.state === "error" ? "Try again" : "Run", "main") : ""}`;
  const more = done ? another() : "", first = !done ? "" : isPrice() ? `<section><p class="soft">What each price ${S.cost ? "earns you" : "brings in"} from every 100 people who see it${S.cost ? `, after a cost of ${money(S.cost)} each` : ""}.${many() ? "" : " Prices in the coloured area do nearly as well as the best."}</p><div class="chart fresh" id="chart"></div><form class="cost" id="cost"><label for="each">What does one cost you?</label><input id="each" name="cost" inputmode="decimal" autocomplete="off" placeholder="0" value="${S.cost || ""}"><button class="btn">Update</button></form></section>${priceTable()}` : answers();
  $("#below").hidden = !done; if (!done) return;
  const part = (id, html) => `<div data-part="${id}">${html}</div>`; $("#detail").innerHTML = part("first", first + more) + part("said", people()) + part("sure", sure()) + part("real", reality());
  views($("#below"), [["first", isPrice() ? "Prices" : isHeads() ? "Headlines" : "Answers"], ["said", "What they said", S.crowds.reduce((n, c) => n + Object.keys(c.people).length, 0)], ["sure", "How sure"], ["real", "Real people"]]);
  chart();
}
async function wait() {
  expect(url);
  while (running()) { await new Promise(r => setTimeout(r, 900)); try { S = await (await fetch(`${url}/state`)).json(); } catch { toast("Pretest stopped. Start it again and reload this page."); return; } if (running()) draw(); }
  if (S.run.state === "error") draw(); else location.reload();
}
const markdown = () => [`## ${words()[0]}`, "", `${isPrice() ? S.what : S.text}`, "", words()[1], "", ...(isPrice() ? S.crowds.flatMap(c => [`| Price | Would ${act()} (in 100) | From 100 people |`, "| ---: | ---: | ---: |", ...S.prices.map((p, i) => `| ${money(p)} | ${c.in_100[i]} | ${money(Math.round(c.earn[i]))} |`), ""]) : [`| Answer | ${S.crowds.map(c => c.crowd.name).join(" | ")} |`, `| --- |${" ---: |".repeat(S.crowds.length)}`, ...S.choices.map((x, i) => `| ${x.replace(/\|/g, "\\|")} | ${S.crowds.map(c => c.in_100[i]).join(" | ")} |`), ""]), "_A forecast from simulated people, made with Pretest Labs._"].join("\n");
const go = async fields => { const a = await post(`${url}/run`, fields); if (a.error) return; S = a; draw(); scrollTo(0, 0); $("#main").scrollTop = 0; wait(); };
const keep = link => { S.links = [...S.links.filter(l => l.id !== link.id), ...(link.on ? [link] : [])]; };
const does = {
  share(b) { const m = $("#share"), r = b.getBoundingClientRect(), n = S.links.reduce((sum, l) => sum + l.comments.length, 0); if (!m.hidden) { m.hidden = true; return; } const item = (what, text) => `<button type="button" data-do="${what}">${text}</button>`; m.innerHTML = item("public", `Share a link${n ? ` (${n} comment${n === 1 ? "" : "s"})` : ""}`) + item("copy", "Copy as Markdown") + `<a href="${url}/results.csv">Download as a spreadsheet</a>` + item("again", "Make a copy") + item("delete", "Delete"); m.style.top = r.bottom + 6 + "px"; m.style.right = innerWidth - r.right + "px"; m.hidden = false; },
  public: () => openLink(`${url}/links`, { kind: "result" }, keep), better: async () => { toast("Writing four new headlines…"); const a = await post(`${url}/better`); if (!a.error) location.href = a.url; }, again: async () => { const a = await post(`${url}/copy`); if (!a.error) location.href = a.url; }, delete: () => $("#gone").showModal(), edit: () => $("#edit").showModal(), copy: () => copy(markdown(), "Result"), run: () => go({}) };
document.addEventListener("click", e => { const b = e.target.closest("[data-do],[data-ask],[data-real]"); if (b?.dataset.do !== "share") $("#share").hidden = true; if (b?.dataset.do) does[b.dataset.do](b); else if (b?.dataset.real) openLink(`${url}/links`, { kind: "vote", audience: b.dataset.real }, keep); else if (b) go({ audience: b.dataset.ask }); });
document.addEventListener("submit", async e => {
  if (e.target.id === "edit-form") { e.preventDefault(); const a = await post(url, Object.fromEntries(new FormData(e.target))); if (!a.error) { S = a; $("#edit").close(); draw(); wait(); } }
  else if (e.target.id === "cost") { e.preventDefault(); const a = await post(url, { cost: e.target.cost.value }); if (!a.error) { S = a; draw(); } }
});
// Point at an answer or at someone's words, and the people it came from light up in the room.
$("#detail").addEventListener("pointerover", e => { if (e.target.closest("#chart")) return; const a = e.target.closest("[data-answer]"), p = e.target.closest("[data-person]"); light(a ? whoSaid(x => x === +a.dataset.answer) : p ? new Set([p.dataset.person]) : null); });
$("#detail").addEventListener("pointerleave", () => light(null));
addEventListener("resize", chart); commands.push({ label: "Copy result as Markdown", when: () => S.crowds.length, run: does.copy }, { label: "Make a copy", run: does.again }, { label: "Write better headlines", when: () => isHeads() && S.crowds.length, run: does.better }, { label: "Delete this", run: does.delete });
draw(); if (running()) wait();
