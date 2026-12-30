// Home page: its data, the phone's header and the rows.

import { cardCtx, surpriseMe } from "./actions.js";
import { heroBanner } from "./hero.js";
import { homeRows } from "./labels.js";
import { avatar, changeProfile, connectTV } from "./login.js";
import { native } from "./player.js";
import { several } from "./profiles.js";
import { homeRequests } from "./requests.js";
import { ICONS, onError, videoViews } from "./shell.js";
import { app, focusFirst, go, page, save, session, store } from "./state.js";
import { choose, h, row, setTitle } from "./ui.js";

const FIELDS = "PrimaryImageAspectRatio,Overview,Genres,CommunityRating,CriticRating,OfficialRating,Taglines";

function shuffle(list) {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

async function homeData() {
  if (session.homeCache) return session.homeCache;
  const c = app.client;
  const [resume, fresh] = await Promise.all([
    c.resumeItems(4, FIELDS).catch(() => []),
    c
      .items({
        recursive: true,
        includeItemTypes: ["Movie", "Series"],
        sortBy: ["Random"],
        filters: ["IsUnplayed"],
        imageTypes: ["Backdrop"],
        fields: FIELDS,
        limit: 8,
      })
      .then((r) => r.Items || [])
      .catch(() => []),
  ]);
  const hero = [...resume.filter((i) => i.BackdropImageTags?.length || i.ParentBackdropImageTags?.length).slice(0, 2), ...fresh].slice(0, 8);
  const genreSample = await c
    .items({ recursive: true, includeItemTypes: ["Movie", "Series"], fields: "Genres", limit: 400 })
    .then((r) => r.Items || [])
    .catch(() => []);
  const counts = {};
  for (const it of genreSample) for (const g of it.Genres || []) counts[g] = (counts[g] || 0) + 1;
  const popular = Object.entries(counts)
    .filter(([, n]) => n >= 6)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 10)
    .map(([g]) => g);
  const data = { hero, genres: shuffle(popular).slice(0, 4) };
  if (c === app.client) session.homeCache = data; // not when somebody else watches by now
  return data;
}

/** Phone: server name on the left, « ••• » on the right, over the banner. */
function homeHeader() {
  const name = h("span", store.serverName || "JellyPlayer");
  app.client
    .publicInfo()
    .then((i) => {
      if (!i.ServerName || i.ServerName === store.serverName) return;
      store.serverName = i.ServerName;
      save();
      name.textContent = i.ServerName;
    })
    .catch(() => {});
  const icon = h("span.tab-icon");
  icon.innerHTML = ICONS.more; // constant SVG
  const menu = async () => {
    const v = await choose(store.serverName || "JellyPlayer", [
      { label: "Surprends-moi", value: "surprise", note: "un film ou une série pas encore vu, au hasard" },
      { label: "Personnaliser l'accueil", value: "rows" },
      { label: "Connecter une TV", value: "tv", note: "avec le code affiché sur la TV" },
      { label: "Actualiser", value: "refresh" },
    ]);
    if (v === "surprise") surpriseMe();
    else if (v === "rows") go("#/settings");
    else if (v === "tv") connectTV();
    else if (v === "refresh") {
      session.homeCache = null;
      app.route();
    }
  };
  return h(
    "div.home-head",
    several(store)
      ? h("button.glass.server-pill", { "aria-label": "Changer de profil", on: { click: changeProfile } }, avatar(store), h("span", store.userName))
      : h("a.glass.server-pill", { href: "#/settings" }, h("img", { src: "icons/icon-192.png", alt: "" }), name),
    h("button.glass.round", { "aria-label": "Menu", on: { click: menu } }, icon),
  );
}

export async function renderHome() {
  setTitle("");
  const c = app.client;
  const ctx = cardCtx();
  const slots = {};
  const banner = h("div.hero-slot");
  const rows = homeRows(store.prefs.home).filter((r) => r.on);
  for (const r of rows) slots[r.id] = h("div");
  page().replaceChildren(homeHeader(), banner, h("div.home-rows", rows.map((r) => slots[r.id])));

  homeData().then(({ hero, genres: picked }) => {
    const el = heroBanner(hero);
    if (el) banner.append(el);
    else {
      banner.remove();
      if (native() && document.activeElement === document.body) focusFirst(page());
    }
    for (const g of slots.genres ? picked : []) {
      slots.genres.append(
        row(
          g,
          "poster",
          ctx,
          c
            .items({ recursive: true, includeItemTypes: ["Movie", "Series"], genres: [g], sortBy: ["Random"], limit: 20, filters: ["IsUnplayed"] })
            .then((r) => r.Items),
          { more: () => go(`#/genre/${encodeURIComponent(g)}`) },
        ),
      );
    }
  });
  slots.resume?.append(row("Reprendre la lecture", "thumb", ctx, c.resumeItems(), { context: "resume" }));
  slots.nextup?.append(row("À suivre", "thumb", ctx, c.nextUp()));
  if (slots.requests) homeRequests(slots.requests).catch(() => {}); // Seerr may be off
  slots.favorites?.append(
    row(
      "Ma liste",
      "poster",
      ctx,
      c
        .items({ recursive: true, includeItemTypes: ["Movie", "Series"], filters: ["IsFavorite"], sortBy: ["DateCreated"], sortOrder: "Descending", limit: 24 })
        .then((r) => r.Items),
      { more: () => go("#/favorites") },
    ),
  );
  if (slots.because) {
    c.items({ recursive: true, includeItemTypes: ["Movie", "Episode"], sortBy: ["DatePlayed"], sortOrder: "Descending", filters: ["IsPlayed"], limit: 1 })
      .then((r) => {
        const it = r.Items?.[0];
        if (!it) return;
        const id = it.Type === "Episode" ? it.SeriesId : it.Id;
        const name = it.Type === "Episode" ? it.SeriesName : it.Name;
        slots.because.append(row(`Parce que vous avez regardé ${name}`, "poster", ctx, c.similar(id)));
      })
      .catch(() => {});
  }
  try {
    const views = videoViews(await c.userViews());
    slots.media?.append(row("Mes médias", "thumb", { client: c, open: app.open }, views));
    for (const v of slots.latest ? views : []) {
      slots.latest.append(row(v.Name, "poster", ctx, c.latest(v.Id), { more: () => app.open(v) }));
    }
  } catch (e) {
    onError(e);
  }
}
