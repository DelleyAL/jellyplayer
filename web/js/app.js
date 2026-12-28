// JellyPlayer web: the same app as on the PC, for iPhone, iPad and the TV box.
// Hash routes: #/home, #/library/<id>, #/item/<id>, #/genre/<name>, #/person/<id>,
// #/favorites, #/search, #/settings, #/play/<id>.

import { AuthError, JellyfinClient, normalizeUrl, NotFoundError } from "./api.js";
import {
  audioOptions,
  cast,
  chooseStreams,
  endsAt,
  episodeCode,
  fmtRuntime,
  fmtTime,
  homeRows,
  isFavorite,
  isImageSubtitle,
  isPlayed,
  itemTint,
  peopleLine,
  PERSON_TYPES,
  PLAYABLE_TYPES,
  ratingBadge,
  remainingLabel,
  resumeSeconds,
  seriesYears,
  subtitleOptions,
  tagline,
  techChips,
  trailers,
} from "./labels.js";
import { installNav } from "./nav.js";
import { isIOS, native, playItem } from "./player.js";
import {
  colorOf, deviceIdFor, expire, forget, initial, openState, pick, readCode, remember, several, showCode, signedIn,
} from "./profiles.js";
import { findUpdate, offerUpdate } from "./update.js";
import { ask, card, choose, h, imageRef, lazyImg, row, setTitle, toast } from "./ui.js";

const STORE_KEY = "jellyplayer";
const CHOSEN_KEY = "jellyplayer.chosen"; // someone was chosen since the app opened
const FIELDS = "PrimaryImageAspectRatio,Overview,Genres,CommunityRating,CriticRating,OfficialRating,Taglines";
const PAGE_SIZE = 60;
// Opened from the relay of the server (ha-addon/jellyfin-relay): Jellyfin has the same address.
const OWN_SERVER = location.pathname.startsWith("/jellyplayer/") ? location.origin : "";
const HERO_EVERY_MS = 8000;

// -- persisted state (localStorage): url, ids, tokens — never a password ---------------

function readStore() {
  try {
    return JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
  } catch {
    return {};
  }
}

const store = openState(readStore());
const save = () => localStorage.setItem(STORE_KEY, JSON.stringify(remember(store)));
save();

const app = {
  client: null,
  admin: false, // may let a TV in for somebody else
  get prefs() {
    return store.prefs;
  },
  stopPlayback: null,
  back() {
    if (history.length > 1) history.back();
    else go("#/home");
    return true;
  },
  replace(route, opts) {
    if (route.startsWith("#/play/")) pendingPlay = opts || pendingPlay || {};
    go(route, { replace: true });
  },
  open(item) {
    if (PERSON_TYPES.has(item.Type)) go(`#/person/${item.Id}`);
    else if (["CollectionFolder", "UserView", "Folder", "BoxSet", "Playlist"].includes(item.Type))
      go(`#/library/${item.Id}`);
    else go(`#/item/${item.Id}`);
  },
};

/** What the cards need (ui.js). */
const cardCtx = () => ({ client: app.client, open: app.open, play: playTitle, menu: quickMenu });

/** Page background: the colour of the film shown, or the default one. */
function setTint(color) {
  document.documentElement.style.setProperty("--bg", color || "var(--bg-base)");
}

/** Long press / right click on a card. `update(item)` redraws the card. */
async function quickMenu(item, el, update) {
  const c = app.client;
  const title = item.Type === "Episode" ? `${item.SeriesName} · ${episodeCode(item)}` : item.Name;
  const video = PLAYABLE_TYPES.has(item.Type) || item.Type === "Series";
  if (!video) return app.open(item);
  const resume = resumeSeconds(item) > 0;
  const v = await choose(title, [
    { label: resume ? "Reprendre la lecture" : "Lire", value: "play" },
    { label: "Voir la fiche", value: "open" },
    { label: isFavorite(item) ? "Retirer de ma liste" : "Ajouter à ma liste", value: "fav" },
    { label: isPlayed(item) ? "Marquer comme non vu" : "Marquer comme vu", value: "seen" },
    ...(resume ? [{ label: "Retirer de « Reprendre »", value: "forget" }] : []),
  ]);
  const ud = item.UserData || {};
  try {
    if (v === "play") return playTitle(item);
    if (v === "open") return app.open(item);
    if (v === "fav") {
      await c.setFavorite(item.Id, !ud.IsFavorite);
      update({ ...item, UserData: { ...ud, IsFavorite: !ud.IsFavorite } });
      toast(ud.IsFavorite ? "Retiré de ma liste" : "Ajouté à ma liste");
    } else if (v === "seen") {
      await c.setPlayed(item.Id, !ud.Played);
      update({ ...item, UserData: { ...ud, Played: !ud.Played, PlaybackPositionTicks: 0, PlayedPercentage: 0, UnplayedItemCount: 0 } });
      toast(ud.Played ? "Marqué comme non vu" : "Marqué comme vu");
    } else if (v === "forget") {
      await c.clearResume(item.Id);
      el.remove();
      toast("Retiré de « Reprendre »");
    }
  } catch (e) {
    toast(e.message);
  }
}

