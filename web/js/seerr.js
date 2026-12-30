// Client of Seerr, where films and series that are not in the library can be requested.
// Every endpoint was checked against seerr-api.yml of Seerr 3.5.2.

import { NETWORKS, STUDIOS } from "./catalogue.js";

const TIMEOUT_MS = 20_000;
const PICTURES = "https://image.tmdb.org/t/p";

const WHITE = "_filter(duotone,ffffff,bababa)"; // of TMDB, for the logos: readable on a dark card
const LAST_PAGE = 500; // TMDB gives no more

/** MediaInfo.status */
const PENDING = 2;
const PROCESSING = 3;
const PARTIAL = 4;
const AVAILABLE = 5;
/** MediaRequest.status */
const WAITING = 1;
const DECLINED = 3;
/** User.permissions, a sum of these */
const ADMIN = 2;
const MANAGE_REQUESTS = 16;

/** Not a JellyfinError: a refusal of Seerr must never sign the person out of Jellyfin. */
export class SeerrError extends Error {}

/** Where Seerr probably is: behind the site itself (phone), or next to Jellyfin (TV). */
export function guessAddress(serverUrl, isNative) {
  if (!isNative) return "/seerr";
  const { protocol, hostname } = new URL(serverUrl);
  return hostname.startsWith("jellyfin.") ? `${protocol}//seerr.${hostname.slice(9)}` : `http://${hostname}:5055`;
}

const answers = new Map(); // number of the call → what waits for it
let calls = 0;

/** `fetch` of the TV app: a page may not ask another site, the app asks for it and keeps the
 *  session. Answers come back through jellySeerr(). */
export function nativeFetch(native, server) {
  globalThis.jellySeerr = (call, status, text) => {
    answers.get(call)?.({ status, ok: status >= 200 && status < 300, text: async () => text });
    answers.delete(call);
  };
  return (url, { method, body, signal }) => new Promise((resolve, reject) => {
    const call = ++calls;
    answers.set(call, (r) => (r.status ? resolve(r) : reject(new Error("no answer"))));
    signal.addEventListener("abort", () => answers.delete(call) && reject(new Error("too late")));
    native.seerr(call, server, method, url.slice(server.length), body || "");
  });
}

