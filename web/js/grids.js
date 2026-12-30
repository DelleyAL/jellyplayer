// Grids of posters: library, genre, person, « Ma liste », search.

import { cardCtx } from "./actions.js";
import { requestResults } from "./requests.js";
import { onError } from "./shell.js";
import { app, page, save, store } from "./state.js";
import { card, choose, h, row, setTitle } from "./ui.js";

const PAGE_SIZE = 60;

const FILTERS = [
  ["Tous", null],
  ["Non vus", "IsUnplayed"],
  ["En cours", "IsResumable"],
  ["Vus", "IsPlayed"],
  ["Ma liste", "IsFavorite"],
];

const SORTS = [
  ["Titre", "SortName", "Ascending"],
  ["Ajout récent", "DateCreated", "Descending"],
  ["Année", "ProductionYear,SortName", "Descending"],
  ["Note", "CommunityRating,SortName", "Descending"],
  ["Au hasard", "Random", "Ascending"],
];

function gridPage(titleText, query, { filterable = true, genresOf = null, empty = "Rien ici." } = {}) {
  setTitle(titleText);
  const ctx = cardCtx();
  let sort = SORTS[0];
  let filter = FILTERS[0];
  let genre = null;
  let round = 0;
  let start = 0;
  let total = Infinity;
  let busy = false;
  const grid = h("div.grid");
  const more = h("div.loading", "Chargement…");
  const pill = (text, click) => h("button.pill", { on: { click } }, text);
  const sortBtn = pill(`Tri : ${sort[0]}`, async () => {
    const v = await choose("Trier par", SORTS.map((s) => ({ label: s[0], value: s, checked: s === sort })));
    if (!v) return;
    sort = v;
    sortBtn.textContent = `Tri : ${sort[0]}`;
    restart();
  });
  const filterBtn = pill("Filtre : Tous", async () => {
    const v = await choose("Afficher", FILTERS.map((x) => ({ label: x[0], value: x, checked: x === filter })));
    if (!v) return;
    filter = v;
    filterBtn.textContent = `Filtre : ${filter[0]}`;
    filterBtn.classList.toggle("active", !!filter[1]);
    restart();
  });
  const genreBtn = pill("Genre : Tous", async () => {
    const names = await app.client.genres(genresOf).catch(() => []);
    const v = await choose("Genre", [
      { label: "Tous", value: "", checked: !genre },
      ...names.map((g) => ({ label: g, value: g, checked: g === genre })),
    ]);
    if (v === undefined) return;
    genre = v || null;
    genreBtn.textContent = `Genre : ${genre || "Tous"}`;
    genreBtn.classList.toggle("active", !!genre);
    restart();
  });
  page().replaceChildren(
    h("div.page-head", h("h1", titleText)),
    h("div.pills", sortBtn, filterable ? filterBtn : null, genresOf ? genreBtn : null),
    grid,
    more,
  );

  function restart() {
    round += 1;
    busy = false;
    start = 0;
    total = Infinity;
    grid.replaceChildren();
    more.textContent = "Chargement…";
    loadMore();
  }

  async function loadMore() {
    if (busy || start >= total) return;
    busy = true;
    const mine = round;
    try {
      const r = await app.client.items({
        ...query,
        ...(filter[1] ? { filters: [filter[1]] } : {}),
        ...(genre ? { genres: [genre] } : {}),
        sortBy: sort[1].split(","),
        sortOrder: sort[2],
        fields: "PrimaryImageAspectRatio",
        startIndex: start,
        limit: PAGE_SIZE,
      });
      if (mine !== round) return; // another sort or filter was chosen meanwhile
      total = r.TotalRecordCount ?? 0;
      start += (r.Items || []).length;
      grid.append(...(r.Items || []).map((it) => card(it, it.Type === "Episode" ? "thumb" : "poster", ctx)));
      more.textContent = total === 0 ? empty : "";
      if (!(r.Items || []).length) total = start;
    } catch (e) {
      if (mine === round) onError(e);
    } finally {
      if (mine === round) busy = false;
    }
  }
  const obs = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && loadMore(), {
    rootMargin: "800px",
  });
  obs.observe(more);
  loadMore();
}

