// What « Demandes » suggests, like the first page of Seerr: rows of films, series, genres, studios and
// networks, and the page of each one with everything in it. `make(title)`: the card of a title.

import { ROWS } from "./catalogue.js";
import { isTiles, picture } from "./seerr.js";
import { go, page } from "./state.js";
import { h, lazyImg, row, setTitle } from "./ui.js";

const NEAR_PX = 800; // the next page is asked for before the end is seen

const open = (key) => go(`#/discover/${key}`);

function tile(t) {
  const src = picture(t.picture, t.logo ? "w300" : "w780");
  const img = src ? lazyImg(src, t.logo ? t.name : "") : null;
  return h(
    "button.card.card-tile",
    { title: t.name, "aria-label": t.name, on: { click: () => open(t.key) } },
    h("div.art.art-tile", { class: t.logo ? "logo" : undefined }, img, t.logo ? null : h("span", t.name)),
  );
}

/** One row for each category, each loaded on its own. */
export const discoverRows = (client, make) => ROWS.map(([key, title]) => (isTiles(key)
  ? row(title, "tile", null, client.tiles(key), { more: () => open(key), make: tile })
  : row(title, "poster", null, client.discover(key).then((r) => r.titles), { more: () => open(key), make: (t) => make(t) })));

/** Everything in a category, page after page, or all the genres, studios or networks. */
export async function categoryPage(client, key, make) {
  const title = h("h1", ROWS.find((r) => r[0] === key)?.[1] || "");
  const grid = h("div.grid", { class: isTiles(key) ? "tiles" : undefined });
  const end = h("div.loading", "Chargement…");
  setTitle(title.textContent || "Demandes");
  page().replaceChildren(h("div.page-head", title), grid, end);
  if (isTiles(key)) {
    grid.append(...(await client.tiles(key)).map(tile));
    end.remove();
    return;
  }
  const seen = new Set(); // the lists of TMDB move: a title may come twice
  let next = 1;
  let more = true;
  let busy = false;
  async function load() {
    if (busy || !more || !end.isConnected) return;
    busy = true;
    let ok = true;
    try {
      const r = await client.discover(key, next);
      next += 1;
      more = r.more;
      if (r.name) {
        title.textContent = r.name;
        setTitle(r.name);
      }
      grid.append(...r.titles.filter((t) => !seen.has(`${t.mediaType}/${t.id}`) && seen.add(`${t.mediaType}/${t.id}`)).map((t) => make(t)));
      end.textContent = more ? "Chargement…" : seen.size ? "" : "Rien ici.";
    } catch (e) {
      ok = false; // tried again at the next scroll to the end
      end.textContent = e.message;
    }
    busy = false;
    if (ok && end.getBoundingClientRect().top < innerHeight + NEAR_PX) load(); // 20 titles may not fill the screen
  }
  new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && load(), { rootMargin: `${NEAR_PX}px` }).observe(end);
  await load();
}
