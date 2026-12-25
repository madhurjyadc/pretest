// Making an audience, and the page where you meet its people.
import { post, toast } from "./app.js";
import { drawing, look } from "./people.js";

const $ = (q, el = document) => el.querySelector(q), esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
/** What to do with a new audience. Pages may replace it; without that, you go and meet them. */
export const made = { then: a => { location.href = `/a/${a.id}`; } };

document.addEventListener("submit", async e => {
  const form = e.target.closest("[data-audience]"); if (!form) return; e.preventDefault();
  const a = await post(`/project/${form.dataset.audience}/audiences`, Object.fromEntries(new FormData(form))); if (a.error) return;
  form.closest("dialog").close(); form.reset(); made.then(a);
});

const page = $("#people");
if (page) {
  let A = JSON.parse($("#audience-data").textContent), busy = null;
  const url = `/a/${A.id}`, form = $("#who");
  const portrait = (p, i, lit) => `<div class="stand">${figure(p, i, lit)}</div>`, figure = (p, i, lit) => drawing(p ? look(A.seed + (p.face ?? p.name), { age: p.age, text: `${p.budget_note} ${p.traits}` }) : look(`${A.id}${i}`), lit ? "yes" : "calm", "-250 -150 1500 1500", lit ? null : p ? "#141414" : "#8c8d95");
  const draw = () => {
    const met = A.people.length > 0; $("h1").textContent = A.name; $("#about").textContent = `${A.audience.replace(/\.$/, "")}, aged ${A.age_min} to ${A.age_max}.`;
    $("#meet").textContent = met ? "Ten new people" : "Meet them"; $("#meet").disabled = !!busy; $("#meet").classList.toggle("main", !met);
    $("#count").textContent = busy === "all" ? "Finding ten people who fit. This takes about twenty seconds." : met ? "Every test asks these same ten. Click someone to get to know them." : "Nobody here yet. Meet them now, or let the first test do it.";
    $("#facts").textContent = A.facts || "Survey answers, reviews or support messages make the people and the forecast more like your real customers."; $("[data-know]").textContent = A.facts ? "Edit" : "Add what you know";
    page.innerHTML = met ? A.people.map((p, i) => `<li${busy === p.id || busy === "all" ? ' class="going"' : ""}><button class="one" type="button" data-person="${i}"${busy ? " disabled" : ""}>${portrait(p, i)}<b>${esc(p.name)}, ${p.age}</b><span class="soft">${busy === p.id ? "Finding someone else" : esc(p.occupation)}</span></button></li>`).join("")
      : Array.from({ length: 10 }, (_, i) => `<li>${portrait(null, i)}</li>`).join("");
  };
  const meet = i => { const p = A.people[i]; $("#person").innerHTML = `${portrait(p, i, true)}<div><h2 id="person-h">${esc(p.name)}, ${p.age}</h2><p class="soft">${esc(p.occupation)}</p><p>${esc(p.traits)}</p><p>${esc(p.budget_note)}</p><div class="end"><button class="btn" type="button" data-swap="${esc(p.id)}">Swap for someone else</button><button class="btn" type="button" data-write="${i}">Edit</button><button class="btn main" type="button" data-close>Done</button></div></div>`; $("#person").showModal(); $("#person .main").focus(); };
  const write = i => { const p = A.people[i], field = (name, label, value, most) => `<label>${label}<input name="${name}" maxlength="${most}" autocomplete="off" value="${esc(value)}"></label>`, area = (name, label, value, most) => `<label>${label}<textarea name="${name}" maxlength="${most}" rows="2">${esc(value)}</textarea></label>`;
    $("#person > div:last-child").outerHTML = `<div class="form"><h2 id="person-h">Edit ${esc(p.name)}</h2><form data-person="${esc(p.id)}"><div class="pair">${field("name", "Name", p.name, 60)}${field("age", "Age", p.age, 2)}</div>${field("occupation", "Job", p.occupation, 80)}${area("traits", "What they’re like", p.traits, 400)}${area("budget_note", "How they spend", p.budget_note, 300)}<div class="end"><button class="btn" type="button" data-close>Cancel</button><button class="btn main">Save</button></div></form></div>`; $("#person input").focus(); };
  const know = () => { $("#edit-who").showModal(); form.elements.facts.focus(); };
  const fetchPeople = async (what, path) => { if (busy) return; busy = what; draw(); const a = await post(url + path); busy = null; if (!a.error) A = a; draw(); };
  const save = async () => {
    const before = [A.audience, A.age_min, A.age_max, A.facts].join("|"), a = await post(url, Object.fromEntries(new FormData(form))); if (a.error) return false;
    A = a; for (const key of ["name", "age_min", "age_max"]) form.elements[key].value = A[key]; $("#edit-who").close(); draw();
    if (A.people.length && before !== [A.audience, A.age_min, A.age_max, A.facts].join("|")) toast("Saved. These ten were made before that change.", "Meet ten new people", () => fetchPeople("all", "/people")); else toast("Saved"); return true;
  };
  // Point at someone and they come into colour.
  const glow = (e, lit) => { const b = e.target.closest?.("[data-person]"); if (b && !busy && !b.contains(e.relatedTarget)) $(".stand", b).innerHTML = figure(A.people[+b.dataset.person], +b.dataset.person, lit); };
  for (const [what, lit] of [["pointerover", true], ["pointerout", false], ["focusin", true], ["focusout", false]]) page.addEventListener(what, e => glow(e, lit));
  form.addEventListener("submit", e => { e.preventDefault(); save(); });
  $("#meet").addEventListener("click", () => fetchPeople("all", "/people"));
  page.addEventListener("click", e => { const b = e.target.closest("[data-person]"); if (b) meet(+b.dataset.person); });
  $("#person").addEventListener("click", e => { const b = e.target.closest("[data-swap]"); if (b) { $("#person").close(); fetchPeople(b.dataset.swap, `/people/${b.dataset.swap}`); } const w = e.target.closest("[data-write]"); if (w) write(+w.dataset.write); });
  $("#person").addEventListener("submit", async e => { e.preventDefault(); const a = await post(`${url}/people/${e.target.dataset.person}/edit`, Object.fromEntries(new FormData(e.target))); if (a.error) return; A = a; $("#person").close(); draw(); toast("Saved. The next test asks them like this."); });
  $("[data-know]").addEventListener("click", know);
  draw(); if (location.hash === "#know") know();
}
