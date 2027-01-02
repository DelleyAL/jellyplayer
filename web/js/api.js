// Jellyfin HTTP client for the browser (port of jellyplayer/api.py).
// Auth: only the `Authorization: MediaBrowser ...` header. The token is never logged.
// Exception: a <video> element cannot send headers, so media URLs carry `ApiKey=`
// (the server's own TranscodingUrl does the same).

const TICKS_PER_SECOND = 10_000_000;
const CLIENT_NAME = "JellyPlayer";
const VERSION = "0.1.0";
const REQUEST_TIMEOUT_MS = 15_000;
const TRACKS_KEY = "tracks"; // in the display preferences of a series

export const ticksToSeconds = (t) => (t || 0) / TICKS_PER_SECOND;
export const secondsToTicks = (s) => Math.round((s || 0) * TICKS_PER_SECOND);

export class JellyfinError extends Error {}
export class AuthError extends JellyfinError {}
export class NotFoundError extends JellyfinError {}

function readTracks(prefs) {
  let kept;
  try {
    kept = JSON.parse(prefs.CustomPrefs?.[TRACKS_KEY] || "{}");
  } catch {
    return {};
  }
  const track = (v) => typeof v === "object" && !Array.isArray(v);
  const out = {};
  if (kept?.audio && track(kept.audio)) out.audio = kept.audio;
  if (kept?.subtitle !== undefined && track(kept?.subtitle)) out.subtitle = kept.subtitle;
  return out;
}

export function normalizeUrl(url) {
  let u = (url || "").trim().replace(/\/+$/, "");
  if (u && !u.includes("://")) u = "http://" + u;
  return u;
}

