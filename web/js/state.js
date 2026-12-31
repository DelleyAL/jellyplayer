// What every page shares: the settings kept on the device, the client, the current page.
// Imports no page, so that any page can import it.

import { JellyfinClient } from "./api.js";
import { PERSON_TYPES } from "./labels.js";
import { openState, remember } from "./profiles.js";

const STORE_KEY = "jellyplayer";

function readStore() {
  try {
    return JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
  } catch {
    return {};
  }
}

export const store = openState(readStore());
export const save = () => localStorage.setItem(STORE_KEY, JSON.stringify(remember(store)));
save();

/** Kept while the app is open, emptied when somebody else watches. */
export const session = {
  surprise: null, // id of the title drawn by « Surprends-moi »
  homeCache: null, // banner and genre picks stay the same while the app is open
  pendingPlay: null, // options of the « Lecture » button just pressed
  followed: null, // {from, to}: episode the player was opened on, and the one it went on to
  backHere: null, // where « Retour » goes from the sign-in pages
};

export const app = {
  route: null, // shows the page of the address (app.js)
  start: null, // opens the app for the person signed in (app.js)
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
  /** The player goes on from the episode `id` to `next`. */
  playNext(id, next, opts) {
    session.followed = { from: session.followed?.to === id ? session.followed.from : id, to: next };
    session.pendingPlay = opts;
    go(`#/play/${next}`, { replace: true });
  },
  open(item) {
    if (PERSON_TYPES.has(item.Type)) go(`#/person/${item.Id}`);
    else if (["CollectionFolder", "UserView", "Folder", "BoxSet", "Playlist"].includes(item.Type))
      go(`#/library/${item.Id}`);
    else go(`#/item/${item.Id}`);
  },
};

/** « Retour » from the player: the page of the episode it was opened on becomes the one of the
 *  last episode played. */
export function returnFromPlayer() {
  const { from, to } = session.followed || {};
  session.followed = null;
  if (from && location.hash === `#/item/${from}`) history.replaceState(null, "", `#/item/${to}`);
}

/** Page background: the colour of the film shown, or the default one. */
export function setTint(color) {
  document.documentElement.style.setProperty("--bg", color || "var(--bg-base)");
}

export function makeClient() {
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

// Pages change with history.pushState, never by setting location.hash: in the iPhone Home
// Screen app (iOS 27), a hash change reloads the whole page about 300 ms later, which
// stopped every film before it started. pushState does not.

export function go(hash, { replace = false } = {}) {
  if (replace) history.replaceState(null, "", hash);
  else if (hash !== location.hash) history.pushState(null, "", hash);
  app.route();
}

export const page = () => document.querySelector("#page");

export const focusFirst = (box) => box.querySelector("button, a[href], input")?.focus({ preventScroll: true });
