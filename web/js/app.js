// JellyPlayer web: the same app as on the PC, for iPhone, iPad and the TV box.
// Hash routes: #/home, #/library/<id>, #/item/<id>, #/genre/<name>, #/person/<id>,
// #/search, #/settings, #/play/<id>.

import { AuthError, JellyfinClient, normalizeUrl, NotFoundError } from "./api.js";
import {
  audioOptions,
  cast,
  chooseStreams,
  episodeCode,
  fmtTime,
  isImageSubtitle,
  isPlayed,
  metaLine,
  peopleLine,
  PERSON_TYPES,
  PLAYABLE_TYPES,
  remainingLabel,
  resumeSeconds,
  subtitleOptions,
  tagline,
  trailers,
} from "./labels.js";
import { installNav } from "./nav.js";
import { isIOS, native, playItem } from "./player.js";
import { card, choose, h, imageRef, lazyImg, row, setTitle, toast } from "./ui.js";

const STORE_KEY = "jellyplayer";
const FIELDS = "PrimaryImageAspectRatio,Overview,Genres,CommunityRating,CriticRating,OfficialRating,Taglines";
const PAGE_SIZE = 60;
const HERO_EVERY_MS = 8000;

// -- persisted state (localStorage): url, ids, token — never the password ---------------

function loadStore() {
  let s = {};
  try {
    s = JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
  } catch {
    s = {};
  }
  s.deviceId ||= crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "") : String(Math.random()).slice(2);
  s.prefs = { lang: "vf", subtitles: "auto", ...(s.prefs || {}) };
  return s;
}

const store = loadStore();
const save = () => localStorage.setItem(STORE_KEY, JSON.stringify(store));
save();

const app = {
  client: null,
  prefs: store.prefs,
  stopPlayback: null,
  back() {
    if (history.length > 1) history.back();
    else go("#/home");
    return true;
  },
  replace(route) {
    if (route.startsWith("#/play/")) pendingPlay = pendingPlay || {};
    go(route, { replace: true });
  },
  open(item) {
    if (PERSON_TYPES.has(item.Type)) go(`#/person/${item.Id}`);
    else if (["CollectionFolder", "UserView", "Folder", "BoxSet", "Playlist"].includes(item.Type))
      go(`#/library/${item.Id}`);
    else go(`#/item/${item.Id}`);
  },
};

function makeClient() {
  app.client = new JellyfinClient({
    baseUrl: store.serverUrl,
    deviceId: store.deviceId,
    token: store.token,
    userId: store.userId,
    // Android TV: pictures come through the app (http pictures are blocked in an https page).
    imageBase: globalThis.JellyNative?.imageBase?.(),
  });
  globalThis.JellyNative?.setServer?.(store.serverUrl || "");
}

// -- navigation ----------------------------------------------------------------------------
// Pages change with history.pushState, never by setting location.hash: in the iPhone Home
// Screen app (iOS 27), a hash change reloads the whole page about 300 ms later, which
// stopped every film before it started. pushState does not.

function go(hash, { replace = false } = {}) {
  if (replace) history.replaceState(null, "", hash);
  else if (hash !== location.hash) history.pushState(null, "", hash);
  route();
}

document.addEventListener(
  "click",
  (ev) => {
    const a = ev.target.closest && ev.target.closest('a[href^="#/"]');
    if (!a || ev.defaultPrevented || ev.button > 0 || ev.metaKey || ev.ctrlKey) return;
    ev.preventDefault();
    go(a.getAttribute("href"));
  },
  true,
);

// -- shell -------------------------------------------------------------------------------

const page = () => document.querySelector("#page");

const ICONS = {
  home: '<svg viewBox="0 0 24 24"><path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>',
  libraries: '<svg viewBox="0 0 24 24"><path d="M4 4h4v16H4zM10 4h4v16h-4zM16.2 4.6l3.8-1 3.9 15.4-3.8 1z"/></svg>',
  search: '<svg viewBox="0 0 24 24"><path d="M10.5 3a7.5 7.5 0 0 1 5.9 12.1l4.8 4.8-1.4 1.4-4.8-4.8A7.5 7.5 0 1 1 10.5 3zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z"/></svg>',
  settings: '<svg viewBox="0 0 24 24"><path d="M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8zm8.9 5.4-.1-2.8 2-1.6-2-3.5-2.4.9-2.4-1.4L15.6 2h-4l-.4 2.5-2.4 1.4-2.4-.9-2 3.5 2 1.6v2.8l-2 1.6 2 3.5 2.4-.9 2.4 1.4.4 2.5h4l.4-2.5 2.4-1.4 2.4.9 2-3.5z"/></svg>',
};

