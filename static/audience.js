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

const page = $("#people"), GROUNDS = ["sky", "butter", "rose", "sage", "apricot", "sea"];   // a wall of portraits, each on its own ground
if (page) {
  let A = JSON.parse($("#audience-data").textContent), busy = null;
  const url = `/a/${A.id}`, form = $("#who");
  const draw = () => {
    $("#meet").textContent = A.people.length ? "Ten new people" : "Meet them"; $("#meet").disabled = !!busy; $("#meet").hidden = busy === "all"; $("#meet").classList.toggle("main", !A.people.length);
    $("#count").textContent = busy === "all" ? "Finding ten people who fit. This takes about twenty seconds." : A.people.length ? "Every test asks these same ten. Swap anyone who doesn’t feel like your customer." : "Nobody here yet. Meet them now, or let the first test do it.";
    let n = 0; const stand = who => `<div class="stand" data-tint="${GROUNDS[n++ % 6]}">${drawing(who, "calm", "-250 -150 1500 1500", A.people.length ? "#141414" : "#8c8d95")}</div>`;
    page.innerHTML = A.people.length ? A.people.map(p => `<li${busy === p.id || busy === "all" ? ' class="going"' : ""}>${stand(look(A.seed + p.name, { age: p.age, text: `${p.budget_note} ${p.traits}` }))}<button class="btn" type="button" data-swap="${esc(p.id)}" aria-label="Swap ${esc(p.name)}"${busy ? " disabled" : ""}>${busy === p.id ? "Finding" : "Swap"}</button><div><b>${esc(p.name)}, ${p.age}</b><p class="soft" style="margin:0">${esc(p.occupation)}</p><p>${esc(p.traits)}</p><p>${esc(p.budget_note)}</p></div></li>`).join("")
      : Array.from({ length: 10 }, (_, i) => `<li>${stand(look(`${A.id}${i}`))}</li>`).join("");
  };
  const fetchPeople = async (what, path) => { if (busy) return; busy = what; draw(); const a = await post(url + path); busy = null; if (!a.error) A = a; draw(); };
  const save = async () => {
    const before = [A.audience, A.age_min, A.age_max, A.facts].join("|"), a = await post(url, Object.fromEntries(new FormData(form))); if (a.error) return false;
    A = a; for (const key of ["name", "age_min", "age_max"]) form.elements[key].value = A[key]; $("h1").textContent = A.name; draw();
    if (A.people.length && before !== [A.audience, A.age_min, A.age_max, A.facts].join("|")) toast("Saved. These ten were made before that change.", "Meet ten new people", () => fetchPeople("all", "/people")); else toast("Saved"); return true;
  };
  form.addEventListener("submit", e => { e.preventDefault(); save(); });
  $("#meet").addEventListener("click", () => fetchPeople("all", "/people"));
  page.addEventListener("click", e => { const b = e.target.closest("[data-swap]"); if (b) fetchPeople(b.dataset.swap, `/people/${b.dataset.swap}`); });
  draw();
}
