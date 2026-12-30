// Several people on one device. A profile is a Jellyfin account that signed in here: its own
// « Reprendre », watched marks and list come from the server; its language and home rows are
// kept here. Pure functions on the saved state, tested with node.
//
// The values of the person watching stay at the top level of the state, where they were
// before profiles existed; `profiles` holds everybody, that person included.

/** Belongs to the screen, not to the person. */
const DEVICE_PREFS = ["videoMode", "beta"];
const DEFAULT_PREFS = { lang: "vf", subtitles: "auto", videoMode: -1, beta: false };
const IDENTITY = ["userId", "userName", "token", "serverUrl", "deviceId", "image"];
const COLORS = ["#1e88c9", "#d9534f", "#3a9d5d", "#8e5bd0", "#d98a1f", "#c2478f", "#2aa3a3", "#6b7785"];

const newId = () =>
  globalThis.crypto?.randomUUID ? crypto.randomUUID().replace(/-/g, "") : String(Math.random()).slice(2);

const find = (s, userId) => s.profiles.find((p) => p.userId === userId);

/** The saved state, repaired; one from before the profiles becomes the first profile. */
export function openState(raw) {
  const s = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  s.deviceId ||= newId();
  s.prefs = { ...DEFAULT_PREFS, ...(s.prefs || {}) };
  s.profiles = (Array.isArray(s.profiles) ? s.profiles : []).filter((p) => p && p.userId && p.serverUrl);
  return remember(s);
}

/** Writes the current person's values into the list. */
export function remember(s) {
  if (!s.userId || !s.serverUrl) return s;
  const mine = { prefs: { ...s.prefs } };
  for (const k of IDENTITY) mine[k] = s[k] ?? null;
  const i = s.profiles.findIndex((p) => p.userId === s.userId);
  if (i < 0) s.profiles.push(mine);
  else s.profiles[i] = mine;
  return s;
}

function become(s, p) {
  const device = Object.fromEntries(DEVICE_PREFS.map((k) => [k, s.prefs[k]]));
  for (const k of IDENTITY) s[k] = p[k] ?? null;
  s.prefs = { ...DEFAULT_PREFS, ...(p.prefs || {}), ...device };
}

/** Another person watches from now on. */
export function pick(s, userId) {
  remember(s);
  const p = find(s, userId);
  if (p) become(s, p);
  return !!p;
}

/** Someone has just signed in: they are the one watching. Returns the session this replaces,
 *  to be closed on the server, or null. */
export function signedIn(s, who) {
  remember(s);
  const known = find(s, who.userId);
  // The very first sign-in keeps the choices already made on this device.
  const prefs = known ? known.prefs : s.profiles.length ? {} : s.prefs;
  become(s, { ...who, prefs });
  remember(s);
  return known?.token && known.token !== who.token && known.deviceId !== who.deviceId ? known : null;
}

/** The current person leaves this device. */
export function forget(s) {
  s.profiles = s.profiles.filter((p) => p.userId !== s.userId);
  s.token = s.userId = s.image = null;
  if (s.profiles.length) s.userName = null;
}

/** The server no longer accepts the current session: the person stays, without a token. */
export function expire(s) {
  s.token = null;
  remember(s);
}

/** Two sessions never share a device id: some server versions close the first one. */
export function deviceIdFor(s, userName) {
  if (!s.profiles.length) return s.deviceId;
  const name = (userName || "").trim().toLowerCase();
  return s.profiles.find((p) => name && (p.userName || "").toLowerCase() === name)?.deviceId || newId();
}

export const several = (s) => s.profiles.length > 1;
export const colorOf = (s, userId) => COLORS[Math.max(0, s.profiles.findIndex((p) => p.userId === userId)) % COLORS.length];
export const initial = (name) => ([...(name || "").trim()][0] || "?").toUpperCase();

/** « 123456 » is easier to read as « 123 456 »; typed back with or without the space. */
export const showCode = (code) => String(code).replace(/^(\d{3})(\d{3})$/, "$1 $2");
export const readCode = (text) => String(text || "").replace(/\D/g, "");