function tab(route, label) {
  const icon = h("span.tab-icon");
  icon.innerHTML = ICONS[route]; // constant SVG, no data from the server
  return h("a.tab-item", { href: `#/${route}`, "data-route": route }, icon, h("span", label));
}

function shell() {
  const nav = h(
    "nav.topbar",
    h("a.brand", { href: "#/home" }, "JellyPlayer"),
    h("a.nav", { href: "#/home", "data-route": "home" }, "Accueil"),
    h("span.nav-libs"),
    h("span.grow"),
    h("a.nav.icon", { href: "#/search", "data-route": "search", title: "Rechercher" }, "⌕"),
    h("a.nav.icon", { href: "#/settings", "data-route": "settings", title: "Réglages" }, "⚙"),
  );
  const tabs = h(
    "nav.tabbar",
    tab("home", "Accueil"),
    tab("libraries", "Bibliothèques"),
    tab("search", "Recherche"),
    tab("settings", "Réglages"),
  );
  document.body.replaceChildren(nav, h("main#page"), tabs);
  app.client
    .userViews()
    .then((views) => {
      nav.querySelector(".nav-libs").replaceChildren(
        ...views.map((v) => h("a.nav", { href: `#/library/${v.Id}`, "data-route": `library/${v.Id}` }, v.Name)),
      );
      markNav();
    })
    .catch(onError);
}