let surprise = null; // id of the title drawn by « Surprends-moi »

/** Opens an unwatched film or series at random. */
async function surpriseMe() {
  try {
    const r = await app.client.items({
      recursive: true, includeItemTypes: ["Movie", "Series"], sortBy: ["Random"], filters: ["IsUnplayed"], limit: 2,
    });
    const it = (r.Items || []).find((x) => x.Id !== surprise);
    if (!it) return toast("Tu as déjà tout vu !");
    const again = surprise && location.hash === `#/item/${surprise}`;
    surprise = it.Id;
    go(`#/item/${it.Id}`, { replace: !!again });
  } catch (e) {
    toast(e.message);
  }
}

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
    const mini = a.closest(".tabbar.mini");
    // Small bar: the search opens at once, the other icon shows all the tabs.
    if (mini && (a.dataset.route !== "search" || location.hash === "#/search")) return openTabs(mini);
    go(a.getAttribute("href"));
  },
  true,
);

// -- shell -------------------------------------------------------------------------------

const page = () => document.querySelector("#page");

const ICONS = {
  home: '<svg viewBox="0 0 24 24"><path fill-rule="evenodd" d="M5 4h14a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3zm5 4.6v6.8L15.6 12z"/></svg>',
  favorites: '<svg viewBox="0 0 24 24"><path d="M12 20.5 4.3 13a5 5 0 0 1 7.1-7.1l.6.6.6-.6a5 5 0 0 1 7.1 7.1z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
  libraries: '<svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4.2l2 2.2H19a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10.4h18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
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
    h("a.nav", { href: "#/favorites", "data-route": "favorites" }, "Ma liste"),
    h("span.grow"),
    h("button.nav.surprise", { on: { click: surpriseMe } }, "Surprends-moi"),
    h("a.nav.icon", { href: "#/search", "data-route": "search", title: "Rechercher" }, "⌕"),
    h("a.nav.icon", { href: "#/settings", "data-route": "settings", title: "Réglages" }, "⚙"),
    several(store) ? h("button.nav.who", { title: "Changer de profil", on: { click: changeProfile } }, avatar(store), h("span", store.userName)) : null,
  );
  const tabs = h(
    "nav.tabbar.mini",
    tab("home", "Accueil"),
    tab("favorites", "Ma liste"),
    tab("libraries", "Médias"),
    tab("settings", "Réglages"),
    tab("search", "Recherche"),
  );
  document.body.replaceChildren(nav, h("main#page"), h("div.status-blur"), tabs);
  findUpdate(store.serverUrl).then((u) => {
    if (u) nav.querySelector(".surprise").before(h("button.nav.update-pill", { on: { click: () => offerUpdate(u) } }, "⬇ Mettre à jour"));
  });
  const c = app.client;
  c.userViews()
    .then((views) => {
      nav.querySelector(".nav-libs").replaceChildren(
        ...videoViews(views).map((v) => h("a.nav", { href: `#/library/${v.Id}`, "data-route": `library/${v.Id}` }, v.Name)),
      );
      markNav();
    })
    .catch((e) => c === app.client && onError(e));
}

/** Music, books and photos cannot be played here. */
const videoViews = (views) => views.filter((v) => !["music", "books", "photos", "livetv"].includes(v.CollectionType));

const TABS_OPEN_MS = 5000;
let foldTabs = () => {};

/** Phone: the tab bar rests as two round buttons, the current tab and the search. A press on the
 *  first opens it; a choice, a press elsewhere, a scroll or a few seconds fold it again. */
function openTabs(tabs) {
  foldTabs();
  const from = scrollY;
  const onScroll = () => Math.abs(scrollY - from) > 12 && foldTabs();
  const onPress = (ev) => !tabs.contains(ev.target) && foldTabs();
  const timer = setTimeout(() => foldTabs(), TABS_OPEN_MS);
  foldTabs = () => {
    clearTimeout(timer);
    removeEventListener("scroll", onScroll);
    removeEventListener("pointerdown", onPress, true);
    tabs.classList.add("mini");
    foldTabs = () => {};
  };
  addEventListener("scroll", onScroll, { passive: true });
  addEventListener("pointerdown", onPress, true);
  tabs.classList.remove("mini");
}