export class SeerrClient {
  constructor({ baseUrl, fetchImpl } = {}) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.jellyfin = null; // whoever signed in, to sign in again when the session ends
    this.sessions = 0; // how many times
    this.genres = {};
    this._fetch = fetchImpl || ((...a) => fetch(...a));
  }

  async request(method, path, options) {
    const used = this.sessions;
    try {
      return await this.ask(method, path, options);
    } catch (e) {
      if (!e.refused || !this.jellyfin) throw e;
      if (this.sessions === used) { // else another question has just signed in again
        this.again ||= this.open(this.jellyfin).finally(() => (this.again = null));
        await this.again;
        if (this.sessions === used) throw e; // still signed in: it is the right that is missing
      }
      return this.ask(method, path, options);
    }
  }

  async ask(method, path, { params = {}, json } = {}) {
    // Seerr refuses « + » for a space: no URLSearchParams.
    const q = Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), TIMEOUT_MS);
    let resp;
    try {
      resp = await this._fetch(`${this.baseUrl}/api/v1${path}${q ? "?" + q : ""}`, {
        method,
        headers: json === undefined ? {} : { "Content-Type": "application/json" },
        body: json === undefined ? undefined : JSON.stringify(json),
        credentials: "include", // the session is a cookie
        signal: abort.signal,
      });
    } catch {
      throw new SeerrError("Seerr ne répond pas.");
    } finally {
      clearTimeout(timer);
    }
    const text = await resp.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      /* a page, not an answer of Seerr */
    }
    // The same answer without a session and without the right to do something.
    if ([401, 403].includes(resp.status)) throw Object.assign(new SeerrError(data?.message || "Seerr refuse : ce compte n'en a pas le droit."), { refused: true });
    if (!resp.ok || !data) throw Object.assign(new SeerrError(data?.message || `Erreur de Seerr (${resp.status})`), { status: resp.status });
    return data;
  }

  /** Its version; fails when something else, or nothing, is at this address. */
  async version() {
    const { version } = await this.ask("GET", "/status", { params: { checkUpdateAvailable: false } }).catch((e) => {
      if (e.status) return {};
      throw e;
    });
    if (!version) throw new SeerrError("Seerr n'est pas à cette adresse.");
    return version;
  }

  me() {
    return this.ask("GET", "/auth/me");
  }

  /** The session left by the last visit when it is this person's, else a new one. */
  async open(jellyfin) {
    const plain = (id) => (id || "").replace(/-/g, "").toLowerCase();
    const me = await this.me().catch(() => null); // somebody else's, or none
    const who = me && plain(me.jellyfinUserId) === plain(jellyfin.userId) ? me : await this.signIn(jellyfin);
    this.jellyfin = jellyfin;
    return who;
  }

  /** Signs in without a password: Seerr asks Jellyfin for a code, which the person signed in
   *  here accepts at once (Quick Connect). `jellyfin`: a JellyfinClient. */
  async signIn(jellyfin) {
    const { code, secret } = await this.ask("POST", "/auth/jellyfin/quickconnect/initiate");
    await jellyfin.approveCode(code, jellyfin.userId);
    const me = await this.ask("POST", "/auth/jellyfin/quickconnect/authenticate", { json: { secret } });
    this.sessions += 1;
    return me;
  }

  async search(query) {
    const r = await this.request("GET", "/search", { params: { query, language: "fr" } });
    return titles(r.results);
  }

  /** One page of a category: {titles, more, name}. `key`: one of ROWS (catalogue.js), or of `tiles`. */
  async discover(key, page = 1) {
    const kind = key.startsWith("trending/") ? key.slice(9) : "";
    const params = { page };
    if (key !== "movies" && key !== "tv") params.language = "fr"; // there, it would keep only French productions
    if (kind) params.mediaType = kind;
    const r = await this.request("GET", `/discover/${kind ? "trending" : key}`, { params });
    return {
      titles: titles(r.results).filter((t) => !kind || t.mediaType === kind),
      more: page < Math.min(r.totalPages || 1, LAST_PAGE),
      name: categoryName(r, key),
    };
  }

  /** The categories in a list of pictures (`isTiles`): genres, studios or networks. */
  async tiles(key) {
    if (key === "studios" || key === "networks") return companyTiles(key);
    this.genres[key] ||= genreTiles(key, await this.request("GET", `/discover/${key}`, { params: { language: "fr" } }));
    return this.genres[key];
  }

  /** A film or a series (`kind`: "movie" or "tv"), with its seasons and its state. */
  async title(kind, id) {
    return { ...(await this.request("GET", `/${kind}/${id}`, { params: { language: "fr" } })), mediaType: kind };
  }

  /** Titles requested, the newest first, each with its `request`: those of `userId`, else all
   *  that this person may see (everybody's for those who decide). */
  async requested(userId, take = 20) {
    const params = { take, sort: "added", ...(userId ? { requestedBy: userId } : {}) };
    const r = await this.request("GET", "/request", { params });
    const seen = new Set();
    const list = (r.results || []).filter((x) => !seen.has(x.media.tmdbId) && seen.add(x.media.tmdbId));
    const found = await Promise.all(list.map((x) => this.title(x.type || x.media.mediaType, x.media.tmdbId).then((t) => ({ ...t, request: x })).catch(() => null)));
    return found.filter(Boolean);
  }

  /** Requests that wait for a decision, the oldest first, each with its `title`. For those who
   *  decide (`decides`). */
  async waiting(take = 50) {
    const params = { take, filter: "pending", sort: "added", sortDirection: "asc" };
    const r = await this.request("GET", "/request", { params });
    return Promise.all((r.results || []).map(async (x) => {
      const kind = x.type || x.media.mediaType;
      return { ...x, title: await this.title(kind, x.media.tmdbId).catch(() => ({ id: x.media.tmdbId, mediaType: kind })) };
    }));
  }

  async waitingCount() {
    return (await this.request("GET", "/request/count")).pending || 0;
  }

  /** Accepts or refuses somebody's request. */
  decide(requestId, accept) {
    return this.request("POST", `/request/${requestId}/${accept ? "approve" : "decline"}`);
  }

  /** `seasons`: season numbers, for a series. */
  add(title, seasons) {
    const json = { mediaType: title.mediaType, mediaId: title.id };
    if (title.mediaType === "tv") json.seasons = seasons;
    return this.request("POST", "/request", { json });
  }
}

