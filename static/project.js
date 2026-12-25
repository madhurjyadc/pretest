// The dashboard of a project: write or drop something in the box, and a test starts.
import { commands, copy, post, toast } from "./app.js";
import { openLink } from "./links.js";
import { strip } from "./people.js";
import "./audience.js";

const $ = q => document.querySelector(q), box = $("#show"), home = location.pathname;
document.querySelectorAll("canvas[data-seed]").forEach(c => strip(c, c.dataset.share === "" ? null : +c.dataset.share, c.dataset.seed, +(c.dataset.count ?? 30), c.dataset.count ? 1 : 2));
$("#invite")?.addEventListener("click", () => { $("#team").close(); openLink(`${home}/invite`, {}, () => {}); });
$("#copy-code")?.addEventListener("click", () => copy($("#code").textContent, "Command"));
if (box) commands.push({ label: "Project settings", run: () => { location.href = `${home}/settings`; } }, { label: "Run a test from your code", run: () => $("#code-box").showModal() });
if ($("[data-live]")) setTimeout(() => { if (!$("dialog[open]") && !box?.words.value) location.reload(); }, 8000);

if (box) {
  let pictures = [], busy = false; const words = box.words;
  const draw = () => { $("#pictures").replaceChildren(...pictures.map((f, i) => { const li = document.createElement("li"), b = document.createElement("button"), img = new Image(); b.type = "button"; b.ariaLabel = `Remove ${f.name}`; img.alt = ""; img.src = URL.createObjectURL(f); b.append(img); b.onclick = () => { pictures.splice(i, 1); draw(); }; li.append(b); return li; })); };
  const add = files => { const good = [...files].filter(f => f.type.startsWith("image/")); if (good.length < files.length) toast("That isn’t a picture. PNG, JPG and WebP work."); pictures.push(...good); draw(); words.focus(); };
  // The same box compares versions, asks a question or looks for a price.
  const HINTS = { versions: "Pictures, links, names or offers. One version per line.", headline: "See which one gets the most clicks. It learns from 100 real headline tests first.", question: "See how many in 100 would pick each answer, and why.", price: "Seven prices are tried in between, to find the one that brings in the most." };
  const mode = () => box.dataset.mode, fields = () => box.querySelector(`[data-for=${mode()}]`);
  const turn = (to, quietly) => { box.dataset.mode = to; for (const f of box.querySelectorAll("[data-for]")) f.disabled = f.dataset.for !== to; for (const b of box.querySelectorAll(".modes button")) b.ariaPressed = b.dataset.mode === to; $("#hint").textContent = HINTS[to]; $("#pick").hidden = to !== "versions"; $("#ask").textContent = to === "versions" ? "Continue" : "Ask them"; if (!quietly) fields().querySelector("textarea").focus({ preventScroll: true }); };
  box.querySelector(".modes").addEventListener("click", e => { const b = e.target.closest("button"); if (b) turn(b.dataset.mode); });
  if (box.dataset.start !== "versions") turn(box.dataset.start, true);
  $("#scale").addEventListener("change", e => { box.querySelector("textarea.small").hidden = !!e.target.value; });
  for (const [label, to] of [["Test headlines", "headline"], ["Ask a question", "question"], ["Find a price", "price"]]) commands.push({ label, run: () => turn(to) });
  const study = async () => { const first = [...fields().querySelectorAll("textarea,input")].find(x => !x.hidden && !x.value.trim()); if (first) return first.focus(); busy = true; $("#ask").disabled = true; const body = new FormData(box); body.set("kind", mode()); const made = await post(`${home}/studies`, body); busy = false; $("#ask").disabled = false; if (!made.error) location.href = made.url; };
  const show = async run => {
    if (busy) return; if (mode() !== "versions") return study(); if (!words.value.trim() && !pictures.length) return words.focus();
    busy = true; $("#ask").disabled = true; if (/^\s*https?:/m.test(words.value)) toast("Opening the page to take a picture of it");
    const body = new FormData(); body.append("words", words.value); pictures.forEach(f => body.append("file", f, f.name || "picture.png"));
    const made = await post(`${home}/show`, body); busy = false; $("#ask").disabled = false; if (made.error) return;
    if (run) await post(`${made.url}/run`); words.value = ""; location.href = made.url;
  };
  box.addEventListener("submit", e => { e.preventDefault(); show(); });
  box.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing && (e.metaKey || e.ctrlKey)) { e.preventDefault(); show(true); } });
  $("#pick").addEventListener("click", () => $("#file").click()); $("#file").addEventListener("change", e => { add(e.target.files); e.target.value = ""; });
  addEventListener("paste", e => { if (e.clipboardData.files.length && !$("dialog[open]")) { e.preventDefault(); add(e.clipboardData.files); } });
  addEventListener("dragover", e => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); document.body.classList.add("drop"); } }); addEventListener("dragleave", e => { if (!e.relatedTarget) document.body.classList.remove("drop"); });
  addEventListener("drop", e => { document.body.classList.remove("drop"); if (e.dataTransfer.files.length) { e.preventDefault(); add(e.dataTransfer.files); } });
}
