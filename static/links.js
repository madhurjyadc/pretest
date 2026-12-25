// The two links a result can have: one for real people to answer, one for anyone to read and comment on.
import { copy, post, toast } from "./app.js";

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
const box = Object.assign(document.createElement("dialog"), { className: "ask form links" }); document.body.append(box);
const TEXT = {
  vote: ["Ask real people", "Send this link to people like your audience. Each one answers once, without an account, and the answers are counted here."],
  result: ["Share this result", "Anyone with this link can read the result. They can’t change anything."],
  join: ["Invite people", "Whoever opens this link and signs in can see and change everything in this project."],
};
const here = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
let link, changed;

function draw() {
  const [title, about] = TEXT[link.kind], check = (name, label, on) => `<label class="tick"><input type="checkbox" name="${name}"${on ? " checked" : ""}><span>${label}</span></label>`;
  box.innerHTML = `<h2>${title}</h2><p>${about}</p>${here ? `<p class="note">Pretest runs on this computer, so this link only opens here for now. It works for everyone once Pretest is online.</p>` : ""}
    <div class="url"><input readonly aria-label="Link" value="${esc(link.url)}"><button class="btn" type="button" data-link="copy">Copy</button><a class="btn" href="${esc(link.url)}" target="_blank" rel="noopener">Open</a></div>
    ${link.kind === "vote" ? `<label>Say something first <span class="soft">Optional</span><input name="hello" maxlength="300" autocomplete="off" placeholder="We’re choosing a new design. This takes ten seconds." value="${esc(link.hello)}"></label><label>Say thanks <span class="soft">Optional</span><input name="thanks" maxlength="300" autocomplete="off" placeholder="Your answer is counted. You can close this page." value="${esc(link.thanks)}"></label>` : ""}
    ${link.kind === "result" ? check("quiet", "Let people comment", !link.quiet) : ""}
    ${link.comments.length ? `<ul class="said">${link.comments.map(c => `<li><div><b>${esc(c.name)}</b> <span class="soft">${esc(c.at)}</span><p>${esc(c.words)}</p></div><button class="icon" type="button" data-link="forget" data-id="${esc(c.id)}" aria-label="Delete this comment"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 5 10 10M15 5 5 15"/></svg></button></li>`).join("")}</ul>` : ""}
    <div class="end"><button class="btn" type="button" data-link="off" style="margin-right:auto">Turn off link</button><button class="btn main" type="button" data-link="close">Done</button></div>`;
}
const take = a => { if (a.error) return false; link = a; changed(link); return true; };

/** Makes the link if there is none yet, and opens its settings. onchange gets the link after every change. */
export async function openLink(address, fields, onchange) {
  const made = await post(address, fields); changed = onchange; if (!take(made)) return; draw(); box.showModal(); box.querySelector(".url input").select();
}
box.addEventListener("click", async e => {
  const b = e.target.closest("[data-link]"); if (!b) return; const what = b.dataset.link;
  if (what === "copy") copy(link.url, "Link"); else if (what === "close") box.close();
  else if (what === "forget") { if (take(await post(`/links/${link.id}/comments/${b.dataset.id}/delete`))) draw(); }
  else if (take(await post(`/links/${link.id}`, { on: 0 }))) { box.close(); toast("The link is off. Nobody can open it now."); }
});
box.addEventListener("change", async e => { const { name, checked, value } = e.target; if (name) take(await post(`/links/${link.id}`, { [name]: name === "quiet" ? +!checked : value })); });
