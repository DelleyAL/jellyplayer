// Playback page: HTML5 <video> (Safari plays HLS natively), reporting to Jellyfin,
// resume, audio / subtitle menus, « Passer le générique », next episode.
// On the TV app (window.JellyNative), playback is handed to the native player instead,
// which reads the original file (Direct Play) like the PC app.

import { secondsToTicks, ticksToSeconds } from "./api.js";
import {
  audioOptions,
  chooseStreams,
  episodeCode,
  fmtTime,
  isImageSubtitle,
  metaLine,
  nextEpisode,
  playbackTitle,
  subtitleOptions,
} from "./labels.js";
import { buildProfile, playMethod, probeCodecs } from "./profile.js";
import { choose, h, setTitle, toast } from "./ui.js";

const PROGRESS_EVERY_MS = 10_000;
const NEXT_COUNTDOWN_S = 10;
const SKIP_TYPES = { Intro: "Passer le générique", Recap: "Passer le récap", Outro: "Passer le générique de fin" };

export const native = () => globalThis.JellyNative || null;

/** iPhone / iPad (iPadOS presents itself as a Mac, but with touch). */
export function isIOS() {
  const nav = globalThis.navigator || {};
  const ua = nav.userAgent || "";
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && (nav.maxTouchPoints || 0) > 1);
}

const isIPhone = () => /iPhone|iPod/.test((globalThis.navigator || {}).userAgent || "");