/** May this Seerr account accept the requests of the others? */
export const decides = (me) => ((me?.permissions || 0) & (ADMIN | MANAGE_REQUESTS)) !== 0;

export const isWaiting = (request) => request.status === WAITING;

const titles = (list) => (list || []).filter((t) => t.mediaType === "movie" || t.mediaType === "tv");

/** Does this category hold others, shown as pictures? */
export const isTiles = (key) => key === "studios" || key === "networks" || key.startsWith("genreslider/");

/** Each genre with a picture that no genre before it has: they often share their titles. */
export function genreTiles(key, genres) {
  const path = key.endsWith("/tv") ? "tv" : "movies";
  const used = new Set();
  return genres.map((g) => {
    const pictures = g.backdrops || [];
    const picture = pictures.find((p) => !used.has(p)) || pictures[0] || null;
    used.add(picture);
    return { key: `${path}/genre/${g.id}`, name: g.name, picture, logo: false };
  });
}

export function companyTiles(key) {
  const [path, companies] = key === "studios" ? ["movies/studio", STUDIOS] : ["tv/network", NETWORKS];
  return companies.map(([number, name, logo]) => ({ key: `${path}/${number}`, name, picture: WHITE + logo, logo: true }));
}

/** Title of the page of a genre, a studio or a network. */
export function categoryName(answer, key) {
  if (answer.genre?.name) return `${key.startsWith("tv/") ? "Séries" : "Films"} · ${answer.genre.name}`;
  return (answer.studio || answer.network)?.name || "";
}

export const picture = (path, width = "w342") => (path ? `${PICTURES}/${width}${path}` : null);
export const nameOf = (t) => t.title || t.name || "";
export const yearOf = (t) => (t.releaseDate || t.firstAirDate || "").slice(0, 4);

export const askedBy = (r) => r.requestedBy?.displayName || r.requestedBy?.username || "quelqu'un";

/** « Film », « Saisons 1, 2 »: what a request is about. */
export function askedFor(r, kind) {
  if (kind === "movie") return "Film";
  const numbers = (r.seasons || []).map((s) => s.seasonNumber).sort((a, b) => a - b);
  return numbers.length > 1 ? `Saisons ${numbers.join(", ")}` : `Saison ${numbers[0] ?? "?"}`;
}

/** Download progress in %, or null when nothing is downloading. */
export function downloaded(info) {
  const files = (info?.downloadStatus || []).filter((d) => d.size > 0);
  const size = files.reduce((n, d) => n + d.size, 0);
  return size ? Math.round((100 * (size - files.reduce((n, d) => n + d.sizeLeft, 0))) / size) : null;
}

/** State of a title, for its poster and its page: {key, label}, or null when never requested. */
export function stateOf(info) {
  const status = info?.status;
  if (status === AVAILABLE) return { key: "available", label: "Disponible" };
  const pct = downloaded(info);
  if (pct !== null) return { key: "download", label: `⬇\uFE0E ${pct}\u00a0%` };
  if (status === PROCESSING) return { key: "accepted", label: "Acceptée" };
  if (status === PENDING) return { key: "pending", label: "En attente" };
  if (status === PARTIAL) return { key: "partial", label: "En partie" };
  const last = (info?.requests || []).slice(-1)[0]; // no at(): Chrome 91 on some boxes
  if (last?.status === DECLINED) return { key: "declined", label: "Refusée" };
  return null;
}

/** Seasons of a series (without the specials): [{number, episodes, state}]. */
export function seasonsOf(title) {
  const info = title.mediaInfo || {};
  const asked = new Set((info.requests || []).filter((r) => r.status !== DECLINED).flatMap((r) => (r.seasons || []).map((s) => s.seasonNumber)));
  return (title.seasons || []).filter((s) => s.seasonNumber > 0).map((s) => {
    const status = (info.seasons || []).find((x) => x.seasonNumber === s.seasonNumber)?.status;
    const state = stateOf({ status }) || (asked.has(s.seasonNumber) ? stateOf({ status: PENDING }) : null);
    return { number: s.seasonNumber, episodes: s.episodeCount, state };
  });
}