function markNav() {
  foldTabs();
  const route = location.hash.replace(/^#\//, "");
  for (const a of document.querySelectorAll(".topbar .nav, .tabbar .tab-item")) {
    const r = a.dataset.route;
    let on = route === r || route.startsWith(r + "/");
    if (r === "libraries") on ||= /^(library|genre|person)\//.test(route);
    if (r === "home") on ||= route === "" || /^item\//.test(route);
    a.classList.toggle("active", on);
  }
  // Small bar: the current tab and the search stay; in the settings, only the tab.
  const tabs = [...document.querySelectorAll(".tabbar .tab-item")];
  const current = tabs.find((a) => a.classList.contains("active") && a.dataset.route !== "search") || tabs[0];
  for (const a of tabs) a.classList.toggle("keep", a === current || (a.dataset.route === "search" && route !== "settings"));
}

async function renderLibraries() {
  setTitle("Médias");
  const c = app.client;
  const views = videoViews(await c.userViews());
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
  page().replaceChildren(h("div.page-head", h("h1", "Mes médias")), list);
}

function onError(e) {
  if (e instanceof AuthError) {
    expire(store);
    save();
    return renderLogin("Session expirée : reconnecte-toi.", { userName: store.userName, back: several(store) ? showProfiles : null });
  }
  page()?.replaceChildren(h("div.status.error", e.message || String(e)));
}

// -- login -------------------------------------------------------------------------------

/** What « Retour » does on a screen outside the pages (sign-in, « Qui regarde ? »), or null. */
let backHere = null;

/** A whole screen, without the bars. */
function bareScreen(name, content, back) {
  document.body.dataset.page = name;
  setTint("");
  backHere = back || null;
  window.onpopstate = null; // no page to come back to until someone is chosen
  document.body.replaceChildren(content);
}

function renderLogin(message = "", { userName = "", back = null, add = false } = {}) {
  setTitle("Connexion");
  // type=text: with type=url, iOS refuses an address without http:// and says nothing.
  const url = h("input", {
    type: "text",
    inputmode: "url",
    value: store.serverUrl || OWN_SERVER || "http://jellyfin.local",
    autocapitalize: "off",
    autocorrect: "off",
    spellcheck: "false",
  });
  const user = h("input", { value: userName || "", autocapitalize: "off", autocorrect: "off", autocomplete: "username" });
  const pass = h("input", { type: "password", autocomplete: "current-password" });
  const err = h("div.error", message);
  const btn = h("button.primary", { type: "submit" }, "Se connecter");
  const codeBtn = h("button", { type: "button", on: { click: () => useCode() } }, "Se connecter avec un code");
  const attempt = async (name, signIn) => {
    btn.disabled = codeBtn.disabled = true;
    err.textContent = "";
    try {
      const serverUrl = normalizeUrl(url.value);
      const c = new JellyfinClient({ baseUrl: serverUrl, deviceId: deviceIdFor(store, name) });
      await c.publicInfo();
      await signIn(c);
    } catch (e) {
      err.textContent =
        e instanceof AuthError
          ? "Utilisateur ou mot de passe incorrect."
          : e instanceof NotFoundError
            ? "Pas de serveur Jellyfin à cette adresse (essaie http://jellyfin.local)."
            : `Connexion impossible : ${e.message}. Hors de la maison, Tailscale doit être activé.`;
    } finally {
      btn.disabled = codeBtn.disabled = false;
      btn.textContent = "Se connecter";
    }
  };
  const again = () => renderLogin("", { userName: user.value, back, add });
  const useCode = () => attempt("", (c) => renderCode(c, again));
  const form = h(
    "form.login",
    {
      novalidate: true,
      on: {
        submit: (ev) => {
          ev.preventDefault();
          btn.textContent = "Connexion…";
          const name = user.value.trim();
          attempt(name, async (c) => welcome(c, await c.authenticate(name, pass.value)));
        },
      },
    },
    h("h1", add ? "Ajouter un profil" : "JellyPlayer"),
    h("label", "Serveur", url),
    h("label", "Utilisateur", user),
    h("label", "Mot de passe", pass),
    err,
    btn,
    codeBtn,
    back ? h("button.link", { type: "button", on: { click: () => back() } }, "Retour") : null,
  );
  bareScreen("login", h("main.login-page", form), back);
  // On a TV, typing with the remote is slow: the code comes first.
  (native() ? codeBtn : userName ? pass : user).focus();
}

const CODE_EVERY_MS = 2500;

/** Sign in without a password: this screen shows a code, a phone already signed in accepts it. */
async function renderCode(c, back) {
  const big = h("div.big-code", "…");
  const note = h("p.meta", "");
  const cancel = h("button", { type: "button", on: { click: () => back() } }, "Annuler");
  const screen = h(
    "main.login-page",
    h(
      "div.login.code",
      h("h1", "Connexion avec un code"),
      h("p", "Sur un téléphone déjà connecté, ouvre JellyPlayer, touche ••• en haut à droite, puis Connecter une TV, et tape ce code :"),
      big,
      note,
      cancel,
    ),
  );
  bareScreen("login", screen, back);
  cancel.focus();
  const wait = () => new Promise((r) => setTimeout(r, CODE_EVERY_MS));
  let code = null;
  while (screen.isConnected) {
    try {
      if (!code) {
        code = await c.startCode();
        big.textContent = showCode(code.Code);
      }
      await wait();
      if (!screen.isConnected) return;
      if (await c.codeApproved(code.Secret)) {
        const r = await c.authenticateWithCode(code.Secret);
        if (screen.isConnected) welcome(c, r);
        return;
      }
      note.textContent = "";
    } catch (e) {
      if (e instanceof NotFoundError && code) code = null; // too old: another one
      else {
        note.textContent = e instanceof AuthError ? "Ce serveur n'accepte pas les codes : utilise le mot de passe." : e.message;
        await wait();
      }
    }
  }
}

/** Someone has just signed in on this device. */
function welcome(c, who) {
  const old = signedIn(store, { ...who, serverUrl: c.baseUrl, deviceId: c.deviceId });
  if (old) new JellyfinClient({ baseUrl: old.serverUrl, deviceId: old.deviceId, token: old.token }).logout().catch(() => {});
  save();
  openProfile();
}

// -- profiles ----------------------------------------------------------------------------

function avatar(p) {
  const el = h("span.avatar", { style: { background: colorOf(store, p.userId) } }, initial(p.userName));
  if (p.image) {
    const img = h("img", { src: app.client.userImageUrl(p.userId, p.image), alt: "" });
    img.addEventListener("error", () => img.remove()); // the letter is underneath
    el.append(img);
  }
  return el;
}

/** « Qui regarde ? » — at the start when there are several people, and to change. */
function showProfiles({ back = null } = {}) {
  setTitle("Qui regarde ?");
  if (!app.client) makeClient();
  const again = () => showProfiles({ back });
  const open = (p) => {
    if (!p.token) return renderLogin("Reconnecte ce profil.", { userName: p.userName, back: again });
    pick(store, p.userId);
    save();
    openProfile();
  };
  const people = store.profiles.map((p) =>
    h("button.person", { class: p.userId === store.userId ? "last" : undefined, on: { click: () => open(p) } }, avatar(p), h("span.person-name", p.userName)));
  bareScreen(
    "profiles",
    h(
      "main.who-page",
      h("h1", "Qui regarde ?"),
      h(
        "div.people",
        people,
        h("button.person.add", { on: { click: () => renderLogin("", { add: true, back: again }) } }, h("span.avatar", "+"), h("span.person-name", "Ajouter un profil")),
      ),
      back ? h("button.pill", { on: { click: () => back() } }, "Retour") : null,
    ),
    back,
  );
  (document.querySelector(".person.last") || document.querySelector(".person")).focus();
}

const changeProfile = () => showProfiles({ back: start });

/** From here on, everything shown belongs to the person chosen. */
function openProfile() {
  homeCache = null;
  surprise = null;
  pendingPlay = null;
  try {
    sessionStorage.setItem(CHOSEN_KEY, "1");
  } catch {
    // private browsing: asked again after a reload
  }
  history.replaceState(null, "", "#/home");
  start();
}

const alreadyChosen = () => {
  try {
    return sessionStorage.getItem(CHOSEN_KEY) === "1";
  } catch {
    return false;
  }
};

/** Name and picture as they are on the server now. */
function refreshMe() {
  const c = app.client;
  app.admin = false;
  c.me()
    .then((u) => {
      if (c !== app.client) return;
      app.admin = !!u.Policy?.IsAdministrator;
      const image = u.PrimaryImageTag || null;
      if (u.Name === store.userName && image === (store.image || null)) return;
      Object.assign(store, { userName: u.Name, image });
      save();
      document.querySelector(".nav.who")?.replaceChildren(avatar(store), h("span", store.userName));
    })
    .catch(() => {}); // the pages themselves say when the server does not answer
}

async function signOut() {
  const c = app.client;
  await c.logout().catch(() => {});
  forget(store);
  save();
  homeCache = null;
  surprise = null;
  makeClient(); // late answers for the person who left are ignored
  if (store.profiles.length) showProfiles();
  else renderLogin("", { userName: store.userName });
}

/** Phone: accepts the code shown by a TV, for oneself or for somebody else. */
async function connectTV() {
  const c = app.client;
  const code = readCode(await ask("Connecter une TV", "Tape le code affiché sur la TV.", { inputmode: "numeric", maxlength: "7", placeholder: "123 456" }));
  if (!code) return;
  const mine = store.profiles.filter((p) => p.token && p.serverUrl === store.serverUrl);
  const all = app.admin ? await c.users().catch(() => []) : [];
  const people = mine.map((p) => ({ id: p.userId, name: p.userName }));
  for (const u of all) if (!u.Policy?.IsDisabled && !people.some((p) => p.id === u.Id)) people.push({ id: u.Id, name: u.Name });
  let id = store.userId;
  if (people.length > 1) {
    id = await choose("Quel profil ouvrir sur la TV ?", people.map((p) => ({ label: p.name, value: p.id, checked: p.id === store.userId })));
    if (!id) return;
  }
  const own = mine.find((p) => p.userId === id);
  const by = own ? new JellyfinClient({ baseUrl: own.serverUrl, deviceId: own.deviceId, token: own.token, userId: own.userId }) : c;
  try {
    await by.approveCode(code, id);
    toast("C'est fait : le profil s'ouvre sur la TV.");
  } catch (e) {
    toast(e instanceof NotFoundError ? "Ce code n'existe pas ou n'est plus valable." : e instanceof AuthError ? "Ce profil doit d'abord se reconnecter ici." : e.message);
  }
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
  const data = { hero, genres: shuffle(popular).slice(0, 4) };
  if (c === app.client) homeCache = data; // not when somebody else watches by now
  return data;
}

/** Rating, tomatoes, year, genres and age, separated by bars (banner and details). */
function metaRow(item, { genres = true } = {}) {
  const year = item.Type === "Series" ? seriesYears(item) : item.ProductionYear;
  const parts = [
    ratingBadge(item) ? h("span.m-star", h("i", "★"), ratingBadge(item)) : null,
    item.CriticRating != null ? h("span", `🍅 ${Math.round(item.CriticRating)}%`) : null,
    year ? h("span", String(year)) : null,
    item.Type !== "Series" && item.RunTimeTicks ? h("span", fmtRuntime(item.RunTimeTicks)) : null,
    genres && item.Genres?.length ? h("span.m-genres", item.Genres.slice(0, 3).join(", ")) : null,
    item.OfficialRating ? h("span.m-age", String(item.OfficialRating)) : null,
  ];
  return h("div.meta-row", parts.filter(Boolean));
}

const POSTERS_KEY = "jellyplayer.posters"; // item id -> text-free poster, "" when none
let posters = {};
try {
  posters = JSON.parse(localStorage.getItem(POSTERS_KEY) || "{}");
} catch {
  posters = {};
}

/** Text-free poster of a title (the server asks TMDB), "" when there is none. */
async function cleanPoster(id) {
  if (posters[id] !== undefined) return posters[id];
  const late = new Promise((r) => setTimeout(() => r(undefined), 2500));
  const url = await Promise.race([app.client.cleanPoster(id).then((u) => u || ""), late]).catch(() => undefined);
  if (url === undefined) return ""; // slow or failed: ask again next time
  posters[id] = url;
  try {
    localStorage.setItem(POSTERS_KEY, JSON.stringify(posters));
  } catch {
    /* storage full: only this session */
  }
  return url;
}

function heroBanner(items) {
  if (!items.length) return null;
  let i = 0;
  let timer = null;
  let turn = 0;
  const bg = h("div.hero-bg");
  const info = h("div.hero-info");
  const dots = h("div.hero-dots");
  const el = h("section.hero", bg, h("div.hero-shade"), info, dots);
  // Phone held upright: a tall poster without any text, the title written under it. The
  // server's own poster (title printed on it) is the fallback, then without our title.
  const tall = matchMedia("(max-width: 700px) and (orientation: portrait)").matches;
  const backdropOf = (it) => {
    const id = it.BackdropImageTags?.length ? it.Id : it.ParentBackdropItemId;
    const tag = it.BackdropImageTags?.[0] || it.ParentBackdropImageTags?.[0];
    return { url: app.client.imageUrl(id, "Backdrop", { tag, maxWidth: tall ? 1280 : 1920 }), printed: false };
  };
  const ownPoster = (it) => {
    const [id, tag] = it.Type === "Episode" ? [it.SeriesId, it.SeriesPrimaryImageTag] : [it.Id, it.ImageTags?.Primary];
    return id && tag ? { url: app.client.imageUrl(id, "Primary", { tag, maxHeight: 1400 }), printed: true } : null;
  };
  const picture = async (it) => {
    if (!tall) return backdropOf(it);
    const url = await cleanPoster(it.Type === "Episode" ? it.SeriesId : it.Id);
    return url ? { url, printed: false } : ownPoster(it) || backdropOf(it);
  };
  const logoUrl = (it) => {
    const logoId = it.ImageTags?.Logo ? it.Id : it.ParentLogoItemId;
    const logoTag = it.ImageTags?.Logo || it.ParentLogoImageTag;
    return logoId && logoTag ? app.client.imageUrl(logoId, "Logo", { tag: logoTag, maxWidth: 600 }) : null;
  };
  const pictures = items.map(picture);
  const preloaded = [];
  // Load every picture once at the start, so swiping never waits for the network.
  const preload = () =>
    items.forEach((it, n) =>
      pictures[n].then((p) => {
        for (const url of [p.url, tall ? null : logoUrl(it)]) {
          if (!url) continue;
          const im = new Image();
          im.decoding = "async";
          im.src = url;
          preloaded.push(im);
        }
      }),
    );
  const openItem = (it) => app.open(it.Type === "Episode" ? { Id: it.SeriesId, Type: "Series" } : it);
  const show = async (n) => {
    i = (n + items.length) % items.length;
    const mine = ++turn;
    const it = items[i];
    let p = await pictures[i];
    if (mine !== turn) return; // swiped again meanwhile
    const draw = (pic) => {
      const img = lazyImg(pic.url);
      img.loading = "eager";
      img.addEventListener("error", () => {
        const own = pic.printed ? null : tall ? ownPoster(it) : null;
        if (own && mine === turn) {
          pictures[items.indexOf(it)] = Promise.resolve(own);
          text(own);
          draw(own);
        }
      });
      bg.append(img);
      while (bg.children.length > 2) bg.firstChild.remove();
    };
    const name = it.Type === "Episode" ? it.SeriesName : it.Name;
    const text = (pic) => {
      const logo = tall ? null : logoUrl(it);
      const resume = resumeSeconds(it) > 0;
      info.replaceChildren(
        ...[
          pic.printed ? null : logo ? h("img.hero-logo", { src: logo, alt: name }) : h("h1", name),
          metaRow(it),
          h("p.hero-overview", it.Overview || ""),
          tall
            ? null
            : h(
                "div.buttons",
                h("button.primary", { on: { click: () => playTitle(it) } }, resume ? "▶ Reprendre" : "▶ Lire"),
                h("button", { on: { click: () => openItem(it) } }, "Plus d'infos"),
              ),
        ].filter(Boolean),
      );
      // TV: the remote starts on « Reprendre », unless it is already somewhere.
      if (native() && el.isConnected && document.activeElement === document.body && scrollY < 100) focusFirst(info);
    };
    text(p);
    draw(p);
    if (el.isConnected) setTint(itemTint(it));
    const onDot = dots.contains(document.activeElement);
    dots.replaceChildren(
      ...items.map((_, k) => h("button.dot", { class: k === i ? "on" : undefined, "aria-label": `Élément ${k + 1}`, on: { click: (ev) => { ev.stopPropagation(); restart(k); } } })),
    );
    if (onDot) dots.children[i].focus({ preventScroll: true });
  };
  const resume = () => {
    clearInterval(timer);
    timer = setInterval(() => (document.contains(el) ? show(i + 1) : clearInterval(timer)), HERO_EVERY_MS);
  };
  const restart = (n) => {
    show(n);
    resume();
  };
  if (tall) el.addEventListener("click", () => openItem(items[i]));
  el.addEventListener("mouseenter", () => clearInterval(timer));
  el.addEventListener("mouseleave", resume);
  el.addEventListener("focusin", () => clearInterval(timer));
  el.addEventListener("focusout", resume);

  // Swipe (iPhone / iPad): left = next, right = previous. Nothing moves with the finger:
  // the new picture fades in. A mostly vertical move is left to the page scroll.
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
    else resume(); // a tap: leave everything in place so the click still happens
  };
  el.addEventListener("touchend", endTouch);
  el.addEventListener("touchcancel", endTouch);
  setTimeout(() => restart(0)); // once in the page, for the background colour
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
      homeCache = null;
      route();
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

async function renderHome() {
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

// -- grids (library, genre, person, search) ------------------------------------------------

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

async function renderLibrary(id) {
  const lib = await app.client.item(id);
  const type = { movies: ["Movie"], tvshows: ["Series"], boxsets: ["BoxSet"] }[lib.CollectionType];
  gridPage(lib.Name, { parentId: id, recursive: !!type, includeItemTypes: type }, { genresOf: type && lib.CollectionType !== "boxsets" ? id : null });
}

function renderGenre(name) {
  gridPage(name, { recursive: true, includeItemTypes: ["Movie", "Series"], genres: [name] });
}

async function renderPerson(id) {
  const p = await app.client.item(id);
  gridPage(p.Name, { recursive: true, includeItemTypes: ["Movie", "Series"], personIds: [id] });
}

function renderFavorites() {
  gridPage(
    "Ma liste",
    { recursive: true, includeItemTypes: ["Movie", "Series", "Episode"], filters: ["IsFavorite"] },
    { filterable: false, empty: "Ta liste est vide : touche le ♥ sur la fiche d'un film pour l'y ajouter." },
  );
}

function renderSearch() {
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
  setTint(itemTint(item));
  const ctx = cardCtx();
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
  if (playable || item.Type === "Series") {
    let fav = isFavorite(item);
    const icon = h("span.action-icon", fav ? "♥\uFE0E" : "♡\uFE0E");
    const btn = h("button.action", {
      class: fav ? "on" : undefined,
      on: {
        click: async () => {
          try {
            await c.setFavorite(item.Id, !fav);
          } catch (e) {
            return toast(e.message);
          }
          fav = !fav;
          icon.textContent = fav ? "♥\uFE0E" : "♡\uFE0E";
          btn.classList.toggle("on", fav);
          toast(fav ? "Ajouté à ma liste" : "Retiré de ma liste");
        },
      },
    }, icon, h("span", "Ma liste"));
    actions.append(btn);
  }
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

  if (surprise === item.Id) {
    actions.append(h("button.action", { on: { click: surpriseMe } }, h("span.action-icon", "↻"), h("span", "Un autre")));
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
        metaRow(item, { genres: false }),
        playable ? h("div.meta", [remainingLabel(item), endsAt(item, resume)].filter(Boolean).join(" · ")) : null,
        source ? h("div.tech", techChips(source).map((t) => h("span", t))) : null,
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
  const ctx = cardCtx();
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
  // Drawn again after each choice: the remote stays on the same button.
  const redraw = (focus) => {
    save();
    const y = scrollY;
    renderSettings();
    scrollTo(0, y);
    page().querySelector(`[data-key="${focus}"]`)?.focus({ preventScroll: true });
  };
  const opt = (name, value, label) =>
    h("button.pill", {
      class: store.prefs[name] === value ? "active" : undefined,
      "data-key": `${name}-${value}`,
      on: {
        click: () => {
          store.prefs[name] = value;
          redraw(`${name}-${value}`);
        },
      },
    }, label);
  const videoModes = native()?.videoModes ? JSON.parse(native().videoModes()) : [];
  const rows = homeRows(store.prefs.home);
  const saveRows = (focus) => {
    store.prefs.home = rows.map(({ id, on }) => ({ id, on }));
    redraw(focus);
  };
  const swap = (i, j, key) => {
    [rows[i], rows[j]] = [rows[j], rows[i]];
    saveRows(key);
  };
  const homeEditor = h(
    "div.home-editor",
    rows.map((r, i) =>
      h(
        "div.home-line",
        h("button.toggle", {
          class: r.on ? "on" : undefined, role: "switch", "aria-checked": String(r.on), "data-key": `on-${r.id}`,
          on: { click: () => { r.on = !r.on; saveRows(`on-${r.id}`); } },
        }, h("span.toggle-knob"), h("span.toggle-label", r.label)),
        h("button.move", { disabled: i === 0, "aria-label": `Monter ${r.label}`, "data-key": `up-${r.id}`, on: { click: () => swap(i, i - 1, `up-${r.id}`) } }, "↑"),
        h("button.move", { disabled: i === rows.length - 1, "aria-label": `Descendre ${r.label}`, "data-key": `down-${r.id}`, on: { click: () => swap(i, i + 1, `down-${r.id}`) } }, "↓"),
      ),
    ),
  );
  page().replaceChildren(
    h("div.page-head", h("h1", "Réglages")),
    h(
      "div.settings",
      h("h3", "Langue par défaut"),
      h("div.buttons", opt("lang", "vf", "VF (français)"), opt("lang", "vo", "VO (version originale)")),
      h("h3", "Sous-titres"),
      h("div.buttons", opt("subtitles", "auto", "Automatiques"), opt("subtitles", "none", "Jamais par défaut")),
      videoModes.length ? [
        h("h3", "Lecteur vidéo"),
        h("p.meta.small", "Laisse sur « Automatique » : la box choisit ce qui marche. À changer seulement si l'image d'un film a un problème."),
        h("div.buttons", opt("videoMode", -1, "Automatique (conseillé)"), videoModes.map((label, i) => opt("videoMode", i, label))),
      ] : null,
      h("h3", "Page d'accueil"),
      h("p.meta.small", "Choisis les rangées affichées et leur ordre."),
      homeEditor,
      h("h3", "Profils"),
      h("p.meta", `${store.userName || ""} sur ${store.serverUrl}`),
      h("p.meta.small", "Un profil par personne : chacun a ses reprises, ses épisodes vus et sa liste."),
      h(
        "div.buttons",
        several(store) ? h("button", { on: { click: changeProfile } }, "Changer de profil") : null,
        h("button", { on: { click: () => renderLogin("", { add: true, back: start }) } }, "Ajouter un profil"),
        native() ? null : h("button", { on: { click: connectTV } }, "Connecter une TV"),
        h("button", { on: { click: signOut } }, several(store) ? `Retirer ${store.userName} de cet appareil` : "Se déconnecter"),
      ),
      native()?.versionCode ? updateLine() : null,
      h("p.meta.small", native() ? "Application TV · lecture directe du fichier original." : "Version web · ajoutez-la à l'écran d'accueil depuis le menu Partager."),
    ),
  );
}

/** TV app: its version, and the button when the server has a newer one. */
function updateLine() {
  const text = h("p.meta", `Version ${native().versionName()}`);
  const buttons = h("div.buttons");
  const look = async () => {
    text.textContent = `Version ${native().versionName()} · recherche…`;
    const u = await findUpdate(store.serverUrl);
    text.textContent = `Version ${native().versionName()} · ${
      u ? `la ${u.versionName} est disponible` : u === null ? "c'est la dernière" : "le serveur ne dit pas s'il y en a une plus récente"}`;
    buttons.replaceChildren(
      u ? h("button.primary", { on: { click: () => offerUpdate(u) } }, "Mettre à jour")
        : h("button", { on: { click: async () => { await look(); buttons.querySelector("button")?.focus(); } } }, "Rechercher une mise à jour"),
    );
  };
  look();
  return [h("h3", "Mise à jour"), text, buttons];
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
  const c = app.client;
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
  document.body.dataset.page = name || "home";
  if (name && !["home", "item", "play"].includes(name)) setTint("");
  page().replaceChildren(h("div.status", "Chargement…"));
  try {
    if (name === "library") await renderLibrary(arg);
    else if (name === "libraries") await renderLibraries();
    else if (name === "item") await renderItem(arg);
    else if (name === "genre") renderGenre(arg);
    else if (name === "person") await renderPerson(arg);
    else if (name === "favorites") renderFavorites();
    else if (name === "search") renderSearch();
    else if (name === "settings") renderSettings();
    else if (name === "play") await renderPlay(arg);
    else await renderHome();
  } catch (e) {
    // Left meanwhile for the sign-in or « Qui regarde ? », or somebody else watches by now.
    if (c !== app.client || !page()) return;
    onError(e);
  }
  if (c !== app.client || !page()) return;
  // On the TV's home page the banner takes the focus itself, once it is there.
  const waits = ["search", "play"].includes(name) || (native() && page().querySelector(".hero-slot"));
  if (!waits && !page().contains(document.activeElement)) focusFirst(page());
}

const focusFirst = (box) => box.querySelector("button, a[href], input")?.focus({ preventScroll: true });

function start() {
  backHere = null;
  makeClient();
  shell();
  refreshMe();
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
// Android phones and tablets get the same one.
const touchDevice = !native() && matchMedia("(pointer: coarse)").matches;
if (isIOS() || touchDevice || new URLSearchParams(location.search).has("ios")) document.body.classList.add("ios");
/** « Retour »; false when there is nothing to go back to. */
function goBack() {
  if (["login", "profiles"].includes(document.body.dataset.page)) {
    if (!backHere) return false;
    backHere();
    return true;
  }
  return !!store.token && !!location.hash && location.hash !== "#/home" && app.back();
}
installNav({
  // The top bar is outside #page: the remote must reach it too.
  root: () => document.body,
  start: () => document.querySelector("#page"),
  onBack: goBack,
});
// Android TV app: the remote's Back key comes from the native side.
globalThis.jellyBack = () => {
  if (document.querySelector(".modal")) {
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    return true;
  }
  return goBack();
};

makeClient();
if ((several(store) && (!store.token || !alreadyChosen())) || (store.profiles.length && !store.userId)) showProfiles();
else if (store.serverUrl && store.token && store.userId) start();
else renderLogin("", { userName: store.userName });