/** Plays `item` (Movie / Episode). `opts`: {startSeconds, audioIndex, subtitleIndex,
 *  mediaSourceId}. `app`: {client, prefs, back(), openItem(item), replace(route)}. */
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
  const profile = buildProfile(probeCodecs(video));
  setTitle(playbackTitle(item));

  let session = null; // {itemId, mediaSourceId, playSessionId, playMethod, audioIndex, subtitleIndex}
  let source = null;
  let timer = null;
  let stopped = false;
  let segments = [];

  const title = h("div.player-title", playbackTitle(item));
  const skipBtn = h("button.skip.hidden", { on: { click: () => skip() } });
  const audioBtn = h("button.pill", { on: { click: () => pickAudio() } }, "Audio");
  const subBtn = h("button.pill", { on: { click: () => pickSubtitle() } }, "Sous-titres");
  const backBtn = h("button.pill", { on: { click: () => app.back() } }, "‹ Retour");
  const status = h("div.player-status");
  // iPhone / iPad: the system full-screen player (AirPlay, picture in picture).
  const fullBtn = h("button.pill", { title: "Plein écran", "aria-label": "Plein écran", on: { click: () => enterImmersive() } }, "⛶");
  const bar = h("div.player-bar", backBtn, title, h("span.grow"), audioBtn, subBtn, isIOS() ? fullBtn : null);
  const tapToPlay = h(
    "button.tap-play.hidden",
    {
      on: {
        click: () => {
          tapToPlay.classList.add("hidden");
          if (stopped) return;
          video.play().catch(() => {});
          if (ios) enterImmersive();
        },
      },
    },
    "▶ Lecture",
  );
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
  const info = h(
    "div.player-info",
    item.Type === "Episode" && item.SeriesName ? h("div.player-series", item.SeriesName) : null,
    h("h1.player-name", item.Type === "Episode" ? `${episodeCode(item)} · ${item.Name}` : item.Name),
    h("div.meta", metaLine(item)),
    h("button.primary.play", { on: { click: () => enterImmersive() } }, "⛶ Plein écran"),
    h(
      "div.track-picks",
      h("button.pick", { on: { click: () => pickAudio() } }, h("small", "Audio"), audioValue),
      h("button.pick", { on: { click: () => pickSubtitle() } }, h("small", "Sous-titres"), subValue),
    ),
    item.Overview ? h("p.overview", item.Overview) : null,
  );
  function showPicks() {
    if (!source || !session) return;
    const a = audioOptions(source).find((o) => o.index === session.audioIndex);
    const t = subtitleOptions(source).find((o) => o.index === session.subtitleIndex);
    audioValue.textContent = a ? a.label : "—";
    subValue.textContent = t ? t.label : "Aucun";
  }
  // -- our own full screen (iPhone / iPad) ---------------------------------------------
  // The system full-screen player cannot be given our menus, and for these streams its
  // subtitle menu lists only the track already shown. Ours fills the screen (the Home
  // Screen app has no Safari bar) with its own controls, audio and subtitle choice.
  const icon = (paused) => (paused ? "▶" : "❚❚");
  const playBtn = h("button.imm-play", { "aria-label": "Lecture / pause", on: { click: () => (video.paused ? video.play() : video.pause()) } }, "▶");
  const seek = h("input.imm-seek", { type: "range", min: 0, max: 1, step: 1, value: 0, "aria-label": "Position" });
  const cur = h("span.imm-time", "0:00");
  const left = h("span.imm-time", "");
  const immAudio = h("button.pill", { on: { click: () => pickAudio() } }, "Audio");
  const immSubs = h("button.pill", { on: { click: () => pickSubtitle() } }, "Sous-titres");
  const canPip = typeof video.webkitSupportsPresentationMode === "function" && video.webkitSupportsPresentationMode("picture-in-picture");
  const overlay = h(
    "div.imm",
    h(
      "div.imm-top",
      h("button.pill", { "aria-label": "Quitter le plein écran", on: { click: () => exitImmersive() } }, "✕"),
      h("div.imm-title", playbackTitle(item)),
      h("span.grow"),
      immAudio,
      immSubs,
    ),
    h(
      "div.imm-center",
      h("button.imm-jump", { "aria-label": "Reculer de 10 secondes", on: { click: () => jump(-10) } }, "↺ 10"),
      playBtn,
      h("button.imm-jump", { "aria-label": "Avancer de 10 secondes", on: { click: () => jump(10) } }, "10 ↻"),
    ),
    h(
      "div.imm-bottom",
      cur,
      seek,
      left,
      canPip
        ? h("button.pill", { "aria-label": "Image dans l'image", on: { click: () => video.webkitSetPresentationMode("picture-in-picture") } }, "⧉")
        : null,
      h("button.pill", { title: "Lecteur de l'iPhone (AirPlay)", on: { click: () => enterFull() } }, "AirPlay"),
    ),
  );
  let hideTimer = null;
  let dragging = false;
  const shown = () => overlay.classList.contains("show");
  function showControls() {
    overlay.classList.add("show");
    clearTimeout(hideTimer);
    if (!video.paused) hideTimer = setTimeout(() => overlay.classList.remove("show"), 3500);
  }
  function jump(dt) {
    video.currentTime = Math.max(0, Math.min((video.duration || Infinity) - 1, position() + dt));
    showControls();
  }
  function enterImmersive() {
    root.classList.add("immersive");
    video.controls = false;
    if (!isIPhone()) root.requestFullscreen?.().catch?.(() => {}); // iPad: real full screen
    if (video.paused) video.play().catch(() => {});
    showControls();
  }
  function exitImmersive() {
    root.classList.remove("immersive");
    overlay.classList.remove("show");
    video.controls = true;
    if (document.fullscreenElement) document.exitFullscreen?.().catch?.(() => {});
  }
  // A tap while the controls are hidden only shows them; a tap on the empty area hides them.
  overlay.addEventListener("click", (ev) => {
    if (!shown()) {
      ev.stopPropagation();
      ev.preventDefault();
      showControls();
    } else if (ev.target === overlay || ev.target.classList.contains("imm-center")) {
      overlay.classList.remove("show");
    } else showControls();
  }, true);
  seek.addEventListener("input", () => {
    dragging = true;
    cur.textContent = fmtTime(Number(seek.value));
    clearTimeout(hideTimer);
  });
  seek.addEventListener("change", () => {
    dragging = false;
    video.currentTime = Number(seek.value);
    showControls();
  });
  const updateTime = () => {
    const d = Number.isFinite(video.duration) ? video.duration : 0;
    if (!dragging) {
      seek.max = String(Math.max(1, Math.floor(d)));
      seek.value = String(Math.floor(position()));
      cur.textContent = fmtTime(position());
    }
    left.textContent = d ? `-${fmtTime(Math.max(0, d - position()))}` : "";
  };
  video.addEventListener("timeupdate", updateTime);
  video.addEventListener("durationchange", updateTime);
  video.addEventListener("play", () => {
    playBtn.textContent = icon(false);
    if (shown()) showControls();
  });
  video.addEventListener("pause", () => {
    playBtn.textContent = icon(true);
    if (root.classList.contains("immersive")) showControls();
  });

  const root = h("div.player", { class: ios ? "ios-player" : undefined, "data-own-keys": true }, video, bar, skipBtn, tapToPlay, status, ios ? info : null, ios ? overlay : null);
  page.replaceChildren(root);
  document.body.classList.add("playing");
  // Known to the app before anything is awaited: « Retour » while the server is still
  // answering stops this playback instead of letting it start later behind the page.
  app.stopPlayback = stop;

  const position = () => video.currentTime || 0;
  const body = () => ({ ...session, positionTicks: secondsToTicks(position()), isPaused: video.paused });
  const report = (fn) => session && fn(body()).catch(() => {});

  async function load({ startSeconds, audioIndex, subtitleIndex, mediaSourceId }) {
    status.textContent = "Chargement…";
    const info = await client.playbackInfo(item.Id, {
      profile,
      mediaSourceId,
      audioIndex,
      subtitleIndex: subtitleIndex ?? -1,
      startTicks: secondsToTicks(startSeconds),
    });
    if (stopped) return;
    source = (info.MediaSources || []).find((s) => !mediaSourceId || s.Id === mediaSourceId) || info.MediaSources?.[0];
    if (!source) throw new Error("Aucune source média pour cet élément");
    const method = playMethod(source);
    const url = source.TranscodingUrl ? client.absolute(source.TranscodingUrl) : client.streamUrl(item.Id, source.Id);
    if (source.TranscodingUrl && !profile.TranscodingProfiles.length) throw new Error("Format non lisible ici");
    session = {
      itemId: item.Id,
      mediaSourceId: source.Id,
      playSessionId: info.PlaySessionId,
      playMethod: method,
      audioIndex: audioIndex ?? source.DefaultAudioStreamIndex,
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
    const names = new Map(subtitleOptions(source).map((o) => [o.index, o.label]));
    for (const s of source.MediaStreams || []) {
      if (s.Type !== "Subtitle" || s.DeliveryMethod !== "External" || !s.DeliveryUrl) continue;
      video.append(
        h("track", {
          kind: "subtitles",
          src: client.absolute(s.DeliveryUrl),
          srclang: s.Language || "und",
          label: names.get(s.Index) || s.Language || `Piste ${s.Index}`, // shown in the iPhone's menu
          "data-index": s.Index,
        }),
      );
    }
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
        reject(new Error("Lecture impossible dans ce navigateur"));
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
    showSubtitle(session.subtitleIndex);
    showPicks();
    status.textContent = "";
    // Safari may refuse to start without a fresh tap (the « Lecture » tap was before the
    // server's answer): then a big button starts it, and opens the full-screen player.
    // Safari may refuse to start without a fresh tap: then a big button starts it.
    video.play().catch(() => tapToPlay.classList.remove("hidden"));
  }

  function showSubtitle(index) {
    for (const t of video.textTracks) t.mode = "disabled";
    if (index == null) return;
    const el = [...video.querySelectorAll("track")].find((t) => Number(t.dataset.index) === index);
    if (el) el.track.mode = "showing";
  }

  async function pickAudio() {
    if (!source) return;
    const opts = audioOptions(source).map((o) => ({ label: o.label, value: o.index, checked: o.index === session.audioIndex }));
    const v = await choose("Audio", opts);
    if (v === undefined || v === session.audioIndex) return;
    await restart({ audioIndex: v, subtitleIndex: session.subtitleIndex });
  }

  async function pickSubtitle() {
    if (!source) return;
    const all = subtitleOptions(source);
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
    const stream = (source.MediaStreams || []).find((s) => s.Index === v);
    if (v === null || (stream && !isImageSubtitle(stream) && video.querySelector(`track[data-index="${v}"]`))) {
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
    await report((b) => client.reportStopped(b));
    try {
      await load({ ...streams, startSeconds: at, mediaSourceId: session.mediaSourceId });
      report((b) => client.reportStart(b));
    } catch (e) {
      status.textContent = e.message;
    }
  }

  function currentSegment() {
    const t = position();
    return segments.find((s) => t >= s.start && t < s.end - 1);
  }

  function skip() {
    const seg = currentSegment();
    if (seg) video.currentTime = seg.end;
  }

  function updateSkip() {
    const seg = currentSegment();
    skipBtn.classList.toggle("hidden", !seg);
    if (seg) skipBtn.textContent = SKIP_TYPES[seg.type] + " ›";
  }

  async function stop() {
    if (stopped) return;
    stopped = true;
    clearInterval(timer);
    window.removeEventListener("pagehide", stop);
    await report((b) => client.reportStopped(b));
    video.pause();
    video.removeAttribute("src");
    video.load();
    document.body.classList.remove("playing");
  }

  async function onEnded() {
    await stop();
    if (item.Type !== "Episode" || !item.SeriesId) return app.back();
    let next = null;
    try {
      next = nextEpisode(await client.episodes(item.SeriesId), item.Id);
    } catch {
      /* no next episode */
    }
    if (!next) return app.back();
    offerNext(app, next, root);
  }

  video.addEventListener("pause", () => report((b) => client.reportProgress(b)));
  video.addEventListener("play", () => report((b) => client.reportProgress(b)));
  video.addEventListener("seeked", () => report((b) => client.reportProgress(b)));
  video.addEventListener("timeupdate", updateSkip);
  video.addEventListener("ended", onEnded);
  video.addEventListener("error", () => {
    if (session) status.textContent = "Erreur de lecture";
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
    let [audioIndex, subtitleIndex] = chooseStreams(streams, prefs.lang, prefs.subtitles);
    if (opts.audioIndex !== undefined) audioIndex = opts.audioIndex;
    if (opts.subtitleIndex !== undefined) subtitleIndex = opts.subtitleIndex;
    // An image subtitle chosen automatically would force a video conversion: skip it.
    const sub = streams.find((s) => s.Index === subtitleIndex);
    if (sub && isImageSubtitle(sub) && opts.subtitleIndex === undefined) {
      subtitleIndex = null;
      toast("Sous-titres image non affichés (ils demanderaient une conversion au serveur).", 6000);
    }
    await load({ startSeconds: opts.startSeconds || 0, audioIndex, subtitleIndex, mediaSourceId: opts.mediaSourceId });
    if (stopped) return stop;
    report((b) => client.reportStart(b));
    timer = setInterval(() => report((b) => client.reportProgress(b)), PROGRESS_EVERY_MS);
    video.focus();
    client
      .mediaSegments(item.Id)
      .then((list) => {
        segments = list
          .filter((s) => SKIP_TYPES[s.Type])
          .map((s) => ({ type: s.Type, start: ticksToSeconds(s.StartTicks), end: ticksToSeconds(s.EndTicks) }));
      })
      .catch(() => {});
  } catch (e) {
    status.textContent = e.message;
  }
  return stop;
}

function offerNext(app, next, root) {
  let left = NEXT_COUNTDOWN_S;
  const label = h("span", `Épisode suivant dans ${left} s`);
  const go = () => {
    clearInterval(t);
    app.replace(`#/play/${next.Id}`);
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
  const full = item.MediaSources ? item : await client.item(item.Id);
  const streams = full.MediaSources?.[0]?.MediaStreams || [];
  let [audioIndex, subtitleIndex] = chooseStreams(streams, prefs.lang, prefs.subtitles);
  if (opts.audioIndex !== undefined) audioIndex = opts.audioIndex;
  if (opts.subtitleIndex !== undefined) subtitleIndex = opts.subtitleIndex;
  const segments = await client.mediaSegments(item.Id).catch(() => []);
  native().play(
    JSON.stringify({
      server: client.baseUrl,
      token: client.token,
      userId: client.userId,
      deviceId: client.deviceId,
      itemId: item.Id,
      mediaSourceId: opts.mediaSourceId || full.MediaSources?.[0]?.Id,
      title: playbackTitle(full),
      startSeconds: opts.startSeconds || 0,
      audioIndex,
      subtitleIndex,
      streams,
      // French track names for the native menus (same as the PC app)
      audio: audioOptions(full.MediaSources?.[0] || {}),
      subtitles: subtitleOptions(full.MediaSources?.[0] || {}),
      segments: segments
        .filter((s) => SKIP_TYPES[s.Type])
        .map((s) => ({ label: SKIP_TYPES[s.Type], start: ticksToSeconds(s.StartTicks), end: ticksToSeconds(s.EndTicks) })),
    }),
  );
  // The native player calls window.jellyNativeDone({itemId, ended}) when it closes.
  globalThis.jellyNativeDone = async (result) => {
    if (!result || !result.ended || full.Type !== "Episode" || !full.SeriesId) return app.back();
    const next = nextEpisode(await client.episodes(full.SeriesId).catch(() => []), full.Id);
    if (!next) return app.back();
    offerNext(app, next, document.querySelector("#page"));
  };
  return () => {};
}
