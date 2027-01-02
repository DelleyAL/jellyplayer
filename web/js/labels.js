// Display helpers and automatic track choice: port of jellyplayer/ui/labels.py and
// jellyplayer/tracks.py (same rules, same French names). Pure functions, tested with
// `node --test web/tests/*.test.js`.

import { ticksToSeconds } from "./api.js";

export const PLAYABLE_TYPES = new Set(["Movie", "Episode", "Video", "MusicVideo"]);
export const PERSON_TYPES = new Set(["Actor", "GuestStar", "Director", "Writer", "Producer", "Composer", "Person"]);

const LANGS = [
  ["Français", ["fre", "fra", "fr"]], ["Anglais", ["eng", "en"]], ["Allemand", ["ger", "deu", "de"]],
  ["Italien", ["ita", "it"]], ["Espagnol", ["spa", "es"]], ["Portugais", ["por", "pt"]],
  ["Néerlandais", ["dut", "nld", "nl"]], ["Japonais", ["jpn", "ja"]], ["Coréen", ["kor", "ko"]],
  ["Chinois", ["chi", "zho", "zh"]], ["Cantonais", ["yue"]], ["Russe", ["rus", "ru"]],
  ["Ukrainien", ["ukr", "uk"]], ["Polonais", ["pol", "pl"]], ["Tchèque", ["cze", "ces", "cs"]],
  ["Slovaque", ["slo", "slk", "sk"]], ["Hongrois", ["hun", "hu"]], ["Roumain", ["rum", "ron", "ro"]],
  ["Bulgare", ["bul", "bg"]], ["Grec", ["gre", "ell", "el"]], ["Turc", ["tur", "tr"]],
  ["Arabe", ["ara", "ar"]], ["Hébreu", ["heb", "he"]], ["Persan", ["per", "fas", "fa"]],
  ["Hindi", ["hin", "hi"]], ["Tamoul", ["tam", "ta"]], ["Télougou", ["tel", "te"]],
  ["Thaï", ["tha", "th"]], ["Vietnamien", ["vie", "vi"]], ["Indonésien", ["ind", "id"]],
  ["Malais", ["may", "msa", "ms"]], ["Filipino", ["fil", "tgl", "tl"]], ["Danois", ["dan", "da"]],
  ["Suédois", ["swe", "sv"]], ["Norvégien", ["nor", "nob", "nno", "no", "nb", "nn"]],
  ["Finnois", ["fin", "fi"]], ["Islandais", ["ice", "isl", "is"]], ["Estonien", ["est", "et"]],
  ["Letton", ["lav", "lv"]], ["Lituanien", ["lit", "lt"]], ["Croate", ["hrv", "hr"]],
  ["Serbe", ["srp", "sr"]], ["Slovène", ["slv", "sl"]], ["Bosniaque", ["bos", "bs"]],
  ["Macédonien", ["mac", "mkd", "mk"]], ["Albanais", ["alb", "sqi", "sq"]], ["Catalan", ["cat", "ca"]],
  ["Basque", ["baq", "eus", "eu"]], ["Galicien", ["glg", "gl"]], ["Latin", ["lat", "la"]],
];
const LANGUAGES = Object.fromEntries(LANGS.flatMap(([name, codes]) => codes.map((c) => [c, name])));
const UNKNOWN_LANGS = new Set(["", "und", "unk", "mis", "mul", "zxx", "none"]);

const pad = (n) => String(n).padStart(2, "0");

