// Same cases as tests/test_labels.py and tests/test_tracks.py: the web app must name and
// choose tracks exactly like the PC app. Run: node --test web/tests/*.test.js
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  audioOptions,
  blurhashColor,
  clockLabel,
  endsAt,
  homeRows,
  HOME_ROWS,
  ratingBadge,
  techChips,
  tintColor,
  chooseAudio,
  chooseStreams,
  episodeCode,
  fmtRuntime,
  fmtTime,
  metaLine,
  nextEpisode,
  previewPictures,
  skipButtons,
  subtitleOptions,
  trailers,
} from "../js/labels.js";

const a = (Index, Language, extra = {}) => ({ Type: "Audio", Index, Language, ...extra });
const s = (Index, Language, extra = {}) => ({ Type: "Subtitle", Index, Language, Codec: "subrip", ...extra });

test("times and runtimes", () => {
  assert.equal(fmtTime(3725), "1:02:05");
  assert.equal(fmtRuntime(112 * 60 * 1e7), "1 h 52 min");
  assert.equal(fmtRuntime(47 * 60 * 1e7), "47 min");
  assert.equal(fmtRuntime(0), "");
  assert.equal(episodeCode({ ParentIndexNumber: 1, IndexNumber: 3 }), "S01E03");
});

test("meta line with ratings", () => {
  const item = { Type: "Movie", ProductionYear: 2021, RunTimeTicks: 155 * 60 * 1e7, CommunityRating: 7.94, CriticRating: 87, OfficialRating: "13+" };
  assert.equal(metaLine(item), "2021 · 2 h 35 min · ★ 7.9 · 🍅 87 % · 13+");
});

test("french track names, no codec names", () => {
  const source = {
    MediaStreams: [
      a(1, "fre", { Channels: 6 }),
      a(2, "eng", { Codec: "dts", Profile: "DTS-HD MA", Channels: 8 }),
      s(3, "fre", { IsForced: true }),
      s(4, "fre"),
      s(5, "eng", { IsHearingImpaired: true }),
      s(6, "rus", { Title: "Forced" }),
    ],
  };
  assert.deepEqual(audioOptions(source).map((o) => o.label), ["Français — 5.1", "Anglais — 7.1 DTS-HD"]);
  const lines = [["Français", 4], ["Anglais — SDH", 5], ["Russe — forcé", 6]]; // one per language
  assert.deepEqual(subtitleOptions(source).map((o) => [o.label, o.index]), [["Aucun", 3], ...lines]); // « Aucun »: the parts in another language
});

test("many other languages are secondary, image subtitles flagged", () => {
  const others = ["ger", "ita", "spa", "pol", "gre"].map((l, i) => s(10 + i, l));
  const source = { MediaStreams: [a(1, "eng"), s(2, "fre", { Codec: "PGSSUB" }), ...others] };
  const opts = subtitleOptions(source);
  assert.equal(opts.filter((o) => o.secondary).length, 5);
  assert.equal(opts.find((o) => o.index === 2).image, true);
});

test("one line per language: text before image, « Aucun » never an image in a browser", () => {
  const source = { MediaStreams: [a(0, "fre"), s(1, "eng", { Codec: "PGSSUB" }), s(2, "eng"), s(3, "fre", { Codec: "PGSSUB", IsForced: true })] };
  const menu = (images) => subtitleOptions(source, images).map((o) => [o.label, o.index]);
  assert.deepEqual(menu(true), [["Aucun", 3], ["Anglais", 2]]);
  assert.deepEqual(menu(false), [["Aucun", null], ["Anglais", 2]]);
});

test("VF: French audio, French forced subtitles only", () => {
  const streams = [a(1, "eng"), a(2, "fre"), s(3, "fre", { IsForced: true }), s(4, "fre")];
  assert.deepEqual(chooseStreams(streams, "vf"), [2, 3]);
});

