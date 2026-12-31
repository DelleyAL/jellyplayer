// JellyPlayer web: the same app as on the PC, for iPhone, iPad and the TV box.
// Starts the app and shows the page of the address (hash routes): #/home, #/library/<id>,
// #/item/<id>, #/genre/<name>, #/person/<id>, #/favorites, #/search, #/requests, #/discover/<category>, #/request/<movie|tv>/<id>, #/settings, #/play/<id>.
// One module per page; what they share is in state.js.

import { renderItem } from "./details.js";
import { renderFavorites, renderGenre, renderLibrary, renderPerson, renderSearch } from "./grids.js";
import { renderHome } from "./home.js";
import { fmtTime, resumeSeconds } from "./labels.js";
import { alreadyChosen, refreshMe, renderLogin, showProfiles } from "./login.js";
import { installNav, keyboardOnOk } from "./nav.js";
import { isIOS, native, playItem } from "./player.js";
import { several } from "./profiles.js";
import { findSeerr, renderDiscover, renderRequest, renderRequests } from "./requests.js";
import { renderSettings } from "./settings.js";
import { markNav, onError, renderLibraries, shell } from "./shell.js";
import { app, focusFirst, go, makeClient, page, returnFromPlayer, session, setTint, store } from "./state.js";
import { choose, h } from "./ui.js";

async function renderPlay(id) {
  // Reached by « back », « forward » or a reload, not by a « Lecture » button: show the
  // item's page instead of starting again (that made « Retour » loop on the player).
  if (!session.pendingPlay) {
    go(`#/item/${id}`, { replace: true });
    return;
  }
  const opts = session.pendingPlay;
  session.pendingPlay = null;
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
  // On the way to the player, and from one episode to the next: already its black screen.
  const opening = name === "play" && !!session.pendingPlay && !native();
  document.body.classList.toggle("playing", opening);
  page().replaceChildren(opening ? h("div.player", h("div.player-status", "Chargement…")) : h("div.status", "Chargement…"));
  try {
    if (name === "library") await renderLibrary(arg);
    else if (name === "libraries") await renderLibraries();
    else if (name === "item") await renderItem(arg);
    else if (name === "genre") renderGenre(arg);
    else if (name === "person") await renderPerson(arg);
    else if (name === "favorites") renderFavorites();
    else if (name === "search") renderSearch();
    else if (name === "requests") await renderRequests();
    else if (name === "discover") await renderDiscover(arg);
    else if (name === "request") await renderRequest(arg);
    else if (name === "settings") renderSettings();
    else if (name === "play") await renderPlay(arg);
    else await renderHome();
  } catch (e) {
    document.body.classList.remove("playing");
    native()?.showLoading(false);
    // Left meanwhile for the sign-in or « Qui regarde ? », or somebody else watches by now.
    if (c !== app.client || !page()) return;
    onError(e);
  }
  if (c !== app.client || !page()) return;
  // On the TV's home page the banner takes the focus itself, once it is there.
  const waits = ["search", "play"].includes(name) || (native() && page().querySelector(".hero-slot"));
  if (!waits && !page().contains(document.activeElement)) focusFirst(page());
}

function start() {
  session.backHere = null;
  makeClient();
  shell();
  refreshMe();
  // Back / forward (and an address typed by hand) come as popstate.
  window.onpopstate = () => {
    returnFromPlayer();
    route();
  };
  if (!location.hash || location.hash === "#/") history.replaceState(null, "", "#/home");
  route();
  const c = app.client;
  findSeerr().then((found) => {
    if (!found || c !== app.client || app.stopPlayback) return; // the next start shows it
    shell();
    route();
  });
}

if (native()) {
  document.body.classList.add("tv");
  keyboardOnOk();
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
    if (!session.backHere) return false;
    session.backHere();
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

Object.assign(app, { route, start });
makeClient();
if ((several(store) && (!store.token || !alreadyChosen())) || (store.profiles.length && !store.userId)) showProfiles();
else if (store.serverUrl && store.token && store.userId) start();
else renderLogin("", { userName: store.userName });
