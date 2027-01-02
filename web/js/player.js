// Playback page: HTML5 <video> (Safari plays HLS natively), reporting to Jellyfin,
// resume, audio / subtitle menus, « Passer le générique », next episode.
// On the TV app (window.JellyNative), playback is handed to the native player instead,
// which reads the original file (Direct Play) like the PC app.

import { secondsToTicks, ticksToSeconds } from "./api.js";
import {
  audioOptions,
  chooseStreams,
  episodeCode,
  isImageSubtitle,
  isPlayed,
  memo,
  metaLine,
  nextEpisode,
  offSubtitle,
  playbackTitle,
  previewPictures,
  resumeSeconds,
  skipButtons,
  subtitleFor,
  subtitleMemo,
  subtitleOptions,
  textOnly,
} from "./labels.js";
import { buildProfile, CONVERT, DIRECT, nextMode, playedAudioIndex, playMethod, probeCodecs, SAFE_CODECS } from "./profile.js";
import { choose, h, setTitle, toast } from "./ui.js";

const PROGRESS_EVERY_MS = 10_000;
const NEXT_COUNTDOWN_S = 10;

/** The browser refuses the stream: another mode may work. */
class UnreadableError extends Error {}

/** A connection lost is no reason to make the server convert the video. */
const unreadable = (video) => video.error?.code !== 2; // MEDIA_ERR_NETWORK

export const native = () => globalThis.JellyNative || null;

/** iPhone / iPad (iPadOS presents itself as a Mac, but with touch). */
export function isIOS() {
  const nav = globalThis.navigator || {};
  const ua = nav.userAgent || "";
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && (nav.maxTouchPoints || 0) > 1);
}

const isIPhone = () => /iPhone|iPod/.test((globalThis.navigator || {}).userAgent || "");
const isIPad = () => isIOS() && !isIPhone();

/** Seconds an iPad must have played before it is given the subtitles: see giveSubtitles. */
const SUBTITLES_AFTER_S = 1;

const SPEEDS = [0.75, 1, 1.25, 1.5, 1.75, 2];
const speedLabel = (x) => (x === 1 ? "Normale" : `${String(x).replace(".", ",")}×`);
const SLEEP_END = -1;
const SLEEP_CHOICES = [0, SLEEP_END, 15, 30, 45, 60, 90];
const sleepLabel = (x) => (x === 0 ? "Désactivé" : x === SLEEP_END ? "À la fin" : `${x} min`);

// Outside of playItem: a timer started during an episode goes on during the next one.
let sleepAt = 0; // minutes chosen, SLEEP_END for the end of the title
let sleepDeadline = 0;

/** Plays `item` (Movie / Episode). `opts`: {startSeconds, audioIndex, subtitleIndex,
 *  mediaSourceId, skipIntro, picked, kept}; picked: what was changed by hand on the title's page
 *  (["audio", "subtitle"]); kept: see seriesTracks, asked to the server when absent.
 *  `app`: {client, prefs, back(), playNext(id, next, opts)}. */
