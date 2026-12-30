// Around the pages: top bar, bottom tab bar (phone), « Médias », error message.

import { surpriseMe } from "./actions.js";
import { AuthError } from "./api.js";
import { avatar, changeProfile, renderLogin, showProfiles } from "./login.js";
import { expire, several } from "./profiles.js";
import { canRequest, markWaiting } from "./requests.js";
import { app, go, page, save, store } from "./state.js";
import { h, lazyImg, setTitle } from "./ui.js";
import { findUpdate, offerUpdate } from "./update.js";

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

export const ICONS = {
  home: '<svg viewBox="0 0 24 24"><path fill-rule="evenodd" d="M5 4h14a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3zm5 4.6v6.8L15.6 12z"/></svg>',
  favorites: '<svg viewBox="0 0 24 24"><path d="M12 20.5 4.3 13a5 5 0 0 1 7.1-7.1l.6.6.6-.6a5 5 0 0 1 7.1 7.1z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
  libraries: '<svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4.2l2 2.2H19a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10.4h18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
  more: '<svg viewBox="0 0 24 24"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
  requests: '<svg viewBox="0 0 24 24"><path d="M12 4v11m-4.5-4.5L12 15l4.5-4.5M4 16v2.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  search: '<svg viewBox="0 0 24 24"><path d="M10.5 3a7.5 7.5 0 0 1 5.9 12.1l4.8 4.8-1.4 1.4-4.8-4.8A7.5 7.5 0 1 1 10.5 3zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z"/></svg>',
  settings: '<svg viewBox="0 0 24 24"><path d="M12 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8zm8.9 5.4-.1-2.8 2-1.6-2-3.5-2.4.9-2.4-1.4L15.6 2h-4l-.4 2.5-2.4 1.4-2.4-.9-2 3.5 2 1.6v2.8l-2 1.6 2 3.5 2.4-.9 2.4 1.4.4 2.5h4l.4-2.5 2.4-1.4 2.4.9 2-3.5z"/></svg>',
};

function tab(route, label) {
  const icon = h("span.tab-icon");
  icon.innerHTML = ICONS[route]; // constant SVG, no data from the server
  return h("a.tab-item", { href: `#/${route}`, "data-route": route }, icon, h("span", label));
}

export function shell() {
  const nav = h(
    "nav.topbar",
    h("a.brand", { href: "#/home" }, "JellyPlayer"),
    h("a.nav", { href: "#/home", "data-route": "home" }, "Accueil"),
    h("span.nav-libs"),
    h("a.nav", { href: "#/favorites", "data-route": "favorites" }, "Ma liste"),
    canRequest() ? h("a.nav", { href: "#/requests", "data-route": "requests" }, "Demandes") : null,
    h("span.grow"),
    h("button.nav.surprise", { on: { click: surpriseMe } }, "Surprends-moi"),
    h("a.nav.icon", { href: "#/search", "data-route": "search", title: "Rechercher" }, "⌕"),
    h("a.nav.icon", { href: "#/settings", "data-route": "settings", title: "Réglages" }, "⚙"),
    several(store) ? h("button.nav.who", { title: "Changer de profil", on: { click: changeProfile } }, avatar(store), h("span", store.userName)) : null,
  );
  const tabs = h(
    `nav.tabbar${ROOMY.matches ? "" : ".mini"}${canRequest() ? ".six" : ""}`,
    tab("home", "Accueil"),
    tab("favorites", "Ma liste"),
    tab("libraries", "Médias"),
    canRequest() ? tab("requests", "Demandes") : null,
    tab("settings", "Réglages"),
    tab("search", "Recherche"),
  );
  document.body.replaceChildren(nav, h("main#page"), h("div.status-blur"), tabs);
  findUpdate().then((u) => {
    if (u) nav.querySelector(".surprise").before(h("button.nav.update-pill", { on: { click: () => offerUpdate(u) } }, "⬇ Mettre à jour"));
  });
  markWaiting();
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
export const videoViews = (views) => views.filter((v) => !["music", "books", "photos", "livetv"].includes(v.CollectionType));

const TABS_OPEN_MS = 5000;
/** iPad, in both directions: room for all the tabs, the bar never folds. A phone on its side is as
 *  wide but lower; a narrow Split View is a phone. */
const ROOMY = matchMedia("(min-width: 701px) and (min-height: 501px)");
let foldTabs = () => {};
ROOMY.addEventListener("change", () => {
  foldTabs();
  document.querySelector(".tabbar")?.classList.toggle("mini", !ROOMY.matches);
});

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

export function markNav() {
  foldTabs();
  const route = location.hash.replace(/^#\//, "");
  for (const a of document.querySelectorAll(".topbar .nav, .tabbar .tab-item")) {
    const r = a.dataset.route;
    let on = route === r || route.startsWith(r + "/");
    if (r === "libraries") on ||= /^(library|genre|person)\//.test(route);
    if (r === "requests") on ||= /^(request|discover)\//.test(route);
    if (r === "home") on ||= route === "" || /^item\//.test(route);
    a.classList.toggle("active", on);
  }
  // Small bar: the current tab and the search stay; in the settings, only the tab.
  const tabs = [...document.querySelectorAll(".tabbar .tab-item")];
  const current = tabs.find((a) => a.classList.contains("active") && a.dataset.route !== "search") || tabs[0];
  for (const a of tabs) a.classList.toggle("keep", a === current || (a.dataset.route === "search" && route !== "settings"));
}

export async function renderLibraries() {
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

export function onError(e) {
  if (e instanceof AuthError) {
    expire(store);
    save();
    return renderLogin("Session expirée : reconnecte-toi.", { userName: store.userName, back: several(store) ? showProfiles : null });
  }
  page()?.replaceChildren(h("div.status.error", e.message || String(e)));
}