test("VO: English before other dubs, full French subtitles", () => {
  const streams = [a(1, "rus"), a(2, "fre"), a(3, "eng"), s(4, "fre"), s(5, "fre", { IsForced: true })];
  assert.deepEqual(chooseStreams(streams, "vo"), [3, 4]);
});

test("VO: anime keeps Japanese over the English dub", () => {
  assert.equal(chooseAudio([a(1, "eng"), a(2, "jpn"), a(3, "fre")], "vo"), 2);
});

test("VO: original flag wins, commentary never chosen", () => {
  assert.equal(chooseAudio([a(1, "eng", { Title: "Commentary" }), a(2, "ita", { IsOriginal: true })], "vo"), 2);
  assert.equal(chooseAudio([a(1, "eng", { Title: "Commentaire" }), a(2, "eng")], "vo"), 2);
});

test("subtitles none", () => {
  assert.deepEqual(chooseStreams([a(1, "eng"), s(2, "fre")], "vo", "none"), [1, null]);
});

test("next episode skips specials", () => {
  const eps = [
    { Id: "a", ParentIndexNumber: 1 },
    { Id: "sp", ParentIndexNumber: 0 },
    { Id: "b", ParentIndexNumber: 1 },
  ];
  assert.equal(nextEpisode(eps, "a").Id, "b");
  assert.equal(nextEpisode(eps, "b"), null);
});

test("trailers: VF first, duplicates removed", () => {
  const item = { RemoteTrailers: [{ Name: "Trailer", Url: "u1" }, { Name: "Bande-annonce VF", Url: "u2" }, { Url: "u1" }] };
  assert.deepEqual(trailers(item).map((t) => t.url), ["u2", "u1"]);
});

test("card labels: clock, rating, end time", () => {
  const at = (s, total) => ({ RunTimeTicks: total * 1e7, UserData: { PlaybackPositionTicks: s * 1e7 } });
  assert.equal(clockLabel(at(327, 1429)), "05:27 / 23:49");
  assert.equal(clockLabel(at(3725, 7200)), "1:02:05 / 2:00:00");
  assert.equal(clockLabel(at(0, 1429)), "");
  assert.equal(ratingBadge({ CommunityRating: 7.16 }), "7.2");
  assert.equal(ratingBadge({}), "");
  assert.equal(endsAt({ RunTimeTicks: 5400 * 1e7 }, 1800, new Date(2026, 0, 1, 23, 30)), "Fin à 00:30");
  assert.equal(endsAt({}), "");
});

test("file details in a few words", () => {
  const video = { Type: "Video", Width: 3840, Height: 1600, Codec: "hevc", BitDepth: 10, VideoRangeType: "HDR10" };
  assert.deepEqual(techChips({ MediaStreams: [video, a(1, "eng", { Channels: 8, Profile: "Dolby TrueHD + Dolby Atmos" })] }), ["4K", "HDR", "HEVC 10 bits", "Atmos", "7.1"]);
  assert.deepEqual(techChips({ MediaStreams: [{ Type: "Video", Width: 1920, Height: 804, Codec: "h264", VideoRangeType: "SDR" }] }), ["1080p", "H.264"]);
  assert.deepEqual(techChips(undefined), []);
});

test("page tint stays dark whatever the picture", () => {
  assert.deepEqual(blurhashColor("L00000fQfQfQ"), [0, 0, 0]);
  assert.equal(blurhashColor("L0"), null);
  assert.equal(blurhashColor(undefined), null);
  for (const rgb of [[255, 255, 255], [255, 0, 0], [0, 0, 0], [20, 90, 200]]) {
    const parts = tintColor(rgb).match(/\d+/g).map(Number);
    assert.ok(Math.max(...parts) <= 64, tintColor(rgb));
  }
});

test("home rows: saved order kept, unknown dropped, new ones added", () => {
  assert.deepEqual(homeRows(undefined).map((r) => r.id), HOME_ROWS.map(([id]) => id));
  const rows = homeRows([{ id: "genres", on: true }, { id: "gone" }, { id: "resume", on: false }, { id: "genres" }]);
  assert.deepEqual(rows.slice(0, 2).map((r) => [r.id, r.on]), [["genres", true], ["resume", false]]);
  assert.equal(rows.length, HOME_ROWS.length);
});