export async function playItem(app, item, opts = {}) {
  const { client, prefs } = app;
  if (native()) return playNative(app, item, opts);

  const page = document.querySelector("#page");
  // iPhone / iPad: the video plays in the page with the system controls, under our bar
  // (never under it), and the « Lecture » tap opens the system full-screen player.
  const ios = isIOS() || document.body.classList.contains("ios"); // ?ios=1: same layout elsewhere
  const video = h("video", { controls: true, autoplay: true, preload: "auto" });
  video.playsInline = true;
  video.setAttribute("webkit-playsinline", "");
  const ownProfile = buildProfile(probeCodecs(video));
  setTitle(playbackTitle(item));

  let session = null; // {itemId, mediaSourceId, playSessionId, playMethod, audioIndex, subtitleIndex}
  let source = null;
  let mode = DIRECT; // what worked is kept when the stream is opened again (other track)
  let startAt = null; // where the stream being opened will start; null once it is open
  let pictureBy = null; // no picture at this position: the browser plays the sound alone
  let subtitles = []; // the <track> of the stream open
  let heldFor = null; // iPad: seconds still to play before the video is given them; null: done
  let lastTime = 0;
  let timer = null;
  let stopped = false;
  let segments = [];
  let nextUp = null; // the episode after this one
  let tracks = null; // tracks chosen by hand for this series (seriesChoice)

  const title = h("div.player-title", playbackTitle(item));
  const skipBtn = h("button.skip.hidden", { on: { click: () => skip() } });
  const audioBtn = h("button.pill", { on: { click: () => pickAudio() } }, "Audio");
  const subBtn = h("button.pill", { on: { click: () => pickSubtitle() } }, "Sous-titres");
  const backBtn = h("button.pill", { on: { click: () => app.back() } }, "‹ Retour");
  const moreBtn = h("button.pill", { title: "Vitesse, minuteur", "aria-label": "Vitesse, minuteur", on: { click: () => pickMore() } }, "•••");
  const status = h("div.player-status");
  // iPhone / iPad: the system full-screen player (AirPlay, picture in picture).
  const fullBtn = h("button.pill", { title: "Plein écran", "aria-label": "Plein écran", on: { click: () => enterFull() } }, "⛶");
  const bar = h("div.player-bar", backBtn, title, h("span.grow"), audioBtn, subBtn, moreBtn, isIOS() ? fullBtn : null);
  const tapToPlay = h(
    "button.tap-play.hidden",
    {
      on: {
        click: () => {
          tapToPlay.classList.add("hidden");
          if (stopped) return;
          video.play().catch(() => {});
          if (isIPhone()) enterFull();
        },
      },
    },
    "▶ Lecture",
  );
  // Once the film plays (or the system player opens), the big button has no use left:
  // it stayed over the video after closing the iPhone's player.
  for (const ev of ["playing", "webkitbeginfullscreen"]) {
    video.addEventListener(ev, () => tapToPlay.classList.add("hidden"));
  }
  function enterFull() {
    try {
      if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
      else video.requestFullscreen?.();
    } catch {
      /* stays in the page */
    }
  }
  const pickLabel = () => h("span.pick-value", "—");
  const audioValue = pickLabel();
  const subValue = pickLabel();
  const speedValue = h("span.pick-value", "Normale");
  const sleepValue = h("span.pick-value", "Désactivé");
  const info = h(
    "div.player-info",
    item.Type === "Episode" && item.SeriesName ? h("div.player-series", item.SeriesName) : null,
    h("h1.player-name", item.Type === "Episode" ? `${episodeCode(item)} · ${item.Name}` : item.Name),
    h("div.meta", metaLine(item)),
    h("button.primary.play", { on: { click: () => enterFull() } }, "⛶ Plein écran"),
    h(
      "div.track-picks",
      h("button.pick", { on: { click: () => pickAudio() } }, h("small", "Audio"), audioValue),
      h("button.pick", { on: { click: () => pickSubtitle() } }, h("small", "Sous-titres"), subValue),
      h("button.pick", { on: { click: () => pickSpeed() } }, h("small", "Vitesse"), speedValue),
      h("button.pick", { on: { click: () => pickSleep() } }, h("small", "Minuteur"), sleepValue),
    ),
    item.Overview ? h("p.overview", item.Overview) : null,
  );
  function showPicks() {
    if (!source || !session) return;
    const a = audioOptions(source).find((o) => o.index === session.audioIndex);
    const t = subtitleLines(source).find((o) => o.index === session.subtitleIndex);
    audioValue.textContent = a ? a.label : "—";
    subValue.textContent = t ? t.label : "Aucun";
  }
  const root = h("div.player", { class: ios ? "ios-player" : undefined, "data-own-keys": true }, video, bar, skipBtn, tapToPlay, status, ios ? info : null);
  page.replaceChildren(root);
  document.body.classList.add("playing");
  // Known to the app before anything is awaited: « Retour » while the server is still
  // answering stops this playback instead of letting it start later behind the page.
  app.stopPlayback = stop;

  const position = () => startAt ?? (video.currentTime || 0);
  const body = () => ({ ...session, positionTicks: secondsToTicks(position()), isPaused: video.paused });
  const report = (fn) => session && fn(body()).catch(() => {});

  /** Opens the stream, in the next mode as long as the browser refuses it. */
  async function load(wanted) {
    for (;;) {
      try {
        return await open(wanted);
      } catch (e) {
        const next = e instanceof UnreadableError && !stopped && nextMode(mode, source);
        if (!next) throw e;
        mode = next;
        await report((b) => client.reportStopped(b)); // the server gives up the stream refused
        if (stopped) return;
      }
    }
  }

  async function open({ startSeconds, audioIndex, subtitleIndex, mediaSourceId }) {
    status.textContent = "Chargement…";
    startAt = startSeconds;
    pictureBy = null;
    const profile = mode === CONVERT ? buildProfile(SAFE_CODECS) : ownProfile;
    const ask = (directPlay) =>
      client.playbackInfo(item.Id, {
        profile,
        mediaSourceId,
        audioIndex,
        subtitleIndex: subtitleIndex ?? -1,
        startTicks: secondsToTicks(startSeconds),
        directPlay,
        copyVideo: mode !== CONVERT,
      });
    const pick = (i) => (i.MediaSources || []).find((s) => !mediaSourceId || s.Id === mediaSourceId) || i.MediaSources?.[0];
    let info = await ask(mode === DIRECT);
    if (stopped) return;
    source = pick(info);
    // A <video> on the original file plays the file's default audio: another audio track
    // needs the server's stream (video copied, only the audio converted).
    if (source && !source.TranscodingUrl && audioIndex != null && audioIndex !== playedAudioIndex(source)) {
      info = await ask(false);
      if (stopped) return;
      source = pick(info);
    }
    if (!source) throw new Error("Aucune source média pour cet élément");
    // The menu shows (and the server hears of) the track really played, whatever was asked.
    const audio = playedAudioIndex(source);
    if (audioIndex != null && audio !== audioIndex) {
      const label = audioOptions(source).find((o) => o.index === audio)?.label;
      toast(`Langue choisie non lisible ici${label ? `, lecture en : ${label}` : ""}`, 6000);
    }
    const method = mode === CONVERT ? "Transcode" : playMethod(source);
    const url = source.TranscodingUrl ? client.absolute(source.TranscodingUrl) : client.streamUrl(item.Id, source.Id);
    if (source.TranscodingUrl && !profile.TranscodingProfiles.length) throw new Error("Format non lisible ici");
    session = {
      itemId: item.Id,
      mediaSourceId: source.Id,
      playSessionId: info.PlaySessionId,
      playMethod: method,
      audioIndex: audio,
      subtitleIndex: subtitleIndex ?? null,
    };
    if (method === "Transcode") {
      const v = (source.MediaStreams || []).find((st) => st.Type === "Video");
      const codec = (v?.Codec || "").toLowerCase();
      const unsupported = codec && !profile.DirectPlayProfiles[0].VideoCodec.split(",").includes(codec);
      toast(
        unsupported
          ? `Vidéo en ${codec.toUpperCase()}, que cet appareil ne lit pas : le serveur la convertit, la lecture peut saccader.`
          : "Le serveur doit convertir la vidéo : la lecture peut saccader.",
        7000,
      );
    }

    video.replaceChildren();
    const [{ index: off }, ...lines] = subtitleLines(source);
    const names = new Map(lines.map((o) => [o.index, o.label]));
    subtitles = (source.MediaStreams || [])
      .filter((s) => s.Type === "Subtitle" && s.DeliveryMethod === "External" && s.DeliveryUrl)
      // One per language, as in the menu: the iPhone's own player lists them all.
      .filter((s) => names.has(s.Index) || s.Index === subtitleIndex || s.Index === off)
      .map((s) => ({
        index: s.Index,
        el: h("track", {
          kind: "subtitles",
          src: client.absolute(s.DeliveryUrl),
          srclang: s.Language || "und",
          label: names.get(s.Index) || "Passages en langue étrangère", // shown in the iPhone's menu
        }),
      }));
    heldFor = isIPad() ? SUBTITLES_AFTER_S : null;
    lastTime = startSeconds;
    if (heldFor === null) video.append(...subtitles.map((s) => s.el));
    video.crossOrigin = "anonymous";
    video.src = url;
    // HLS from the server starts at StartTimeTicks only for the first segment request;
    // setting currentTime works for both the static file and the HLS playlist.
    await new Promise((resolve, reject) => {
      const ok = () => {
        cleanup();
        resolve();
      };
      const ko = () => {
        cleanup();
        const message = "Lecture impossible dans ce navigateur";
        reject(unreadable(video) ? new UnreadableError(message) : new Error(message));
      };
      const cleanup = () => {
        video.removeEventListener("loadedmetadata", ok);
        video.removeEventListener("error", ko);
      };
      video.addEventListener("loadedmetadata", ok);
      video.addEventListener("error", ko);
    });
    if (stopped) return;
    if (startSeconds) video.currentTime = startSeconds;
    startAt = null;
    pictureBy = startSeconds + 1;
    showSubtitle(session.subtitleIndex);
    showPicks();
    status.textContent = "";
    // Safari may refuse to start without a fresh tap (the « Lecture » tap was before the
    // server's answer): then a big button starts it, and opens the full-screen player.
    // Safari may refuse to start without a fresh tap: then a big button starts it.
    // iPhone / iPad: the system controls already have a play button (and « Plein écran »
    // is under the video), so ours would only cover it.
    video.play().catch(() => {
      if (!ios) tapToPlay.classList.remove("hidden");
    });
  }

  function showSubtitle(index) {
    for (const t of video.textTracks) t.mode = "disabled";
    if (index == null || heldFor !== null) return; // later: giveSubtitles
    const el = subtitles.find((s) => s.index === index)?.el;
    if (el) el.track.mode = "showing";
  }

  /** Safari on iPad (27.2) refuses the whole video (error 4) when an English <track> is there while
   *  it opens, whatever the file; once the video plays, it takes them all. */
  function giveSubtitles() {
    if (heldFor === null || startAt !== null) return;
    const step = video.currentTime - lastTime;
    lastTime = video.currentTime;
    if (step > 0 && step < SUBTITLES_AFTER_S) heldFor -= step; // not a jump
    if (heldFor > 0) return;
    heldFor = null;
    video.append(...subtitles.map((s) => s.el));
    showSubtitle(session.subtitleIndex);
    // The browser then turns on one in the language of the device by itself: ours again, alone.
    setTimeout(() => !stopped && showSubtitle(session.subtitleIndex), 100);
  }

  async function pickAudio() {
    if (!source) return;
    const opts = audioOptions(source).map((o) => ({ label: o.label, value: o.index, checked: o.index === session.audioIndex }));
    const v = await choose("Audio", opts);
    if (v === undefined || v === session.audioIndex) return;
    await restart({ audioIndex: v, subtitleIndex: autoSubtitle(source.MediaStreams, v, prefs, tracks.kept) });
    if (session.audioIndex === v) tracks.keep({ audio: memo(source.MediaStreams, v) });
  }

  async function pickSubtitle() {
    if (!source) return;
    const all = subtitleLines(source);
    const main = all.filter((o) => !o.secondary);
    const others = all.filter((o) => o.secondary);
    const toOpt = (o) => ({
      label: o.label,
      value: o.index,
      checked: o.index === session.subtitleIndex,
      note: o.image ? "image : le serveur devra convertir la vidéo" : undefined,
    });
    const opts = [...main.map(toOpt)];
    if (others.length) opts.push({ header: true, label: "Autres langues" }, ...others.map(toOpt));
    const v = await choose("Sous-titres", opts);
    if (v === undefined || v === session.subtitleIndex) return;
    tracks.keep({ subtitle: subtitleMemo(source.MediaStreams || [], v) });
    const stream = (source.MediaStreams || []).find((s) => s.Index === v);
    if (v === null || (stream && !isImageSubtitle(stream) && subtitles.some((s) => s.index === v))) {
      session.subtitleIndex = v;
      showSubtitle(v);
      showPicks();
      report((b) => client.reportProgress(b));
      return;
    }
    await restart({ audioIndex: session.audioIndex, subtitleIndex: v });
  }

  async function restart(streams) {
    const at = position();
    startAt = at;
    await report((b) => client.reportStopped(b));
    try {
      await load({ ...streams, startSeconds: at, mediaSourceId: session.mediaSourceId });
      report((b) => client.reportStart(b));
    } catch (e) {
      status.textContent = e.message;
    }
  }

  /** The stream opened, then could not be decoded: goes on from there in the next mode, if any. */
  function recover() {
    const next = nextMode(mode, source);
    if (!next) return false;
    mode = next;
    restart({ audioIndex: session.audioIndex, subtitleIndex: session.subtitleIndex });
    return true;
  }

  /** A browser that cannot decode the video may play the sound alone, without any error. */
  function checkPicture() {
    if (pictureBy === null || video.currentTime < pictureBy) return;
    pictureBy = null;
    if (!video.videoWidth) recover();
  }

  let speed = 1;
  async function pickSpeed() {
    const v = await choose("Vitesse de lecture", SPEEDS.map((x) => ({ label: speedLabel(x), value: x, checked: x === speed })));
    if (!v) return;
    speed = v;
    video.defaultPlaybackRate = v; // kept when the stream is reloaded (other track)
    video.playbackRate = v;
    speedValue.textContent = speedLabel(v);
  }

  let sleepTimer = null;
  function armSleep() {
    clearTimeout(sleepTimer);
    sleepValue.textContent = sleepLabel(sleepAt);
    if (sleepAt <= 0) return;
    sleepTimer = setTimeout(() => {
      sleepAt = 0;
      sleepValue.textContent = sleepLabel(0);
      video.pause();
      toast("Minuteur : lecture en pause. Bonne nuit !", 8000);
    }, sleepDeadline - Date.now());
  }
  if (sleepAt === SLEEP_END || Date.now() >= sleepDeadline) sleepAt = 0; // from an earlier film
  armSleep();
  async function pickSleep() {
    const v = await choose("Arrêter la lecture", SLEEP_CHOICES.map((x) => ({ label: sleepLabel(x), value: x, checked: x === sleepAt })));
    if (v === undefined) return;
    sleepAt = v;
    sleepDeadline = Date.now() + v * 60_000;
    armSleep();
    if (v) toast(v === SLEEP_END ? "La lecture s'arrêtera à la fin." : `La lecture s'arrêtera dans ${v} min.`);
  }

  async function pickMore() {
    const v = await choose("Options", [
      { label: `Vitesse : ${speedLabel(speed)}`, value: "speed" },
      { label: `Minuteur : ${sleepLabel(sleepAt)}`, value: "sleep" },
    ]);
    if (v === "speed") pickSpeed();
    else if (v === "sleep") pickSleep();
  }

  function currentSegment() {
    const t = position();
    return segments.find((s) => t >= s.start && t < s.end - 1);
  }

  function skip() {
    const seg = currentSegment();
    if (seg?.next) playNext();
    else if (seg) video.currentTime = seg.end;
  }

  function updateSkip() {
    const seg = currentSegment();
    if (seg?.auto) {
      seg.auto = false; // once: going back into the opening stays possible
      return skip();
    }
    skipBtn.classList.toggle("hidden", !seg);
    if (seg) skipBtn.textContent = seg.label + " ›";
  }

  /** From the end credits: this episode counts as watched, as on the PC. */
  async function playNext() {
    const next = nextUp;
    await stop({ watched: true });
    goNext(app, item, next, tracks.kept);
  }

  async function stop({ watched } = {}) {
    if (stopped) return;
    stopped = true;
    clearInterval(timer);
    clearTimeout(sleepTimer);
    window.removeEventListener("pagehide", stop);
    await report((b) => client.reportStopped(watched ? { ...b, positionTicks: item.RunTimeTicks || b.positionTicks } : b));
    video.pause();
    video.removeAttribute("src");
    video.load();
    await tracks?.saved(); // the page shown next reads it
    document.body.classList.remove("playing");
  }

  async function onEnded() {
    await stop();
    if (sleepAt === SLEEP_END) return app.back();
    const next = nextUp || (await findNext(client, item));
    if (!next) return app.back();
    offerNext(app, item, next, root, tracks.kept);
  }

  video.addEventListener("pause", () => report((b) => client.reportProgress(b)));
  video.addEventListener("play", () => report((b) => client.reportProgress(b)));
  video.addEventListener("seeked", () => report((b) => client.reportProgress(b)));
  video.addEventListener("timeupdate", updateSkip);
  video.addEventListener("timeupdate", checkPicture);
  video.addEventListener("timeupdate", giveSubtitles);
  video.addEventListener("ended", onEnded);
  video.addEventListener("error", () => {
    if (!session || stopped || startAt !== null) return; // while it opens: see load
    if (!unreadable(video) || !recover()) status.textContent = "Erreur de lecture";
  });
  window.addEventListener("pagehide", stop);

  // Keyboard / remote: space = pause, arrows = ±10 s, Back handled by the app.
  root.addEventListener("keydown", (ev) => {
    if (ev.target.closest(".player-bar, .skip")) return;
    if (ev.key === " " || ev.key === "Enter" || ev.key === "MediaPlayPause") {
      ev.preventDefault();
      video.paused ? video.play() : video.pause();
    } else if (ev.key === "ArrowRight") video.currentTime = position() + 10;
    else if (ev.key === "ArrowLeft") video.currentTime = Math.max(0, position() - 10);
    else if (ev.key === "ArrowUp" || ev.key === "ArrowDown") bar.querySelector("button")?.focus();
  });

  try {
    const full = item.MediaSources ? item : await client.item(item.Id);
    if (stopped) return stop;
    const streams = full.MediaSources?.[0]?.MediaStreams || [];
    tracks = await seriesChoice(client, full, opts);
    if (stopped) return stop;
    const { audioIndex, subtitleIndex } = pickStreams(streams, prefs, opts, tracks);
    const wanted = chooseStreams(streams, prefs.lang, prefs.subtitles, tracks.kept)[1];
    if (opts.subtitleIndex === undefined && subtitleIndex === null && wanted !== null) {
      toast("Sous-titres image non affichés (ils demanderaient une conversion au serveur).", 6000);
    }
    // Without the source, the server ignores the tracks asked for and takes its own choice.
    const mediaSourceId = opts.mediaSourceId || full.MediaSources?.[0]?.Id;
    await load({ startSeconds: opts.startSeconds || 0, audioIndex, subtitleIndex, mediaSourceId });
    if (stopped) return stop;
    report((b) => client.reportStart(b));
    timer = setInterval(() => report((b) => client.reportProgress(b)), PROGRESS_EVERY_MS);
    video.focus();
    Promise.all([client.mediaSegments(item.Id).catch(() => []), findNext(client, item)]).then(([list, next]) => {
      nextUp = next;
      segments = skipButtons(list, ticksToSeconds(item.RunTimeTicks), !!next, opts.skipIntro);
    });
  } catch (e) {
    status.textContent = e.message;
  }
  return stop;
}

