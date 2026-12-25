// Your settings and a project's settings: every change is saved as you make it, and shows at once.
import { copy, post, toast } from "./app.js";
import { dress, strip } from "./people.js";
import { paintPlaces } from "./places.js";

const $ = q => document.querySelector(q), root = document.documentElement, scene = $(".settings .art canvas"), project = $("[data-project]")?.dataset.project;
let crowd = strip(scene, +scene.dataset.share, scene.dataset.seed, innerWidth < 700 ? 10 : 22, 1);
const again = () => { const fresh = scene.cloneNode(); $(".settings .art canvas").replaceWith(fresh); crowd = strip(fresh, +scene.dataset.share, scene.dataset.seed, innerWidth < 700 ? 10 : 22, 1); };

// ---------- Yours ----------
$("#prefs")?.addEventListener("change", async e => {
  const { name, value } = e.target;
  if (name === "alerts" && value === "on" && "Notification" in window && await Notification.requestPermission() !== "granted") { $("[name=alerts][value=off]").checked = true; return toast("Your browser doesn’t allow messages from here. You can change that next to the address."); }
  if (name !== "currency") root.dataset[name] = value;
  if (name === "clothes") { dress(value); again(); }
  await post("/account/prefs", { [name]: value }); if (["order", "currency", "start", "action", "motion"].includes(name)) toast("Saved");
});
$("#prefs")?.addEventListener("submit", e => { e.preventDefault(); document.activeElement.blur(); });
$("#rename")?.addEventListener("submit", async e => { e.preventDefault(); const a = await post("/account/name", { name: e.target.name.value }); if (!a.error) { $("#me summary span").textContent = a.name; toast("Saved"); } });
$("#copy-key")?.addEventListener("click", e => copy(e.target.dataset.key, "Key"));
$("#new-key")?.addEventListener("click", async () => { const a = await post("/account/key"); if (!a.error) { $("#copy-key").dataset.key = a.key; toast("The old key no longer works."); } });
$("#leave-form")?.addEventListener("submit", async e => { e.preventDefault(); const a = await post("/account/delete", { sure: e.target.sure.value }); if (!a.error) location.href = a.url; });

// ---------- A project's ----------
for (const form of document.querySelectorAll("form.auto")) {
  form.addEventListener("submit", e => { e.preventDefault(); document.activeElement.blur(); });
  form.addEventListener("change", async e => {
    const { name, value } = e.target, all = Object.fromEntries(new FormData(form)), a = await post(`/project/${project}`, "whole" in form.dataset ? all : { [name]: value }); if (a.error) return;
    if (name === "tint") document.body.dataset.tint = value; if (name === "place") $(".settings .art").dataset.place = value;
    if (name === "tint" || name === "place") { paintPlaces(document); again(); } else toast("Saved");
  });
}
$("#news-form")?.addEventListener("submit", async e => { e.preventDefault(); if (!(await post(`/project/${project}`, { news: e.target.news.value })).error) location.reload(); });
$("#unplug")?.addEventListener("click", async () => { if (!(await post(`/project/${project}`, { news: "" })).error) location.reload(); });
$("#try")?.addEventListener("click", async () => { if (!(await post(`/project/${project}/news/try`)).error) toast("Sent. Have a look there."); });
document.addEventListener("click", e => { const b = e.target.closest("[data-copy]"); if (b) copy($(`#${b.dataset.copy}`).textContent, "Code"); });