test("preview pictures of the TV player: the right version, closest to 320 px", () => {
  const t = (Width) => ({ Width, Height: (Width * 9) / 16, TileWidth: 10, TileHeight: 10, ThumbnailCount: 349, Interval: 10000 });
  const item = { Trickplay: { v1: { 160: t(160), 320: t(320), 1280: t(1280) }, v2: { 640: t(640) } } };
  assert.deepEqual(previewPictures(item, "v1"), { size: 320, width: 320, height: 180, columns: 10, rows: 10, count: 349, interval: 10000 });
  assert.equal(previewPictures(item, "v2").size, 640);
  // not made yet, another version of the film, or an old server
  for (const [x, id] of [[item, "v3"], [{ Trickplay: {} }, "v1"], [{}, "v1"], [null, "v1"], [item, undefined]])
    assert.equal(previewPictures(x, id), null);
});

const seg = (Type, start, end) => ({ Type, StartTicks: start * 1e7, EndTicks: end * 1e7 });

test("end credits: « Épisode suivant », up to the very end of the file", () => {
  // Breaking Bad S01E01: 58:05, credits up to the end
  const [intro, outro] = skipButtons([seg("Intro", 228, 241), seg("Outro", 3441, 3485)], 3486, true);
  assert.deepEqual(intro, { label: "Passer le générique", start: 228, end: 241, next: false, auto: false });
  assert.deepEqual(outro, { label: "Épisode suivant", start: 3441, end: 3486, next: true, auto: false });
  // a short preview after the credits (Béryl: 20 s) is not a scene
  assert.equal(skipButtons([seg("Outro", 1300, 1399)], 1419, true)[0].next, true);
});

test("end credits: a scene after them is not missed", () => {
  const [b] = skipButtons([seg("Outro", 2100, 2308)], 2351, true); // Andor: 43 s left
  assert.deepEqual(b, { label: "Passer le générique de fin", start: 2100, end: 2308, next: false, auto: false });
});

test("end credits: films, last episode, unknown length", () => {
  const credits = [seg("Outro", 100, 200)];
  assert.equal(skipButtons(credits, 200, false)[0].label, "Passer le générique de fin");
  assert.equal(skipButtons(credits, 0, true)[0].next, false);
  assert.deepEqual(skipButtons([seg("Commercial", 1, 2), seg("Preview", 3, 4)], 200, true), []);
  assert.deepEqual(skipButtons(null, 200, true), []);
});

test("opening at the very beginning: skipped by itself only after another episode", () => {
  const auto = (list, skipIntro) => skipButtons(list, 1400, true, skipIntro).map((s) => s.auto);
  assert.deepEqual(auto([seg("Intro", 0, 90)], true), [true]);
  assert.deepEqual(auto([seg("Intro", 30, 120)], true), [true]);
  assert.deepEqual(auto([seg("Intro", 31, 120)], true), [false], "a scene comes first");
  assert.deepEqual(auto([seg("Intro", 0, 90)], false), [false], "started from its page, or resumed");
  assert.deepEqual(auto([seg("Recap", 0, 60), seg("Outro", 5, 1399)], true), [false, false]);
});

test("the language chosen by hand is kept for the next episode", () => {
  const jpn = { audio: a(9, "jpn") };
  const next = [a(1, "jpn"), a(2, "eng"), a(3, "fre"), s(4, "fre")];
  assert.deepEqual(chooseStreams(next, "vf", "auto", jpn), [1, 4]);
  assert.deepEqual(chooseStreams(next.slice(1), "vf", "auto", jpn), [3, null]); // not there: usual rule
  assert.deepEqual(chooseStreams(next, "vf", "auto", null), [3, null]);
});