/** The tracks chosen by hand for the series of `item`: `kept`, and `keep(changes)` to add some,
 *  here and on the server for the next episodes on every device. */
export async function seriesChoice(client, item, opts = {}) {
  const seriesId = item.Type === "Episode" ? item.SeriesId : null;
  const kept = { ...(opts.kept || (seriesId && (await client.seriesTracks(seriesId).catch(() => null)))) };
  let saved = Promise.resolve();
  return {
    kept,
    keep(changes) {
      Object.assign(kept, changes);
      // One after the other: each one reads what the server has, then writes.
      if (seriesId) saved = saved.then(() => client.keepSeriesTracks(seriesId, changes)).catch(() => {});
      return saved;
    },
    saved: () => saved,
  };
}

/** [audio, subtitle] chosen without asking. In a browser an image subtitle (PGS) would make the
 *  server convert the video: only text ones there. The TV app shows them all. */
export function autoStreams(streams, prefs, kept) {
  const audio = chooseStreams(streams, prefs.lang, prefs.subtitles, kept)[0];
  return [audio, autoSubtitle(streams, audio, prefs, kept)];
}

/** The subtitles that go with this audio, chosen the same way. */
export function autoSubtitle(streams, audioIndex, prefs, kept) {
  const index = subtitleFor(streams, audioIndex, prefs.subtitles, kept);
  if (native() || !streams.some((s) => s.Index === index && isImageSubtitle(s))) return index;
  return offSubtitle(textOnly(streams));
}

