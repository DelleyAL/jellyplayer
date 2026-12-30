// Client of Seerr, where films and series that are not in the library can be requested.
// Every endpoint was checked against seerr-api.yml of Seerr 3.5.2.

import { AuthError, JellyfinError } from "./api.js";

const TIMEOUT_MS = 20_000;
const PICTURES = "https://image.tmdb.org/t/p";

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

export class SeerrClient {
  constructor({ baseUrl, fetchImpl } = {}) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this._fetch = fetchImpl || ((...a) => fetch(...a));
  }

  async request(method, path, { params = {}, json } = {}) {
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
      throw new JellyfinError("Seerr ne répond pas");
    } finally {
      clearTimeout(timer);
    }
    if (resp.status === 401 || (resp.status === 403 && path === "/auth/me")) throw new AuthError("Non connecté à Seerr");
    const text = await resp.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      /* an error page */
    }
    if (!resp.ok) throw new JellyfinError(data.message || `Erreur de Seerr (${resp.status})`);
    return data;
  }

  me() {
    return this.request("GET", "/auth/me");
  }

  /** The session left by the last visit when it is this person's, else a new one. */
  async open(jellyfin) {
    const plain = (id) => (id || "").replace(/-/g, "").toLowerCase();
    const me = await this.me().catch(() => null); // somebody else's, or none
    if (me && plain(me.jellyfinUserId) === plain(jellyfin.userId)) return me;
    return this.signIn(jellyfin);
  }

  /** Signs in without a password: Seerr asks Jellyfin for a code, which the person signed in
   *  here accepts at once (Quick Connect). `jellyfin`: a JellyfinClient. */
  async signIn(jellyfin) {
    const { code, secret } = await this.request("POST", "/auth/jellyfin/quickconnect/initiate");
    await jellyfin.approveCode(code, jellyfin.userId);
    return this.request("POST", "/auth/jellyfin/quickconnect/authenticate", { json: { secret } });
  }

  async search(query) {
    const r = await this.request("GET", "/search", { params: { query, language: "fr" } });
    return titles(r.results);
  }

  async trending() {
    return titles((await this.request("GET", "/discover/trending", { params: { language: "fr" } })).results);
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

export const picture = (path, width = "w342") => (path ? `${PICTURES}/${width}${path}` : null);
export const nameOf = (t) => t.title || t.name || "";
export const yearOf = (t) => (t.releaseDate || t.firstAirDate || "").slice(0, 4);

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
  const last = (info?.requests || []).at(-1);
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