export function fmtTime(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  return `${Math.floor(s / 3600)}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
}

export function fmtRuntime(ticks) {
  const minutes = Math.round(ticksToSeconds(ticks) / 60);
  if (minutes <= 0) return "";
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h && m) return `${h} h ${pad(m)} min`;
  return h ? `${h} h` : `${m} min`;
}

export function episodeCode(item) {
  const season = item.ParentIndexNumber;
  const ep = item.IndexNumber;
  if (season == null && ep == null) return "";
  if (season == null) return `E${pad(ep)}`;
  return `S${pad(season)}E${pad(ep || 0)}`;
}

export function seriesYears(item) {
  const start = item.ProductionYear;
  if (!start) return "";
  const end = (item.EndDate || "").slice(0, 4);
  if (item.Status === "Continuing") return `Depuis ${start}`;
  if (end && end !== String(start)) return `${start}–${end}`;
  return String(start);
}

export function cardTitle(item, context = "default") {
  if (PERSON_TYPES.has(item.Type)) return item.Name || "";
  if (item.Type === "Episode") {
    if (context === "season") return item.IndexNumber != null ? `${item.IndexNumber}. ${item.Name || ""}` : item.Name || "";
    return item.SeriesName || item.Name || "";
  }
  return item.Name || "";
}

export function cardSubtitle(item, context = "default") {
  const kind = item.Type;
  if (PERSON_TYPES.has(kind)) return item.Role || "";
  if (kind === "Episode") {
    if (context === "season") return fmtRuntime(item.RunTimeTicks);
    const code = episodeCode(item);
    return code ? `${code} · ${item.Name || ""}` : item.Name || "";
  }
  if (kind === "Series") return seriesYears(item);
  if (kind === "Season") return item.SeriesName || "";
  return item.ProductionYear ? String(item.ProductionYear) : "";
}

export function progress(item) {
  const ud = item.UserData || {};
  if (ud.Played) return 0;
  if (ud.PlayedPercentage) return Math.max(0, Math.min(ud.PlayedPercentage / 100, 0.999));
  const pos = ud.PlaybackPositionTicks || 0;
  const total = item.RunTimeTicks || 0;
  return pos > 0 && total > 0 ? Math.max(0, Math.min(pos / total, 0.999)) : 0;
}

export const isPlayed = (item) => !!(item.UserData || {}).Played;
export const unplayedCount = (item) => (item.UserData || {}).UnplayedItemCount || 0;
export const resumeSeconds = (item) => ticksToSeconds((item.UserData || {}).PlaybackPositionTicks);

export const isFavorite = (item) => !!(item.UserData || {}).IsFavorite;

/** Short clock for the cards: 05:27, or 1:02:05 past one hour. */
export function fmtClock(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(s / 3600);
  const rest = `${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
  return h ? `${h}:${rest}` : rest;
}

/** « 05:27 / 23:49 » on a title already started, else "". */
export function clockLabel(item) {
  const at = resumeSeconds(item);
  return at > 0 && item.RunTimeTicks ? `${fmtClock(at)} / ${fmtClock(ticksToSeconds(item.RunTimeTicks))}` : "";
}

/** « 7.6 » shown in the corner of a poster, "" when the server has no rating. */
export const ratingBadge = (item) => (item.CommunityRating ? Number(item.CommunityRating).toFixed(1) : "");

/** « Fin à 22:45 » when started now from `fromSeconds`. */
export function endsAt(item, fromSeconds = 0, now = new Date()) {
  const left = ticksToSeconds(item.RunTimeTicks) - fromSeconds;
  if (!item.RunTimeTicks || left <= 0) return "";
  const end = new Date(now.getTime() + left * 1000);
  return `Fin à ${pad(end.getHours())}:${pad(end.getMinutes())}`;
}

/** What the file holds, in a few words: 4K, HDR, HEVC, Atmos, 5.1… */
export function techChips(source) {
  const streams = (source && source.MediaStreams) || [];
  const v = streams.find((s) => s.Type === "Video");
  const out = [];
  if (v) {
    const w = v.Width || 0;
    const hgt = v.Height || 0;
    if (w >= 3200 || hgt >= 2000) out.push("4K");
    else if (w >= 1800 || hgt >= 1000) out.push("1080p");
    else if (w >= 1200 || hgt >= 700) out.push("720p");
    const range = String(v.VideoRangeType || v.VideoRange || "");
    if (/^DOVI/i.test(range)) out.push("Dolby Vision");
    else if (/HDR10Plus/i.test(range)) out.push("HDR10+");
    else if (/HDR|HLG/i.test(range)) out.push("HDR");
    const codec = { hevc: "HEVC", h264: "H.264", av1: "AV1", vp9: "VP9" }[(v.Codec || "").toLowerCase()];
    if (codec) out.push(codec + (v.BitDepth === 10 ? " 10 bits" : ""));
  }
  const audio = streams.filter((s) => s.Type === "Audio");
  if (audio.some((s) => /atmos/i.test(`${s.Profile || ""} ${s.DisplayTitle || ""}`))) out.push("Atmos");
  const most = Math.max(0, ...audio.map((s) => s.Channels || 0));
  if (most >= 8) out.push("7.1");
  else if (most >= 6) out.push("5.1");
  return out;
}

const B83 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz#$%*+,-.:;=?@[]^_{|}~";

/** Average colour [r, g, b] of a picture, read in its BlurHash. */
export function blurhashColor(hash) {
  if (!hash || hash.length < 6) return null;
  let v = 0;
  for (const c of hash.slice(2, 6)) {
    const d = B83.indexOf(c);
    if (d < 0) return null;
    v = v * 83 + d;
  }
  return [(v >> 16) & 255, (v >> 8) & 255, v & 255];
}

/** Page background from a picture's colour: same hue, softened and always dark enough
 *  for white text. */
export function tintColor(rgb) {
  if (!rgb) return "";
  const grey = (rgb[0] + rgb[1] + rgb[2]) / 3;
  const soft = rgb.map((c) => grey + (c - grey) * 0.55);
  const peak = Math.max(...soft, 1);
  const target = Math.min(64, Math.max(44, peak * 0.5));
  return `rgb(${soft.map((c) => Math.round((c * target) / peak)).join(", ")})`;
}

/** Tint of an item, from its backdrop or its poster. */
export function itemTint(item) {
  const all = item.ImageBlurHashes || {};
  for (const type of ["Backdrop", "Primary", "Thumb"]) {
    const rgb = blurhashColor(Object.values(all[type] || {})[0]);
    if (rgb) return tintColor(rgb);
  }
  return "";
}

/** The rows of the home page, in their default order. */
export const HOME_ROWS = [
  ["resume", "Reprendre la lecture"],
  ["nextup", "À suivre"],
  ["media", "Mes médias"],
  ["favorites", "Ma liste"],
  ["requests", "Demandes récentes"], // only with Seerr
  ["latest", "Ajouts récents (films, séries)"],
  ["because", "Parce que vous avez regardé…"],
  ["genres", "Genres au hasard"],
];

/** Saved order and choices [{id, on}], completed with the rows added since: each one after the
 *  row it follows by default. */
export function homeRows(saved) {
  const known = new Map(HOME_ROWS);
  const rows = (Array.isArray(saved) ? saved : [])
    .filter((r) => r && known.has(r.id))
    .filter((r, i, all) => all.findIndex((x) => x.id === r.id) === i)
    .map((r) => ({ id: r.id, on: r.on !== false }));
  HOME_ROWS.forEach(([id], i) => {
    if (rows.some((r) => r.id === id)) return;
    const before = i ? rows.findIndex((r) => r.id === HOME_ROWS[i - 1][0]) : -1;
    rows.splice(before + 1, 0, { id, on: true });
  });
  return rows.map((r) => ({ ...r, label: known.get(r.id) }));
}

export function remainingLabel(item) {
  const pos = (item.UserData || {}).PlaybackPositionTicks || 0;
  const total = item.RunTimeTicks || 0;
  if (pos <= 0 || total <= pos) return "";
  const left = fmtRuntime(total - pos);
  return left ? `Reste ${left}` : "";
}

export function ratings(item) {
  const out = [];
  if (item.CommunityRating) out.push(`★ ${Number(item.CommunityRating).toFixed(1)}`);
  if (item.CriticRating != null) out.push(`🍅 ${Math.round(item.CriticRating)} %`);
  return out;
}

export const tagline = (item) => (item.Taglines || []).find((t) => t) || "";

export function peopleLine(item, kinds, limit = 3) {
  const names = (item.People || []).filter((p) => kinds.includes(p.Type) && p.Name).map((p) => p.Name);
  return [...new Set(names.slice(0, limit))].join(", ");
}

export const cast = (item, limit = 20) =>
  (item.People || []).filter((p) => p.Type === "Actor" || p.Type === "GuestStar").slice(0, limit);

export function trailers(item) {
  const seen = new Set();
  const out = [];
  for (const t of item.RemoteTrailers || []) {
    if (!t.Url || seen.has(t.Url)) continue;
    seen.add(t.Url);
    out.push({ name: t.Name || "Bande-annonce", url: t.Url });
  }
  const french = (e) => (/(vf|français|french)/i.test(e.name) ? 0 : 1);
  return out.sort((a, b) => french(a) - french(b));
}

export function metaLine(item) {
  const parts = [];
  if (item.Type === "Series") {
    const y = seriesYears(item);
    if (y) parts.push(y);
  } else if (item.ProductionYear) parts.push(String(item.ProductionYear));
  const rt = fmtRuntime(item.RunTimeTicks);
  if (rt && item.Type !== "Series") parts.push(rt);
  parts.push(...ratings(item));
  if (item.OfficialRating) parts.push(String(item.OfficialRating));
  return parts.join(" · ");
}

export function languageName(code) {
  if (!code || UNKNOWN_LANGS.has(code.toLowerCase())) return "";
  return LANGUAGES[code.toLowerCase()] || code;
}

// -- audio and subtitle track names ----------------------------------------------------

const REGIONS = [
  [["canad", "québ", "queb", "vfq", "fr-ca", "(ca)"], "Canada"],
  [["belg"], "Belgique"],
  [["suisse", "swiss"], "Suisse"],
  [["vff", "vf2", "france", "fr-fr", "parisian", "européen", "european french"], "France"],
  [["brazil", "brésil", "bresil", "pt-br"], "Brésil"],
  [["portugal", "european portuguese", "pt-pt"], "Portugal"],
  [["latin", "latam", "latino", "es-419", "mexic"], "Amérique latine"],
  [["castilian", "castellano", "spain", "españa", "es-es"], "Espagne"],
  [["simplified", "simplifié", "zh-hans", "chs"], "simplifié"],
  [["traditional", "traditionnel", "zh-hant", "cht"], "traditionnel"],
  [["cantonese"], "cantonais"],
  [["hong kong"], "Hong Kong"],
  [["taiwan"], "Taïwan"],
  [["united states", "american", "en-us"], "États-Unis"],
  [["united kingdom", "british", "en-gb"], "Royaume-Uni"],
];
const FORCED_WORDS = ["forced", "forcé", "force", "signs", "songs", "panneaux", "edits"];
const SDH_WORDS = ["sdh", "hearing", "malentendant", "cc", "hi)", "[hi]", "(hi"];
const COMMENTARY_WORDS = ["comment"];
const IMAGE_CODECS = new Set(["pgssub", "hdmv_pgs_subtitle", "pgs", "dvdsub", "dvd_subtitle", "vobsub"]);

const title = (s) => (s.Title || "").toLowerCase();

function has(text, words) {
  for (const w of words) {
    if (w === "cc") {
      if (text.replace(/[[\]()]/g, " ").split(/\s+/).includes(w)) return true;
    } else if (text.includes(w)) return true;
  }
  return false;
}

function trackRegion(s) {
  const t = title(s);
  for (const [words, region] of REGIONS) if (has(t, words)) return region;
  return "";
}

export const isSdhTrack = (s) => !!s.IsHearingImpaired || has(title(s), SDH_WORDS);
export const isImageSubtitle = (s) => IMAGE_CODECS.has((s.Codec || "").toLowerCase());
const language = (s) => languageName(s.Language);
const langKey = (s) => language(s) || "?";

function channels(s) {
  const layout = (s.ChannelLayout || "").toLowerCase();
  const ch = s.Channels || 0;
  if (layout.startsWith("7.1") || ch === 8) return "7.1";
  if (layout.startsWith("5.1") || ch === 6) return "5.1";
  if (layout === "stereo" || layout === "2.0" || ch === 2) return "Stéréo";
  if (layout === "mono" || ch === 1) return "Mono";
  return "";
}

function audioFormat(s) {
  const codec = (s.Codec || "").toLowerCase();
  const profile = (s.Profile || "").toLowerCase();
  if (profile.includes("atmos")) return "Atmos";
  if (codec === "truehd") return "TrueHD";
  if (codec === "dts") return profile.split(/\s+/).includes("ma") || profile.includes("hd") ? "DTS-HD" : "DTS";
  return "";
}

function baseLabel(s, showRegion) {
  let name = language(s) || (s.Type === "Audio" ? "Langue inconnue" : "Inconnu");
  const region = showRegion ? trackRegion(s) : "";
  if (region) name = `${name} (${region})`;
  const bits = [];
  if (s.Type === "Audio") {
    if (has(title(s), COMMENTARY_WORDS)) bits.push("commentaire");
    const fmt = [channels(s), audioFormat(s)].filter(Boolean).join(" ");
    if (fmt) bits.push(fmt);
  } else {
    if (has(title(s), COMMENTARY_WORDS)) bits.push("commentaire");
    else if (isForced(s)) bits.push("forcé");
    if (isSdhTrack(s)) bits.push("SDH");
  }
  return [name, ...bits].join(" — ");
}

function labelsOf(streams) {
  const regions = {};
  for (const s of streams) {
    (regions[langKey(s)] ||= new Set()).add(trackRegion(s));
  }
  const labels = {};
  for (const s of streams) {
    const k = langKey(s);
    labels[s.Index] = baseLabel(s, regions[k].size > 1);
  }
  const byLabel = {};
  for (const s of streams) (byLabel[labels[s.Index]] ||= []).push(s);
  for (const [label, group] of Object.entries(byLabel)) {
    if (group.length < 2) continue;
    group.forEach((s, n) => (labels[s.Index] = `${label} (${n + 1})`));
  }
  return labels;
}

const streamsOf = (source, kind) => (source.MediaStreams || []).filter((s) => s.Type === kind);

function mainLanguages(source) {
  const langs = new Set(["Français", "Anglais"]);
  for (const s of streamsOf(source, "Audio")) if (language(s)) langs.add(language(s));
  return langs;
}

function sortKey(s, main) {
  const lang = language(s);
  let rank = lang === "Français" ? 0 : lang === "Anglais" ? 1 : main.has(lang) ? 2 : 3;
  if (!lang) rank = 4;
  return [rank, lang, s.Index || 0];
}

function cmp(a, b) {
  for (let i = 0; i < a.length; i++) {
    if (a[i] < b[i]) return -1;
    if (a[i] > b[i]) return 1;
  }
  return 0;
}

/** [{label, index}] of the audio tracks: French, English, then the others. */
export function audioOptions(source) {
  const streams = streamsOf(source, "Audio");
  const labels = labelsOf(streams);
  const main = mainLanguages(source);
  streams.sort((a, b) => cmp(sortKey(a, main), sortKey(b, main)));
  return streams.map((s) => ({ label: labels[s.Index], index: s.Index }));
}

/** [{label, index, secondary, image}], the subtitle menu, one line per language (its best
 *  track). « Aucun » first: its index is the track of the parts in another language, if any (`offSubtitle`). Then French, English, the audio languages, then the others
 *  (secondary when there are more than 3 of them). `images` false: « Aucun » never shows an image
 *  track (a browser cannot). */
export function subtitleOptions(source, images = true) {
  const groups = new Map();
  for (const s of streamsOf(source, "Subtitle")) {
    // Without a language they stay apart: nothing tells what they are.
    const key = language(s) || `#${s.Index}`;
    groups.set(key, [...(groups.get(key) || []), s]);
  }
  const all = source.MediaStreams || [];
  const off = offSubtitle(all);
  const streams = [...groups.values()].map(bestSubtitle).filter((s) => s.Index !== off);
  const labels = labelsOf(streams);
  const main = mainLanguages(source);
  streams.sort((a, b) => cmp(sortKey(a, main), sortKey(b, main)));
  const hide = streams.filter((s) => !main.has(language(s))).length > 3;
  return [
    { label: "Aucun", index: images ? off : offSubtitle(textOnly(all)), secondary: false, image: false },
    ...streams.map((s) => ({
      label: labels[s.Index],
      index: s.Index,
      secondary: hide && !main.has(language(s)),
      image: isImageSubtitle(s),
    })),
  ];
}

const SKIP_LABELS = { Intro: "Passer le générique", Recap: "Passer le récap", Outro: "Passer le générique de fin" };
/** More than this after the end credits: there is a scene to see. */
const SCENE_AFTER_CREDITS_S = 30;
/** An opening starting this early is « at the very beginning » (as in jellyplayer/segments.py). */
const INTRO_AT_START_S = 30;

/** Buttons shown over the video, from the server's segments: skip the opening or the recap;
 *  during the end credits, go to the next episode, unless a scene follows them.
 *  `skipIntro` (the episode follows another one): an opening at the very beginning is `auto`,
 *  the player skips it by itself, once. */
export function skipButtons(segments, durationSeconds, hasNext, skipIntro = false) {
  return (segments || [])
    .filter((s) => SKIP_LABELS[s.Type])
    .map((s) => {
      const start = ticksToSeconds(s.StartTicks);
      const end = ticksToSeconds(s.EndTicks);
      const next = !!hasNext && s.Type === "Outro" && durationSeconds > 0 && durationSeconds - end <= SCENE_AFTER_CREDITS_S;
      const auto = skipIntro && s.Type === "Intro" && start <= INTRO_AT_START_S;
      return { label: next ? "Épisode suivant" : SKIP_LABELS[s.Type], start, end: next ? Math.max(end, durationSeconds) : end, next, auto };
    });
}

/** Preview pictures made by the server (« trickplay ») for the TV player: the size closest to
 *  320 px, or null when there are none. */
export function previewPictures(item, mediaSourceId) {
  const [best] = Object.entries(item?.Trickplay?.[mediaSourceId] || {}).sort(
    ([a], [b]) => Math.abs(a - 320) - Math.abs(b - 320),
  );
  if (!best) return null;
  const [size, t] = best;
  return {
    size: Number(size), width: t.Width, height: t.Height, columns: t.TileWidth, rows: t.TileHeight,
    count: t.ThumbnailCount, interval: t.Interval,
  };
}

export function playbackTitle(item) {
  if (item.Type === "Episode") {
    return [item.SeriesName || "", episodeCode(item), item.Name || ""].filter(Boolean).join(" — ");
  }
  return item.Name || "";
}

export function nextEpisode(episodes, currentId) {
  const pos = episodes.findIndex((e) => e.Id === currentId);
  if (pos < 0) return null;
  const inSpecials = episodes[pos].ParentIndexNumber === 0;
  for (const ep of episodes.slice(pos + 1)) if (inSpecials || ep.ParentIndexNumber !== 0) return ep;
  return null;
}

// -- automatic choice (preference VF / VO), same rules as jellyplayer/tracks.py ---------

const FRENCH = new Set(["fre", "fra", "fr", "french", "français", "francais"]);
const ENGLISH = new Set(["eng", "en", "english"]);
const ASIAN_ORIGINALS = new Set(["jpn", "ja", "kor", "ko", "zho", "chi", "zh", "cmn", "yue"]);

const lang = (s) => (s.Language || "").trim().toLowerCase();
const byType = (streams, t) => streams.filter((s) => s.Type === t).sort((a, b) => (a.Index || 0) - (b.Index || 0));
const first = (c) => c.find((s) => s.IsDefault) || c[0] || null;
const isCommentary = (s) => (s.Title || "").toLowerCase().includes("comment");

export function chooseAudio(streams, pref) {
  const audio = byType(streams, "Audio");
  if (!audio.length) return null;
  const original = audio.filter((s) => s.IsOriginal);
  const main = audio.filter((s) => !isCommentary(s));
  let order;
  if (pref === "vf") {
    order = [main.filter((s) => FRENCH.has(lang(s))), main.filter((s) => ENGLISH.has(lang(s))), original];
  } else {
    order = [
      original,
      main.filter((s) => ASIAN_ORIGINALS.has(lang(s))),
      main.filter((s) => ENGLISH.has(lang(s))),
      main.filter((s) => !FRENCH.has(lang(s))),
    ];
  }
  for (const c of [...order, main, audio]) {
    const chosen = first(c);
    if (chosen) return chosen.Index;
  }
  return null;
}

/** Index of the audio in the language of `like`, a track chosen in another episode: the one
 *  with the same title (« VFQ ») if there is one, never another commentary. null when this
 *  file does not have that language. */
export function sameLanguageAudio(streams, like) {
  const wanted = like ? lang(like) : "";
  if (!wanted) return null;
  const known = [FRENCH, ENGLISH].find((names) => names.has(wanted)) || new Set([wanted]);
  const same = byType(streams, "Audio").filter((s) => known.has(lang(s)));
  const chosen = first(same.filter((s) => (s.Title || "") === (like.Title || ""))) || first(same.filter((s) => !isCommentary(s)));
  return chosen ? chosen.Index : null;
}

const isForced = (s) => !!s.IsForced || FORCED_WORDS.some((w) => (s.Title || "").toLowerCase().includes(w));
export const textOnly = (streams) => streams.filter((s) => !isImageSubtitle(s));
const frenchSubtitles = (streams) => byType(streams, "Subtitle").filter((s) => FRENCH.has(lang(s)) && !isCommentary(s));

/** The one to offer among the subtitles of one language: a full track before a forced one, text
 *  before image, hearing-impaired then commentary last. */
function bestSubtitle(subtitles) {
  const rank = (s) => [isCommentary(s), isForced(s), isImageSubtitle(s), !!s.IsHearingImpaired, !s.IsDefault, s.Index || 0];
  return [...subtitles].sort((a, b) => cmp(rank(a), rank(b)))[0] || null;
}

function frenchAudio(streams, audioIndex) {
  const audio = streams.find((s) => s.Index === audioIndex);
  return !audio || FRENCH.has(lang(audio));
}

/** Index of what « Aucun » shows, whatever the audio: the French forced subtitles, that is only the
 *  parts in another language than the film's, in the language of the app; or null. */
export function offSubtitle(streams) {
  return bestSubtitle(frenchSubtitles(streams).filter(isForced))?.Index ?? null;
}

/** Index of the automatic subtitles: with French audio, as « Aucun »; else full French ones, or the
 *  forced ones. Never those of a commentary. */
export function chooseSubtitle(streams, audioIndex) {
  if (frenchAudio(streams, audioIndex)) return offSubtitle(streams);
  return bestSubtitle(frenchSubtitles(streams))?.Index ?? null;
}

/** Index of the subtitles in the language of `like`, chosen in another episode. null when this
 *  file has none. */
export function sameSubtitle(streams, like) {
  const known = [FRENCH, ENGLISH].find((names) => names.has(lang(like))) || new Set([lang(like)]);
  return bestSubtitle(byType(streams, "Subtitle").filter((s) => known.has(lang(s))))?.Index ?? null;
}

/** The track `index` as it is kept for the series; null for no subtitles. */
export function memo(streams, index) {
  const s = streams.find((x) => x.Index === index);
  if (!s) return null;
  return Object.fromEntries(["Language", "Title", "IsForced", "IsHearingImpaired"].filter((k) => s[k]).map((k) => [k, s[k]]));
}

/** The same for subtitles: null also for what « Aucun » shows. */
export function subtitleMemo(streams, index) {
  return index === offSubtitle(streams) ? null : memo(streams, index);
}

/** Index of the subtitles to show with this audio; see `chooseStreams`. */
export function subtitleFor(streams, audioIndex, subtitles = "auto", kept = null) {
  const off = offSubtitle(streams);
  const like = kept?.subtitle;
  // Forced French: how « Aucun » was kept by older versions.
  if (like === null || (like && off !== null && isForced(like) && FRENCH.has(lang(like)))) return off;
  const same = like ? sameSubtitle(streams, like) : null;
  if (same !== null) return same;
  return subtitles === "none" ? off : chooseSubtitle(streams, audioIndex);
}

/** [audio, subtitle] indexes. `subtitles` "none": « Aucun » by default, which still shows the
 *  parts in another language (`offSubtitle`). `kept`: tracks chosen by hand for this series, see `memo`
 *  ({audio, subtitle}, either may be missing). They come before the preference; `subtitle: null`
 *  means « Aucun ». */
export function chooseStreams(streams, pref, subtitles = "auto", kept = null) {
  const audio = sameLanguageAudio(streams, kept?.audio) ?? chooseAudio(streams, pref);
  return [audio, subtitleFor(streams, audio, subtitles, kept)];
}