/** The subtitle menu, as this device can show it. */
export const subtitleLines = (source) => subtitleOptions(source, !!native());

/** The tracks to play: those of `opts`, else the automatic choice. */
function pickStreams(streams, prefs, opts, tracks) {
  const [audio, subtitle] = autoStreams(streams, prefs, tracks.kept);
  const { audioIndex = audio, subtitleIndex = subtitle, picked = [] } = opts;
  const changes = {};
  if (picked.includes("audio")) changes.audio = memo(streams, audioIndex);
  if (picked.includes("subtitle")) changes.subtitle = subtitleMemo(streams, subtitleIndex);
  if (picked.length) tracks.keep(changes);
  return { audioIndex, subtitleIndex };
}

/** The episode after this one; null for a film, the last episode or without an answer. */
async function findNext(client, item) {
  if (item.Type !== "Episode" || !item.SeriesId) return null;
  return nextEpisode(await client.episodes(item.SeriesId).catch(() => []), item.Id);
}

/** Where it was left, or from the start when it was already watched (as on the PC). */
function goNext(app, item, next, kept) {
  const startSeconds = isPlayed(next) ? 0 : resumeSeconds(next);
  // A resumed episode is already past its opening.
  native()?.showLoading(true); // hides the page until the next player is open
  app.playNext(item.Id, next.Id, { startSeconds, skipIntro: startSeconds === 0, kept });
}