export async function renderLibrary(id) {
  const lib = await app.client.item(id);
  const type = { movies: ["Movie"], tvshows: ["Series"], boxsets: ["BoxSet"] }[lib.CollectionType];
  gridPage(lib.Name, { parentId: id, recursive: !!type, includeItemTypes: type }, { genresOf: type && lib.CollectionType !== "boxsets" ? id : null });
}

export function renderGenre(name) {
  gridPage(name, { recursive: true, includeItemTypes: ["Movie", "Series"], genres: [name] });
}

export async function renderPerson(id) {
  const p = await app.client.item(id);
  gridPage(p.Name, { recursive: true, includeItemTypes: ["Movie", "Series"], personIds: [id] });
}

export function renderFavorites() {
  gridPage(
    "Ma liste",
    { recursive: true, includeItemTypes: ["Movie", "Series", "Episode"], filters: ["IsFavorite"] },
    { filterable: false, empty: "Ta liste est vide : touche le ♥ sur la fiche d'un film pour l'y ajouter." },
  );
}

export function renderSearch() {
  setTitle("Rechercher");
  const ctx = cardCtx();
  const input = h("input.search", { type: "search", placeholder: "Film, série, acteur…", autocapitalize: "off" });
  const results = h("div");
  let timer = null;
  let round = 0;
  const remember = (q) => {
    store.searches = [q, ...(store.searches || []).filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, 8);
    save();
  };
  const open = (it) => {
    remember(input.value.trim());
    app.open(it);
  };
  // Nothing typed yet: the last searches, then every genre.
  const idle = () => {
    const recent = store.searches || [];
    const chips = h("div.chips");
    results.replaceChildren(
      ...[
        recent.length
          ? h("section.explore", h("h2", "Recherches récentes"), h("div.chips", recent.map((q) => h("button.chip", { on: { click: () => { input.value = q; run(); } } }, q))))
          : null,
        h("section.explore", h("h2", "Explorer par genre"), chips),
      ].filter(Boolean),
    );
    Promise.all([app.client.items({ recursive: true, includeItemTypes: ["Movie", "Series"], fields: "Genres", limit: 2000 })])
      .then(([r]) => {
        const names = [...new Set((r.Items || []).flatMap((x) => x.Genres || []))].sort((x, y) => x.localeCompare(y, "fr"));
        chips.replaceChildren(...names.map((g) => h("a.chip", { href: `#/genre/${encodeURIComponent(g)}` }, g)));
      })
      .catch(() => {});
  };
  const GROUPS = [
    ["Films", "Movie", "poster"],
    ["Séries", "Series", "poster"],
    ["Épisodes", "Episode", "thumb"],
    ["Personnes", "Person", "person"],
  ];
  async function run() {
    const q = input.value.trim();
    const mine = ++round;
    if (q.length < 2) return idle();
    try {
      const found = await Promise.all(
        GROUPS.map(([, type]) => app.client.items({ recursive: true, searchTerm: q, includeItemTypes: [type], limit: 24 }).then((r) => r.Items || [])),
      );
      if (mine !== round) return;
      const rows = GROUPS.map(([label, , kind], n) => (found[n].length ? row(label, kind, { ...ctx, open }, found[n]) : null)).filter(Boolean);
      results.replaceChildren(...(rows.length ? rows : [h("div.status", `Aucun résultat pour « ${q} ».`)]));
      const more = await requestResults(q).catch(() => null); // Seerr is slower, and may be off
      if (more && mine === round) results.append(more);
    } catch (e) {
      if (mine === round) onError(e);
    }
  }
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(run, 300);
  });
  page().replaceChildren(h("div.page-head", h("h1", "Rechercher")), input, results);
  idle();
  input.focus();
}
