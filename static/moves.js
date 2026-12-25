// Going from page to page. The room you click opens into the room you arrive in, and closes back into its card when you leave.
// This runs before the first picture of a page is shown, so the places are painted here too and never pop in.
import "./places.js";

const inside = path => /^\/$|^\/(project|p|s)\/[^/]+$/.test(path);
/** The picture that stands for the other page: its card if this page has one, otherwise the big room of this page. */
function name(other) {
  if (!inside(location.pathname) || !inside(other) || other === location.pathname) return [];
  const card = document.querySelector(`:is(.project,.test)[href="${CSS.escape(other).replaceAll("\\/", "/").replaceAll("\\-", "-")}"] > .art`);
  const big = document.querySelector(".hero > .scene,#stage"), people = !card && document.querySelector(".hero > .room"), found = [[card ?? big, "place"], [people, "people"]].filter(([el]) => el);
  for (const [el, as] of found) el.style.viewTransitionName = as;
  return found.map(([el]) => el);
}
const calm = document.documentElement.dataset.motion === "still";
async function move(e, other) {
  if (!e.viewTransition) return; if (calm) return e.viewTransition.skipTransition();
  const named = other ? name(new URL(other).pathname) : []; try { await e.viewTransition.finished; } catch { /* skipped, which is fine */ } for (const el of named) el.style.viewTransitionName = "";
}
addEventListener("pageswap", e => move(e, e.activation?.entry?.url));
addEventListener("pagereveal", e => move(e, window.navigation?.activation?.from?.url));