const quote = (v) => String(v).replace(/[\\",]/g, (c) => (c === "," ? " " : ""));

function deviceName() {
  const ua = (globalThis.navigator && navigator.userAgent) || "";
  if (/iPad/.test(ua) || (/Macintosh/.test(ua) && globalThis.navigator?.maxTouchPoints > 1)) return "iPad";
  if (/iPhone/.test(ua)) return "iPhone";
  if (/Android/.test(ua)) return "Android";
  if (/Macintosh/.test(ua)) return "Mac";
  return "Navigateur";
}

export class JellyfinClient {
  constructor({ baseUrl, deviceId, token = null, userId = null, device = deviceName(), fetchImpl = null, imageBase = null }) {
    this.baseUrl = normalizeUrl(baseUrl);
    this.deviceId = deviceId;
    this.token = token || null;
    this.userId = userId || null;
    this.device = device;
    this.imageBase = imageBase || null; // where pictures are read, when not the server itself
    this._fetch = fetchImpl || ((...a) => globalThis.fetch(...a));
  }

  authHeader() {
    const parts = [
      `Client="${CLIENT_NAME}"`,
      `Device="${quote(this.device)}"`,
      `DeviceId="${quote(this.deviceId)}"`,
      `Version="${VERSION}"`,
    ];
    if (this.token) parts.push(`Token="${quote(this.token)}"`);
    return "MediaBrowser " + parts.join(", ");
  }

  url(path, params = {}) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v === undefined || v === null || v === "") continue;
      q.set(k, Array.isArray(v) ? v.join(",") : String(v));
    }
    const qs = q.toString();
    return `${this.baseUrl}${path}${qs ? "?" + qs : ""}`;
  }

  async request(method, path, { params, json, keepalive = false, timeoutMs = REQUEST_TIMEOUT_MS } = {}) {
    const headers = { Authorization: this.authHeader() };
    if (json !== undefined) headers["Content-Type"] = "application/json";
    // Without a limit, an unreachable address (VPN off, wrong name) waits for minutes.
    const abort = typeof AbortController === "function" ? new AbortController() : null;
    const timer = abort ? setTimeout(() => abort.abort(), timeoutMs) : null;
    let resp;
    try {
      resp = await this._fetch(this.url(path, params), {
        method,
        headers,
        body: json !== undefined ? JSON.stringify(json) : undefined,
        keepalive,
        signal: abort ? abort.signal : undefined,
      });
    } catch {
      const late = abort && abort.signal.aborted;
      throw new JellyfinError(
        late ? `Le serveur ne répond pas (${this.baseUrl})` : `Serveur injoignable (${this.baseUrl})`,
      );
    } finally {
      if (timer) clearTimeout(timer);
    }
    if (resp.status === 401 || resp.status === 403) throw new AuthError(`Accès refusé (${resp.status})`);
    if (resp.status === 404) throw new NotFoundError(`Introuvable (404) : ${path}`);
    if (!resp.ok) throw new JellyfinError(`Erreur serveur ${resp.status} sur ${path}`);
    const text = await resp.text();
    return text ? JSON.parse(text) : {};
  }

  requireUser() {
    if (!this.userId) throw new AuthError("Non connecté");
    return this.userId;
  }

  // -- system / auth ------------------------------------------------------------
  publicInfo() {
    return this.request("GET", "/System/Info/Public");
  }

  async authenticate(username, password) {
    const data = await this.request("POST", "/Users/AuthenticateByName", {
      json: { Username: username, Pw: password },
    });
    return this.signIn(data);
  }

  signIn(data) {
    const token = data.AccessToken;
    const userId = data.User && data.User.Id;
    if (!token || !userId) throw new JellyfinError("Réponse d'authentification inattendue");
    this.token = token;
    this.userId = userId;
    return { token, userId, userName: data.User.Name, image: data.User.PrimaryImageTag || null };
  }

  /** The account signed in: name, picture, rights. */
  me() {
    return this.request("GET", "/Users/Me");
  }

  /** Every account of the server (administrators only). */
  users() {
    return this.request("GET", "/Users");
  }

  /** Jellyfin's « Quick Connect »: a code shown here, approved on a device already signed in. */
  startCode() {
    return this.request("POST", "/QuickConnect/Initiate");
  }

  /** Has the code been approved? NotFoundError once it is too old. */
  async codeApproved(secret) {
    return (await this.request("GET", "/QuickConnect/Connect", { params: { secret } })).Authenticated === true;
  }

  async authenticateWithCode(secret) {
    return this.signIn(await this.request("POST", "/Users/AuthenticateWithQuickConnect", { json: { Secret: secret } }));
  }

  /** Lets the device showing `code` in, as `userId` (oneself; anybody for an administrator). */
  approveCode(code, userId) {
    return this.request("POST", "/QuickConnect/Authorize", { params: { code, userId } });
  }

  async logout() {
    try {
      await this.request("POST", "/Sessions/Logout");
    } finally {
      this.token = null;
    }
  }

  // -- browsing ---------------------------------------------------------------------
  async userViews() {
    return (await this.request("GET", "/UserViews", { params: { userId: this.requireUser() } })).Items || [];
  }

  items(o = {}) {
    return this.request("GET", "/Items", {
      params: {
        userId: this.requireUser(),
        parentId: o.parentId,
        recursive: o.recursive === undefined ? undefined : String(o.recursive),
        includeItemTypes: o.includeItemTypes,
        sortBy: o.sortBy,
        sortOrder: o.sortOrder,
        fields: o.fields,
        searchTerm: o.searchTerm,
        startIndex: o.startIndex,
        limit: o.limit,
        genres: o.genres ? o.genres.join("|") : undefined,
        filters: o.filters,
        imageTypes: o.imageTypes,
        personIds: o.personIds,
      },
    });
  }

  async similar(itemId, limit = 16) {
    const d = await this.request("GET", `/Items/${itemId}/Similar`, {
      params: { userId: this.requireUser(), limit },
    });
    return d.Items || [];
  }

  item(itemId) {
    return this.request("GET", `/Items/${itemId}`, { params: { userId: this.requireUser() } });
  }

  async resumeItems(limit = 24, fields) {
    const d = await this.request("GET", "/UserItems/Resume", {
      params: { userId: this.requireUser(), limit, mediaTypes: "Video", fields },
    });
    return d.Items || [];
  }

  async nextUp(limit = 24, seriesId) {
    const d = await this.request("GET", "/Shows/NextUp", {
      params: { userId: this.requireUser(), limit, seriesId },
    });
    return d.Items || [];
  }

  latest(parentId, limit = 24) {
    return this.request("GET", "/Items/Latest", { params: { userId: this.requireUser(), parentId, limit } });
  }

  async seasons(seriesId) {
    return (await this.request("GET", `/Shows/${seriesId}/Seasons`, { params: { userId: this.requireUser() } }))
      .Items || [];
  }

  async episodes(seriesId, seasonId) {
    const d = await this.request("GET", `/Shows/${seriesId}/Episodes`, {
      params: { userId: this.requireUser(), seasonId, fields: "Overview" },
    });
    return d.Items || [];
  }

  async mediaSegments(itemId) {
    return (await this.request("GET", `/MediaSegments/${itemId}`)).Items || [];
  }

  setPlayed(itemId, played) {
    return this.request(played ? "POST" : "DELETE", `/UserPlayedItems/${itemId}`, {
      params: { userId: this.requireUser() },
    });
  }

  setFavorite(itemId, favorite) {
    return this.request(favorite ? "POST" : "DELETE", `/UserFavoriteItems/${itemId}`, {
      params: { userId: this.requireUser() },
    });
  }

  /** Forgets the position: the title leaves « Reprendre la lecture », watched or not. */
  clearResume(itemId) {
    return this.request("POST", `/UserItems/${itemId}/UserData`, {
      params: { userId: this.requireUser() },
      json: { PlaybackPositionTicks: 0 },
    });
  }

  async genres(parentId) {
    const d = await this.request("GET", "/Genres", { params: { userId: this.requireUser(), parentId } });
    return (d.Items || []).map((g) => g.Name);
  }

  /** Address of a poster without any text on it (TMDB, found by the server), or null. */
  async cleanPoster(itemId) {
    const d = await this.request("GET", `/Items/${itemId}/RemoteImages`, {
      params: { type: "Primary", includeAllLanguages: "true", limit: 300 },
    });
    const clean = (d.Images || []).filter(
      (i) => !i.Language && /^https:\/\/image\.tmdb\.org\//.test(i.Url || "") && (i.Height || 0) > (i.Width || 0),
    );
    return clean.length ? clean[0].Url.replace("/original/", "/w780/") : null;
  }

  imageUrl(itemId, type = "Primary", { tag, maxHeight, maxWidth } = {}) {
    const url = this.url(`/Items/${itemId}/Images/${type}`, { quality: 90, tag, maxHeight, maxWidth });
    return this.imageBase ? this.imageBase + url.slice(this.baseUrl.length) : url;
  }

  userImageUrl(userId, tag) {
    const url = this.url("/UserImage", { userId, tag });
    return this.imageBase ? this.imageBase + url.slice(this.baseUrl.length) : url;
  }

  // -- tracks chosen by hand, kept per series ------------------------------------------
  // In the user's own space on the server (one per item and per app), so that every device
  // follows. Same format as jellyplayer/api.py.
  seriesPrefs(method, seriesId, json) {
    const params = { userId: this.requireUser(), client: CLIENT_NAME };
    return this.request(method, `/DisplayPreferences/${seriesId}`, { params, json, timeoutMs: 5000 });
  }

  /** {audio: track, subtitle: track or null}, with only what was chosen by hand. */
  async seriesTracks(seriesId) {
    return readTracks(await this.seriesPrefs("GET", seriesId));
  }

  async keepSeriesTracks(seriesId, changes) {
    const prefs = await this.seriesPrefs("GET", seriesId);
    const tracks = JSON.stringify({ ...readTracks(prefs), ...changes });
    await this.seriesPrefs("POST", seriesId, { ...prefs, CustomPrefs: { ...prefs.CustomPrefs, [TRACKS_KEY]: tracks } });
  }

  // -- playback -----------------------------------------------------------------------
  /** POST /Items/{id}/PlaybackInfo with this device's profile: the server says whether
   *  the original file plays as is, or gives an HLS url (container change, video copied). */
  playbackInfo(itemId, { profile, mediaSourceId, audioIndex, subtitleIndex, startTicks, directPlay = true, copyVideo = true } = {}) {
    return this.request("POST", `/Items/${itemId}/PlaybackInfo`, {
      params: { userId: this.requireUser() },
      json: {
        UserId: this.userId,
        DeviceProfile: profile,
        MaxStreamingBitrate: profile ? profile.MaxStreamingBitrate : undefined,
        MediaSourceId: mediaSourceId,
        AudioStreamIndex: audioIndex ?? undefined,
        SubtitleStreamIndex: subtitleIndex ?? undefined,
        StartTimeTicks: startTicks || undefined,
        AutoOpenLiveStream: true,
        EnableDirectPlay: directPlay,
        EnableDirectStream: true,
        EnableTranscoding: true,
        AllowVideoStreamCopy: copyVideo,
        AllowAudioStreamCopy: true,
      },
    });
  }

  /** Static stream of the original file. `ApiKey` because <video> sends no header. */
  streamUrl(itemId, mediaSourceId) {
    return this.url(`/Videos/${itemId}/stream`, { static: "true", mediaSourceId, ApiKey: this.token });
  }

  /** Absolute url from a server-relative one (TranscodingUrl, DeliveryUrl). */
  absolute(relative) {
    return relative.startsWith("http") ? relative : this.baseUrl + relative;
  }

  static playingBody(s) {
    return {
      ItemId: s.itemId,
      MediaSourceId: s.mediaSourceId,
      PlaySessionId: s.playSessionId,
      PlayMethod: s.playMethod || "DirectPlay",
      CanSeek: true,
      IsPaused: !!s.isPaused,
      PositionTicks: s.positionTicks || 0,
      AudioStreamIndex: s.audioIndex ?? undefined,
      SubtitleStreamIndex: s.subtitleIndex ?? -1,
    };
  }

  reportStart(s) {
    return this.request("POST", "/Sessions/Playing", { json: JellyfinClient.playingBody(s) });
  }

  reportProgress(s) {
    return this.request("POST", "/Sessions/Playing/Progress", { json: JellyfinClient.playingBody(s) });
  }

  reportStopped(s) {
    return this.request("POST", "/Sessions/Playing/Stopped", {
      keepalive: true, // still sent when the page is closing
      json: {
        ItemId: s.itemId,
        MediaSourceId: s.mediaSourceId,
        PlaySessionId: s.playSessionId,
        PositionTicks: s.positionTicks || 0,
      },
    });
  }
}