function markNav() {
  const route = location.hash.replace(/^#\//, "");
  for (const a of document.querySelectorAll(".topbar .nav, .tabbar .tab-item")) {
    const r = a.dataset.route;
    let on = route === r || route.startsWith(r + "/");
    if (r === "libraries") on ||= /^(library|genre|person)\//.test(route);
    if (r === "home") on ||= route === "" || /^item\//.test(route);
    a.classList.toggle("active", on);
  }
}

async function renderLibraries() {
  setTitle("Bibliothèques");
  const c = app.client;
  const views = await c.userViews();
  const list = h(
    "div.library-list",
    views.map((v) => {
      const tag = v.ImageTags?.Primary;
      return h(
        "a.library",
        { href: `#/library/${v.Id}` },
        h("div.library-art", tag ? lazyImg(c.imageUrl(v.Id, "Primary", { tag, maxWidth: 800 })) : null),
        tag ? null : h("span", v.Name), // the picture already shows the name
      );
    }),
  );
  page().replaceChildren(h("div.page-head", h("h1", "Bibliothèques")), list);
}

function onError(e) {
  if (e instanceof AuthError) {
    store.token = null;
    save();
    return renderLogin("Session expirée : reconnecte-toi.");
  }
  page()?.replaceChildren(h("div.status.error", e.message || String(e)));
}

// -- login -------------------------------------------------------------------------------

function renderLogin(message = "") {
  setTitle("Connexion");
  // type=text: with type=url, iOS refuses an address without http:// and says nothing.
  const url = h("input", {
    type: "text",
    inputmode: "url",
    value: store.serverUrl || "http://jellyfin.local",
    autocapitalize: "off",
    autocorrect: "off",
    spellcheck: "false",
  });
  const user = h("input", { value: store.userName || "", autocapitalize: "off", autocorrect: "off", autocomplete: "username" });
  const pass = h("input", { type: "password", autocomplete: "current-password" });
  const err = h("div.error", message);
  const btn = h("button.primary", { type: "submit" }, "Se connecter");
  const form = h(
    "form.login",
    {
      novalidate: true,
      on: {
        submit: async (ev) => {
          ev.preventDefault();
          btn.disabled = true;
          btn.textContent = "Connexion…";
          err.textContent = "";
          try {
            store.serverUrl = normalizeUrl(url.value);
            store.token = null;
            makeClient();
            await app.client.publicInfo();
            const r = await app.client.authenticate(user.value.trim(), pass.value);
            Object.assign(store, { token: r.token, userId: r.userId, userName: r.userName });
            save();
            start();
          } catch (e) {
            err.textContent =
              e instanceof AuthError
                ? "Utilisateur ou mot de passe incorrect."
                : e instanceof NotFoundError
                  ? "Pas de serveur Jellyfin à cette adresse (essaie http://jellyfin.local)."
                  : `Connexion impossible : ${e.message}. Hors de la maison, Tailscale doit être activé.`;
          } finally {
            btn.disabled = false;
            btn.textContent = "Se connecter";
          }
        },
      },
    },
    h("h1", "JellyPlayer"),
    h("label", "Serveur", url),
    h("label", "Utilisateur", user),
    h("label", "Mot de passe", pass),
    err,
    btn,
  );
  document.body.replaceChildren(h("main.login-page", form));
  (store.userName ? pass : user).focus();
}

// -- home --------------------------------------------------------------------------------

function shuffle(list) {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

let homeCache = null; // banner and genre picks stay the same while the app is open

async function homeData() {
  if (homeCache) return homeCache;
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
  homeCache = { hero, genres: shuffle(popular).slice(0, 4) };
  return homeCache;
}

function heroBanner(items) {
  if (!items.length) return null;
  let i = 0;
  let timer = null;
  const bg = h("div.hero-bg");
  const info = h("div.hero-info");
  const dots = h("div.hero-dots");
  const el = h("section.hero", bg, h("div.hero-shade"), info, dots);
  // Phone held upright: the poster (made for a tall frame) instead of the wide backdrop,
  // whose subject is often cut off; its title is printed on it, so no logo on top.
  const tall = matchMedia("(max-width: 700px) and (orientation: portrait)").matches;
  const posterOf = (it) =>
    it.Type === "Episode"
      ? it.SeriesId && it.SeriesPrimaryImageTag
        ? [it.SeriesId, it.SeriesPrimaryImageTag]
        : null
      : it.ImageTags?.Primary
        ? [it.Id, it.ImageTags.Primary]
        : null;
  const pictureUrl = (it) => {
    const poster = tall ? posterOf(it) : null;
    if (poster) return [app.client.imageUrl(poster[0], "Primary", { tag: poster[1], maxHeight: 1400 }), true];
    const backdropId = it.BackdropImageTags?.length ? it.Id : it.ParentBackdropItemId;
    const tag = it.BackdropImageTags?.[0] || it.ParentBackdropImageTags?.[0];
    return [app.client.imageUrl(backdropId, "Backdrop", { tag, maxWidth: tall ? 1280 : 1920 }), false];
  };
  const logoUrl = (it) => {
    const logoId = it.ImageTags?.Logo ? it.Id : it.ParentLogoItemId;
    const logoTag = it.ImageTags?.Logo || it.ParentLogoImageTag;
    return logoId && logoTag ? app.client.imageUrl(logoId, "Logo", { tag: logoTag, maxWidth: 600 }) : null;
  };
  // Load every picture once at the start, so swiping never waits for the network.
  const preload = () => {
    for (const it of items) {
      for (const url of [pictureUrl(it)[0], logoUrl(it)]) {
        if (!url) continue;
        const im = new Image();
        im.decoding = "async";
        im.src = url;
        preloaded.push(im);
      }
    }
  };
  const preloaded = [];
  const show = (n) => {
    i = (n + items.length) % items.length;
    const it = items[i];
    const [url, isPoster] = pictureUrl(it);
    el.classList.toggle("hero-poster", isPoster);
    const img = lazyImg(url);
    img.loading = "eager";
    bg.append(img);
    while (bg.children.length > 2) bg.firstChild.remove();
    const logo = logoUrl(it);
    const resume = resumeSeconds(it) > 0;
    // replaceChildren() would print a null child as the text "null": drop them
    info.replaceChildren(
      ...[
      isPoster
        ? null
        : logo
          ? h("img.hero-logo", { src: logo, alt: it.SeriesName || it.Name })
          : h("h1", it.Type === "Episode" ? it.SeriesName : it.Name),
      tagline(it) ? h("div.hero-tagline", tagline(it)) : null,
      h("div.meta", metaLine(it)),
      h("p.hero-overview", it.Overview || ""),
      h(
        "div.buttons",
        h("button.primary", { on: { click: () => playTitle(it) } }, resume ? "▶ Reprendre" : "▶ Lire"),
        h("button", { on: { click: () => app.open(it.Type === "Episode" ? { Id: it.SeriesId, Type: "Series" } : it) } }, "ⓘ Plus d'infos"),
      ),
      ].filter(Boolean),
    );
    dots.replaceChildren(
      ...items.map((_, k) => h("button.dot", { class: k === i ? "on" : undefined, "aria-label": `Élément ${k + 1}`, on: { click: () => restart(k) } })),
    );
  };
  const restart = (n) => {
    clearInterval(timer);
    show(n);
    timer = setInterval(() => (document.contains(el) ? show(i + 1) : clearInterval(timer)), HERO_EVERY_MS);
  };
  const resume = () => {
    clearInterval(timer);
    timer = setInterval(() => (document.contains(el) ? show(i + 1) : clearInterval(timer)), HERO_EVERY_MS);
  };
  el.addEventListener("mouseenter", () => clearInterval(timer));
  el.addEventListener("mouseleave", () => restart(i));
  el.addEventListener("focusin", () => clearInterval(timer));

  // Swipe (iPhone / iPad): left = next, right = previous. Nothing moves with the finger:
  // the new picture fades in and the text and buttons are swapped.
  // A mostly vertical move is left to the page scroll.
  let touch = null;
  el.addEventListener("touchstart", (ev) => {
    const t = ev.touches[0];
    touch = { x: t.clientX, y: t.clientY, horizontal: null };
    clearInterval(timer);
  }, { passive: true });
  el.addEventListener("touchmove", (ev) => {
    if (!touch) return;
    const t = ev.touches[0];
    const dx = t.clientX - touch.x;
    const dy = t.clientY - touch.y;
    if (touch.horizontal === null && Math.hypot(dx, dy) > 8) touch.horizontal = Math.abs(dx) > Math.abs(dy);
  }, { passive: true });
  const endTouch = (ev) => {
    if (!touch) return;
    const t = ev.changedTouches[0];
    const dx = t ? t.clientX - touch.x : 0;
    const swiped = touch.horizontal && Math.abs(dx) > 50;
    touch = null;
    if (swiped) restart(dx < 0 ? i + 1 : i - 1);
    else resume(); // a tap: leave the buttons in place so their click still happens
  };
  el.addEventListener("touchend", endTouch);
  el.addEventListener("touchcancel", endTouch);
  restart(0);
  setTimeout(preload, 300); // after the first picture, which matters most
  return el;
}

async function playTitle(item) {
  if (item.Type === "Series") {
    const next = await app.client.nextUp(1, item.Id).catch(() => []);
    if (next[0]) return startPlay(next[0], { startSeconds: resumeSeconds(next[0]) });
    return app.open(item);
  }
  startPlay(item, { startSeconds: resumeSeconds(item) });
}

async function renderHome() {
  setTitle("");
  const c = app.client;
  const ctx = { client: c, open: app.open };
  const top = h("div");
  const libs = h("div");
  const genres = h("div");
  page().replaceChildren(top, libs, genres);
  homeData().then(({ hero, genres: picked }) => {
    const banner = heroBanner(hero);
    if (banner) top.prepend(banner);
    for (const g of picked) {
      genres.append(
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
  top.append(
    row("Reprendre", "thumb", ctx, c.resumeItems()),
    row("À suivre", "thumb", ctx, c.nextUp()),
  );
  const lastPlayed = c
    .items({ recursive: true, includeItemTypes: ["Movie", "Episode"], sortBy: ["DatePlayed"], sortOrder: "Descending", filters: ["IsPlayed"], limit: 1 })
    .then((r) => r.Items?.[0])
    .catch(() => null);
  lastPlayed.then((it) => {
    if (!it) return;
    const id = it.Type === "Episode" ? it.SeriesId : it.Id;
    const name = it.Type === "Episode" ? it.SeriesName : it.Name;
    top.append(row(`Parce que vous avez regardé ${name}`, "poster", ctx, c.similar(id)));
  });
  try {
    const views = await c.userViews();
    for (const v of views) {
      libs.append(row(`Ajouts récents — ${v.Name}`, "poster", ctx, c.latest(v.Id), { more: () => app.open(v) }));
    }
  } catch (e) {
    onError(e);
  }
}

// -- grids (library, genre, person, search) ------------------------------------------------

const SORTS = [
  ["Titre", "SortName", "Ascending"],
  ["Ajout récent", "DateCreated", "Descending"],
  ["Année", "ProductionYear,SortName", "Descending"],
  ["Note", "CommunityRating,SortName", "Descending"],
  ["Au hasard", "Random", "Ascending"],
];

function gridPage(titleText, query, { sortable = true } = {}) {
  setTitle(titleText);
  const ctx = { client: app.client, open: app.open };
  let sort = SORTS[0];
  let start = 0;
  let total = Infinity;
  let busy = false;
  const grid = h("div.grid");
  const more = h("div.loading", "Chargement…");
  const sortBtn = sortable
    ? h("button.pill", { on: { click: pickSort } }, `Tri : ${sort[0]}`)
    : null;
  page().replaceChildren(h("div.page-head", h("h1", titleText), sortBtn), grid, more);

  async function pickSort() {
    const v = await choose("Trier par", SORTS.map((s) => ({ label: s[0], value: s, checked: s === sort })));
    if (!v) return;
    sort = v;
    sortBtn.textContent = `Tri : ${sort[0]}`;
    start = 0;
    total = Infinity;
    grid.replaceChildren();
    loadMore();
  }

  async function loadMore() {
    if (busy || start >= total) return;
    busy = true;
    try {
      const r = await app.client.items({
        ...query,
        sortBy: sortable ? sort[1].split(",") : query.sortBy,
        sortOrder: sortable ? sort[2] : query.sortOrder,
        fields: "PrimaryImageAspectRatio",
        startIndex: start,
        limit: PAGE_SIZE,
      });
      total = r.TotalRecordCount ?? 0;
      start += (r.Items || []).length;
      grid.append(...(r.Items || []).map((it) => card(it, it.Type === "Episode" ? "thumb" : "poster", ctx)));
      more.textContent = total === 0 ? "Rien ici." : "";
      if (!(r.Items || []).length) total = start;
    } catch (e) {
      onError(e);
    } finally {
      busy = false;
    }
  }
  const obs = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && loadMore(), {
    rootMargin: "800px",
  });
  obs.observe(more);
  loadMore();
}

async function renderLibrary(id) {
  const lib = await app.client.item(id);
  const type = { movies: ["Movie"], tvshows: ["Series"], boxsets: ["BoxSet"] }[lib.CollectionType];
  gridPage(lib.Name, { parentId: id, recursive: !!type, includeItemTypes: type });
}

function renderGenre(name) {
  gridPage(name, { recursive: true, includeItemTypes: ["Movie", "Series"], genres: [name] });
}

async function renderPerson(id) {
  const p = await app.client.item(id);
  gridPage(p.Name, { recursive: true, includeItemTypes: ["Movie", "Series"], personIds: [id] });
}

function renderSearch() {
  setTitle("Rechercher");
  const ctx = { client: app.client, open: app.open };
  const input = h("input.search", { type: "search", placeholder: "Film, série, acteur…", autocapitalize: "off" });
  const results = h("div.grid");
  let timer = null;
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const q = input.value.trim();
      if (q.length < 2) return results.replaceChildren();
      try {
        const r = await app.client.items({
          recursive: true,
          searchTerm: q,
          includeItemTypes: ["Movie", "Series", "Episode", "Person"],
          limit: 60,
        });
        results.replaceChildren(...(r.Items || []).map((it) => card(it, it.Type === "Episode" ? "thumb" : it.Type === "Person" ? "person" : "poster", ctx)));
      } catch (e) {
        onError(e);
      }
    }, 300);
  });
  page().replaceChildren(h("div.page-head", h("h1", "Rechercher")), input, results);
  input.focus();
}

// -- details -------------------------------------------------------------------------------

function backdrop(item) {
  const id = item.BackdropImageTags?.length ? item.Id : item.ParentBackdropItemId;
  const tag = item.BackdropImageTags?.[0] || item.ParentBackdropImageTags?.[0];
  if (!id || !tag) return h("div.details-bg");
  return h("div.details-bg", lazyImg(app.client.imageUrl(id, "Backdrop", { tag, maxWidth: 1920 })));
}

async function renderItem(id) {
  const c = app.client;
  const item = await c.item(id);
  setTitle(item.Name);
  const ctx = { client: c, open: app.open };
  const poster = imageRef(item, "poster");
  const resume = resumeSeconds(item);
  const playable = PLAYABLE_TYPES.has(item.Type);

  // Audio / subtitles chosen before playing (the iPhone's own player cannot switch the
  // audio of a stream): VF / VO rules by default, as on the PC.
  const source = (item.MediaSources || [])[0];
  const picks = {};
  const trackRow = h("div.track-picks");
  if (playable && source) {
    [picks.audioIndex, picks.subtitleIndex] = chooseStreams(source.MediaStreams || [], app.prefs.lang, app.prefs.subtitles);
    // An image subtitle (PGS) would make the server re-encode the video: not by default.
    const auto = (source.MediaStreams || []).find((st) => st.Index === picks.subtitleIndex);
    if (auto && isImageSubtitle(auto)) picks.subtitleIndex = null;
    const audio = audioOptions(source);
    const subs = subtitleOptions(source);
    const label = (list, index) => (list.find((o) => o.index === index) || list[0] || {}).label || "—";
    const audioBtn = h("button.pick", { on: { click: async () => {
      const v = await choose("Audio", audio.map((o) => ({ label: o.label, value: o.index, checked: o.index === picks.audioIndex })));
      if (v === undefined) return;
      picks.audioIndex = v;
      audioBtn.lastChild.textContent = label(audio, v);
    } } }, h("small", "Audio"), h("span", label(audio, picks.audioIndex)));
    const subBtn = h("button.pick", { on: { click: async () => {
      const main = subs.filter((o) => !o.secondary);
      const others = subs.filter((o) => o.secondary);
      const opt = (o) => ({ label: o.label, value: o.index, checked: o.index === picks.subtitleIndex, note: o.image ? "image : le serveur devra convertir la vidéo" : undefined });
      const list = [...main.map(opt), ...(others.length ? [{ header: true, label: "Autres langues" }, ...others.map(opt)] : [])];
      const v = await choose("Sous-titres", list);
      if (v === undefined) return;
      picks.subtitleIndex = v;
      subBtn.lastChild.textContent = label(subs, v);
    } } }, h("small", "Sous-titres"), h("span", label(subs, picks.subtitleIndex)));
    if (audio.length > 1) trackRow.append(audioBtn);
    if (subs.length > 1) trackRow.append(subBtn);
  }
  const play = (startSeconds) => startPlay(item, { startSeconds, ...picks });

  const main = h("div.buttons.main-buttons");
  if (playable) {
    if (resume > 0) {
      main.append(
        h("button.primary.play", { on: { click: () => play(resume) } }, `▶ Reprendre à ${fmtTime(resume)}`),
        h("button.secondary", { on: { click: () => play(0) } }, "↺ Depuis le début"),
      );
    } else main.append(h("button.primary.play", { on: { click: () => play(0) } }, "▶ Lecture"));
  } else if (item.Type === "Series") {
    main.append(h("button.primary.play", { on: { click: () => playTitle(item) } }, "▶ Lecture"));
  }

  const actions = h("div.actions");
  const tr = trailers(item);
  if (tr.length) {
    actions.append(
      h("button.action", {
        on: {
          click: async () => {
            const url = tr.length === 1 ? tr[0].url : await choose("Bande-annonce", tr.map((t) => ({ label: t.name, value: t.url })));
            if (url) window.open(url, "_blank", "noopener");
          },
        },
      }, h("span.action-icon", "🎬"), h("span", "Bande-annonce")),
    );
  }
  if (playable || item.Type === "Series") {
    let watched = isPlayed(item);
    const icon = h("span.action-icon", watched ? "✓" : "○");
    const text = h("span", watched ? "Vu" : "Pas vu");
    actions.append(
      h("button.action", {
        on: {
          click: async () => {
            await c.setPlayed(item.Id, !watched).catch(onError);
            watched = !watched;
            icon.textContent = watched ? "✓" : "○";
            text.textContent = watched ? "Vu" : "Pas vu";
            toast(watched ? "Marqué comme vu" : "Marqué comme non vu");
          },
        },
      }, icon, text),
    );
  }

  const logoId = item.ImageTags?.Logo ? item.Id : item.Type !== "Episode" ? item.ParentLogoItemId : null;
  const logoTag = item.ImageTags?.Logo || (item.Type !== "Episode" ? item.ParentLogoImageTag : null);
  const director = peopleLine(item, ["Director"]);
  const writers = peopleLine(item, ["Writer"]);
  const credits = [director && `Réalisation : ${director}`, writers && `Scénario : ${writers}`].filter(Boolean).join(" · ");
  const overview = h("p.overview", { on: { click: () => overview.classList.toggle("open") } }, item.Overview || "");
  const head = h(
    "section.details",
    backdrop(item),
    h(
      "div.details-body",
      poster ? h("div.details-poster", lazyImg(c.imageUrl(poster[0], poster[1], { tag: poster[2], maxHeight: 600 }))) : null,
      h(
        "div.details-info",
        item.Type === "Episode"
          ? h("a.series-link", { href: `#/item/${item.SeriesId}` }, `${item.SeriesName} · ${episodeCode(item)}`)
          : null,
        logoId && logoTag
          ? h("img.details-logo", { src: c.imageUrl(logoId, "Logo", { tag: logoTag, maxWidth: 800 }), alt: item.Name })
          : h("h1", item.Name),
        tagline(item) ? h("div.tagline", tagline(item)) : null,
        h("div.meta", metaLine(item)),
        remainingLabel(item) ? h("div.meta", remainingLabel(item)) : null,
        h("div.chips", (item.Genres || []).map((g) => h("a.chip", { href: `#/genre/${encodeURIComponent(g)}` }, g))),
        main,
        trackRow.childElementCount ? trackRow : null,
        actions.childElementCount ? actions : null,
        overview,
        credits ? h("div.meta.credits", credits) : null,
      ),
    ),
  );
  page().replaceChildren(head);
  if (item.Type === "Series") page().append(await seasonsBlock(item));
  const people = cast(item).map((p) => ({ ...p, Type: p.Type || "Actor" }));
  if (people.length) page().append(row("Distribution", "person", ctx, people));
  if (item.Type !== "Episode") page().append(row("Vous pourriez aussi aimer", "poster", ctx, c.similar(item.Id)));
  main.querySelector("button")?.focus({ preventScroll: true });
}

async function seasonsBlock(series) {
  const c = app.client;
  const ctx = { client: c, open: app.open };
  const seasons = await c.seasons(series.Id);
  const tabs = h("div.tabs");
  const list = h("div.episodes");
  const el = h("section.seasons", tabs, list);
  const next = (await c.nextUp(1, series.Id).catch(() => []))[0];
  const show = async (season) => {
    for (const b of tabs.children) b.classList.toggle("active", b.dataset.id === season.Id);
    list.replaceChildren(h("div.loading", "Chargement…"));
    const eps = await c.episodes(series.Id, season.Id);
    list.replaceChildren(
      ...eps.map((e) =>
        h(
          "div.episode",
          card(e, "thumb", ctx, "season"),
          h("p.episode-overview", e.Overview || ""),
        ),
      ),
    );
  };
  tabs.append(...seasons.map((s) => h("button.tab", { "data-id": s.Id, on: { click: () => show(s) } }, s.Name)));
  const first = seasons.find((s) => next && s.Id === next.SeasonId) || seasons.find((s) => s.IndexNumber !== 0) || seasons[0];
  if (first) show(first);
  return el;
}

// -- settings ------------------------------------------------------------------------------

function renderSettings() {
  setTitle("Réglages");
  const opt = (name, value, label) =>
    h("button.pill", {
      class: store.prefs[name] === value ? "active" : undefined,
      on: {
        click: () => {
          store.prefs[name] = value;
          save();
          renderSettings();
        },
      },
    }, label);
  page().replaceChildren(
    h("div.page-head", h("h1", "Réglages")),
    h(
      "div.settings",
      h("h3", "Langue par défaut"),
      h("div.buttons", opt("lang", "vf", "VF (français)"), opt("lang", "vo", "VO (version originale)")),
      h("h3", "Sous-titres"),
      h("div.buttons", opt("subtitles", "auto", "Automatiques"), opt("subtitles", "none", "Jamais par défaut")),
      h("h3", "Compte"),
      h("p.meta", `${store.userName || ""} sur ${store.serverUrl}`),
      h("div.buttons", h("button", {
        on: {
          click: async () => {
            await app.client.logout().catch(() => {});
            store.token = null;
            save();
            homeCache = null;
            renderLogin();
          },
        },
      }, "Se déconnecter")),
      h("p.meta.small", native() ? "Application TV · lecture directe du fichier original." : "Version web · ajoutez-la à l'écran d'accueil depuis le menu Partager."),
    ),
  );
}

// -- playback route ------------------------------------------------------------------------

function startPlay(item, opts) {
  pendingPlay = opts;
  go(`#/play/${item.Id}`);
}
let pendingPlay = null;

async function renderPlay(id) {
  // Reached by « back », « forward » or a reload, not by a « Lecture » button: show the
  // item's page instead of starting again (that made « Retour » loop on the player).
  if (!pendingPlay) {
    go(`#/item/${id}`, { replace: true });
    return;
  }
  const opts = pendingPlay;
  pendingPlay = null;
  const here = location.hash;
  const item = await app.client.item(id);
  if (location.hash !== here) return; // left while loading
  if (opts.startSeconds === undefined) {
    const at = resumeSeconds(item);
    if (at > 0) {
      const v = await choose(item.Name, [
        { label: `Reprendre à ${fmtTime(at)}`, value: at },
        { label: "Depuis le début", value: 0 },
      ]);
      if (v === undefined) return app.back();
      if (location.hash !== here) return;
      opts.startSeconds = v;
    }
  }
  if (native()) {
    // the TV app plays in its own screen: come back to the item's page underneath
    history.replaceState(null, "", `#/item/${id}`);
    route();
  }
  await playItem(app, item, opts); // sets app.stopPlayback at once
}

// -- router --------------------------------------------------------------------------------

async function route() {
  if (app.stopPlayback) {
    const stop = app.stopPlayback;
    app.stopPlayback = null;
    await stop();
  }
  if (!document.querySelector(".topbar")) shell();
  markNav();
  const [name, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const arg = decodeURIComponent(rest.join("/"));
  window.scrollTo(0, 0);
  page().replaceChildren(h("div.status", "Chargement…"));
  try {
    if (name === "library") await renderLibrary(arg);
    else if (name === "libraries") await renderLibraries();
    else if (name === "item") await renderItem(arg);
    else if (name === "genre") renderGenre(arg);
    else if (name === "person") await renderPerson(arg);
    else if (name === "search") renderSearch();
    else if (name === "settings") renderSettings();
    else if (name === "play") await renderPlay(arg);
    else await renderHome();
  } catch (e) {
    onError(e);
  }
  if (!page().contains(document.activeElement) && name !== "search" && name !== "play") {
    page().querySelector("button, a[href], input")?.focus({ preventScroll: true });
  }
}

function start() {
  makeClient();
  shell();
  // Back / forward (and an address typed by hand) come as popstate.
  window.onpopstate = route;
  if (!location.hash || location.hash === "#/") history.replaceState(null, "", "#/home");
  route();
}

if (native()) {
  document.body.classList.add("tv");
  // A 1080p TV counts as 960 px wide: everything looked zoomed in. Lay out on 1280 px.
  document.querySelector('meta[name="viewport"]').content = "width=1280";
}
// iPhone / iPad (iPadOS says "Macintosh" but has touch): bottom tab bar, the phone's
// own video player. ?ios=1 shows that layout in another browser.
if (isIOS() || new URLSearchParams(location.search).has("ios")) document.body.classList.add("ios");
installNav({
  // The top bar is outside #page: the remote must reach it too.
  root: () => document.body,
  start: () => document.querySelector("#page"),
  onBack: () => (store.token && location.hash !== "#/home" ? app.back() : false),
});
// Android TV app: the remote's Back key comes from the native side.
globalThis.jellyBack = () => {
  if (document.querySelector(".modal")) {
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    return true;
  }
  if (location.hash && location.hash !== "#/home" && store.token) {
    app.back();
    return true;
  }
  return false;
};

if (store.serverUrl && store.token && store.userId) start();
else {
  makeClient();
  renderLogin();
}