function offerNext(app, item, next, root, kept) {
  let left = NEXT_COUNTDOWN_S;
  const label = h("span", `Épisode suivant dans ${left} s`);
  const go = () => {
    clearInterval(t);
    goNext(app, item, next, kept);
  };
  const cancel = () => {
    clearInterval(t);
    app.back();
  };
  const box = h(
    "div.next-up",
    h("div.next-title", playbackTitle(next)),
    label,
    h("div.next-buttons", h("button.primary", { on: { click: go } }, "Lire maintenant"), h("button", { on: { click: cancel } }, "Annuler")),
  );
  root.append(box);
  box.querySelector("button")?.focus();
  const t = setInterval(() => {
    left -= 1;
    label.textContent = `Épisode suivant dans ${left} s`;
    if (left <= 0) go();
  }, 1000);
}

/** TV app: the native player (libVLC) reads the original file with the same rules. */
async function playNative(app, item, opts) {
  const { client, prefs } = app;
  // « Retour » while the server is still answering: the player must not open later.
  let left = false;
  app.stopPlayback = () => (left = true);
  const full = item.MediaSources ? item : await client.item(item.Id);
  const source = full.MediaSources?.[0] || {};
  const streams = source.MediaStreams || [];
  const tracks = await seriesChoice(client, full, opts);
  const { audioIndex, subtitleIndex } = pickStreams(streams, prefs, opts, tracks);
  const mediaSourceId = opts.mediaSourceId || full.MediaSources?.[0]?.Id;
  const [segments, next] = await Promise.all([client.mediaSegments(item.Id).catch(() => []), findNext(client, full)]);
  if (left) return;
  native().play(
    JSON.stringify({
      server: client.baseUrl,
      token: client.token,
      userId: client.userId,
      deviceId: client.deviceId,
      itemId: item.Id,
      groupId: item.SeriesId || item.Id, // the box remembers the video mode that works
      mediaSourceId,
      videoMode: prefs.videoMode, // -1: the box finds the one that works
      previews: previewPictures(full, mediaSourceId),
      title: playbackTitle(full),
      startSeconds: opts.startSeconds || 0,
      audioIndex,
      subtitleIndex,
      streams,
      // French track names for the native menus (same as the PC app)
      // and, for each audio, the subtitles that go with it.
      audio: audioOptions(source).map((o) => ({
        ...o,
        subtitleIndex: autoSubtitle(streams, o.index, prefs, tracks.kept),
      })),
      subtitles: subtitleLines(source),
      segments: skipButtons(segments, ticksToSeconds(full.RunTimeTicks), !!next, opts.skipIntro),
    }),
  );
  // The native player calls window.jellyNativeDone({itemId, ended, next, audioIndex,
  // subtitleIndex}) when it closes; `next`: « Épisode suivant » was pressed, no countdown needed;
  // the indexes: only what was chosen by hand in its menus (« Aucun »: null).
  globalThis.jellyNativeDone = async (result) => {
    const changes = {};
    if (result?.audioIndex !== undefined) changes.audio = memo(streams, result.audioIndex);
    if (result?.subtitleIndex !== undefined) changes.subtitle = subtitleMemo(streams, result.subtitleIndex);
    if (Object.keys(changes).length) tracks.keep(changes);
    if (!result || !result.ended || !next) {
      await tracks.saved(); // the page shown next reads it
      return app.back();
    }
    if (result.next) return goNext(app, item, next, tracks.kept);
    offerNext(app, item, next, document.querySelector("#page"), tracks.kept);
  };
}
