// Limits and failures: odd items, broken settings, server errors, the token's safety.
import assert from "node:assert/strict";
import { test } from "node:test";

import { AuthError, JellyfinClient, JellyfinError, NotFoundError, normalizeUrl } from "../js/api.js";
import * as L from "../js/labels.js";
import { directionalDistance, glide, keyboardOnOk, nextTo, sameLine } from "../js/nav.js";
import { buildProfile, playMethod, probeCodecs } from "../js/profile.js";

const MIN = 60 * 10_000_000;
const reply = (status, body = "") => async () => new Response(status === 204 ? null : body, { status });
const client = (fetchImpl, extra = {}) =>
  new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", userId: "u", token: "tok", fetchImpl, ...extra });
const audio = (Index, Language, extra = {}) => ({ Type: "Audio", Index, Language, ...extra });
const sub = (Index, Language, extra = {}) => ({ Type: "Subtitle", Index, Language, Codec: "subrip", ...extra });

// -- labels ---------------------------------------------------------------------------

test("times: nothing, negative or unknown values", () => {
  for (const bad of [undefined, null, NaN, -5, 0]) {
    assert.equal(L.fmtTime(bad), "0:00:00");
    assert.equal(L.fmtClock(bad), "00:00");
    assert.equal(L.fmtRuntime(bad), "");
  }
});

test("clock changes format at one hour", () => {
  assert.equal(L.fmtClock(3599.9), "59:59");
  assert.equal(L.fmtClock(3600), "1:00:00");
});

test("an item without any data never breaks a card", () => {
  for (const Type of ["Movie", "Series", "Season", "Episode", "Actor", undefined]) {
    const item = { Type };
    for (const fn of ["cardTitle", "cardSubtitle", "clockLabel", "ratingBadge", "endsAt", "metaLine", "playbackTitle", "itemTint", "remainingLabel", "tagline"]) {
      assert.equal(L[fn](item), "", `${fn} ${Type}`);
    }
    assert.equal(L.progress(item), 0);
    assert.ok(!L.isPlayed(item) && !L.isFavorite(item) && !L.unplayedCount(item));
  }
});

test("episode cards depend on the page", () => {
  const ep = { Type: "Episode", Name: "Pilote", SeriesName: "Dark", ParentIndexNumber: 1, IndexNumber: 2, RunTimeTicks: 50 * MIN };
  assert.deepEqual([L.cardTitle(ep), L.cardSubtitle(ep)], ["Dark", "S01E02 · Pilote"]);
  assert.deepEqual([L.cardTitle(ep, "season"), L.cardSubtitle(ep, "season")], ["2. Pilote", "50 min"]);
  assert.equal(L.playbackTitle(ep), "Dark — S01E02 — Pilote");
});

test("progress stays between 0 and 1", () => {
  assert.equal(L.progress({ UserData: { PlayedPercentage: 130 } }), 0.999);
  assert.equal(L.progress({ RunTimeTicks: 10, UserData: { PlaybackPositionTicks: 5 } }), 0.5);
  assert.equal(L.progress({ RunTimeTicks: 10, UserData: { PlaybackPositionTicks: 5, Played: true } }), 0);
});

test("no end time once the film is over", () => {
  assert.equal(L.endsAt({ RunTimeTicks: 10 * MIN }, 600), "");
  assert.equal(L.endsAt({ RunTimeTicks: 10 * MIN }, 900), "");
});

test("Dolby Vision, HDR10+, HLG and small files", () => {
  const chips = (v) => L.techChips({ MediaStreams: [{ Type: "Video", ...v }] });
  assert.deepEqual(chips({ Width: 3840, VideoRangeType: "DOVIWithHDR10", Codec: "HEVC" }), ["4K", "Dolby Vision", "HEVC"]);
  assert.deepEqual(chips({ Width: 1280, VideoRangeType: "HDR10Plus", Codec: "av1", BitDepth: 10 }), ["720p", "HDR10+", "AV1 10 bits"]);
  assert.deepEqual(chips({ Width: 640, Height: 480, VideoRangeType: "HLG", Codec: "mpeg2video" }), ["HDR"]);
});

test("tint: backdrop first, broken hashes skipped", () => {
  const red = "L00" + "KTC" + "0000"; // any valid colour
  const fromPoster = L.itemTint({ ImageBlurHashes: { Primary: { a: red } } });
  assert.match(fromPoster, /^rgb\(/);
  assert.equal(L.itemTint({ ImageBlurHashes: { Backdrop: { a: "L" }, Primary: { b: red } } }), fromPoster);
  assert.equal(L.itemTint({ ImageBlurHashes: { Backdrop: {} } }), "");
});

test("home rows survive broken settings", () => {
  for (const bad of [null, "x", 3, {}, [null, "resume", {}]]) assert.equal(L.homeRows(bad).length, L.HOME_ROWS.length);
  assert.ok(L.homeRows([{ id: "media" }]).every((r) => r.label && r.on));
});

test("a commentary is never chosen when the film has another track", () => {
  const streams = [audio(1, "fre", { Title: "Commentaires" }), audio(2, "fre"), sub(3, "fre", { Title: "Commentary" }), sub(4, "fre")];
  assert.equal(L.chooseAudio(streams, "vf"), 2);
  assert.equal(L.chooseAudio(streams, "vo"), 2);
  assert.deepEqual(L.chooseStreams([audio(0, "eng"), ...streams.slice(2)], "vf"), [0, 4]);
  assert.equal(L.chooseAudio([audio(1, "fre", { Title: "Commentaires" })], "vf"), 1); // the only one
});

test("VF without French: English, then the original", () => {
  assert.equal(L.chooseAudio([audio(1, "ger"), audio(2, "eng")], "vf"), 2);
  assert.equal(L.chooseAudio([audio(1, "ger"), audio(2, "jpn", { IsOriginal: true })], "vf"), 2);
  assert.equal(L.chooseAudio([], "vf"), null);
});

test("full French subtitles: hearing impaired last", () => {
  const streams = [audio(0, "eng"), sub(1, "fre", { IsHearingImpaired: true }), sub(2, "fre")];
  assert.equal(L.chooseSubtitle(streams, 0), 2);
  assert.equal(L.chooseSubtitle(streams.slice(0, 2), 0), 1);
  assert.equal(L.chooseSubtitle([audio(0, "eng"), sub(1, "ger")], 0), null);
});

test("« cc » is a word, not a part of one", () => {
  assert.ok(L.isSdhTrack({ Title: "English (CC)" }) && L.isSdhTrack({ Title: "[cc]" }));
  assert.ok(!L.isSdhTrack({ Title: "Accent québécois" }));
});

test("no next episode after the last one or an unknown one", () => {
  const eps = [{ Id: "a", ParentIndexNumber: 1 }, { Id: "b", ParentIndexNumber: 0 }];
  assert.equal(L.nextEpisode(eps, "a"), null);
  assert.equal(L.nextEpisode(eps, "zz"), null);
  assert.equal(L.nextEpisode([], "a"), null);
});

test("crew names once, trailers without address dropped", () => {
  const People = [{ Name: "B", Type: "Director" }, { Name: "B", Type: "Director" }, { Type: "Director" }];
  assert.equal(L.peopleLine({ People }, ["Director"]), "B");
  assert.deepEqual(L.trailers({ RemoteTrailers: [{ Name: "x" }] }), []);
});

// -- server ------------------------------------------------------------------------------

test("each server error has its own type", async () => {
  await assert.rejects(client(reply(403)).item("i"), AuthError);
  await assert.rejects(client(reply(404)).item("i"), NotFoundError);
  await assert.rejects(client(reply(500)).item("i"), (e) => e instanceof JellyfinError && /500/.test(e.message));
});

test("no error message ever holds the token", async () => {
  const failing = [reply(401), reply(404), reply(500), async () => { throw new Error("tok"); }];
  for (const f of failing) await assert.rejects(client(f).item("i"), (e) => !e.message.includes("tok"));
});

test("signed out: nothing is sent", async () => {
  let sent = 0;
  const c = client(async () => { sent++; return new Response("{}"); }, { userId: null });
  assert.throws(() => c.item("i"), AuthError);
  await assert.rejects(c.userViews(), AuthError);
  assert.equal(sent, 0);
});

test("logout forgets the token even when the server is away", async () => {
  const c = client(async () => { throw new Error("off"); });
  await assert.rejects(c.logout(), JellyfinError);
  assert.equal(c.token, null);
  assert.ok(!c.authHeader().includes("Token="));
});

test("an incomplete login answer signs nobody in", async () => {
  const c = client(reply(200, '{"AccessToken":"x"}'), { token: null, userId: null });
  await assert.rejects(c.authenticate("a", "b"), JellyfinError);
  assert.equal(c.token, null);
});

test("an empty answer is not an error", async () => {
  assert.deepEqual(await client(reply(204)).setPlayed("i", true), {});
  for (const call of ["userViews", "resumeItems", "nextUp"]) assert.deepEqual(await client(reply(200, "{}"))[call](), []);
  assert.deepEqual(await client(reply(200, "{}")).genres(), []);
  assert.equal(await client(reply(200, "{}")).cleanPoster("i"), null);
});

test("addresses: empty parameters dropped, the others encoded", () => {
  const c = client();
  assert.equal(c.url("/x", { a: null, b: undefined, c: "", d: 0, e: "é&=" }), "http://srv/x?d=0&e=%C3%A9%26%3D");
  assert.equal(c.absolute("/v.m3u8"), "http://srv/v.m3u8");
  assert.equal(c.absolute("http://other/v"), "http://other/v");
  assert.equal(normalizeUrl(" jellyfin.local:8096// "), "http://jellyfin.local:8096");
  assert.equal(normalizeUrl(null), "");
});

test("a quote in the device name cannot break the header", () => {
  assert.match(client(null, { device: 'Tel "de", moi\\' }).authHeader(), /Device="Tel de  moi", DeviceId="d"/);
});

test("video address: original file, ApiKey and not api_key", () => {
  const url = client().streamUrl("i", "ms");
  assert.equal(url, "http://srv/Videos/i/stream?static=true&mediaSourceId=ms&ApiKey=tok");
});

test("reports: no subtitle is -1, track 0 is kept", () => {
  assert.equal(JellyfinClient.playingBody({}).SubtitleStreamIndex, -1);
  assert.equal(JellyfinClient.playingBody({}).PositionTicks, 0);
  const b = JellyfinClient.playingBody({ audioIndex: 0, subtitleIndex: 0, isPaused: 1 });
  assert.deepEqual([b.AudioStreamIndex, b.SubtitleStreamIndex, b.IsPaused], [0, 0, true]);
});

// -- playback profile, remote ---------------------------------------------------------------

test("a browser that knows nothing still gets a usable profile", () => {
  const codecs = probeCodecs({ canPlayType: () => { throw new Error("no"); } });
  assert.ok(Object.values(codecs).every((v) => v === false));
  const t = buildProfile(codecs).TranscodingProfiles[0];
  assert.deepEqual([t.VideoCodec, t.AudioCodec, t.Protocol], ["h264", "aac", "hls"]);
});

test("audio alone converted is not a video transcode", () => {
  const url = (r) => ({ TranscodingUrl: `/m.m3u8?a=1&TranscodeReasons=${r}&b=2` });
  assert.equal(playMethod(url("AudioChannelsNotSupported")), "DirectStream");
  assert.equal(playMethod(url("VideoProfileNotSupported%2CAudioCodecNotSupported")), "Transcode");
  assert.equal(playMethod({}), "DirectStream");
});

test("remote: every direction ignores what is behind", () => {
  const at = (left, top) => ({ left, top, width: 100, height: 100 });
  const from = at(500, 500);
  const spots = { left: at(300, 500), right: at(700, 500), up: at(500, 300), down: at(500, 700) };
  const opposite = { left: "right", right: "left", up: "down", down: "up" };
  for (const [dir, rect] of Object.entries(spots)) {
    assert.ok(directionalDistance(from, rect, dir) < Infinity, dir);
    assert.equal(directionalDistance(from, rect, opposite[dir]), Infinity, dir);
  }
  assert.ok(!sameLine(at(0, 0), at(0, 100))); // touching is not overlapping
});

test("languages: known in French, unknown codes kept, « und » hidden", () => {
  assert.deepEqual(["FRE", "jpn", "xyz", "und", "", null].map(L.languageName), ["Français", "Japonais", "xyz", "", "", ""]);
});

test("remote: up from the enlarged banner button reaches the bar, not its neighbour", () => {
  const rect = (left, top, right, bottom) => ({ left, top, width: right - left, height: bottom - top });
  const resume = rect(60, 335.3, 206, 384.2); // scaled 1.06: its middle is 0.2 px lower
  const infos = rect(212, 337, 338, 382.6);
  const bar = rect(173, -121, 257, -83);
  assert.equal(directionalDistance(resume, infos, "up"), Infinity);
  assert.equal(directionalDistance(resume, infos, "down"), Infinity);
  assert.ok(directionalDistance(resume, bar, "up") < Infinity);
  assert.ok(directionalDistance(resume, infos, "right") < Infinity);
});

test("remote: a wide field does not hide the small button under it", () => {
  const rect = (left, top, width, height) => ({ left, top, width, height });
  // the settings page of the TV, around the address of Seerr
  const field = ["field", rect(64, 335, 512, 49)];
  const enable = ["enable", rect(64, 398, 200, 47)];
  const add = ["add", rect(64, 581, 157, 47)];
  const leave = ["leave", rect(232, 581, 156, 47)];
  const all = [field, enable, add, leave];
  const from = ([name, r], dir, usable) => nextTo(r, all.filter(([n]) => n !== name), dir, usable)?.[0];
  assert.equal(from(field, "down"), "enable");
  assert.equal(from(leave, "up"), "enable");
  assert.equal(from(add, "up"), "enable");
  assert.equal(from(enable, "up"), "field");
  assert.equal(from(enable, "down"), "add");
  assert.equal(from(add, "right"), "leave");
  assert.equal(from(field, "up"), undefined);
  assert.equal(from(field, "down", (n) => n !== "enable"), "leave"); // hidden: does not count
});

test("remote: a button aside is not in the way", () => {
  const rect = (left, top, width, height) => ({ left, top, width, height });
  const aside = ["aside", rect(300, 60, 50, 40)];
  const below = ["below", rect(0, 120, 100, 40)];
  assert.equal(nextTo(rect(0, 0, 100, 40), [aside, below], "down")[0], "below");
});

test("TV: a field takes the keyboard with OK only, and passes it on to the next one", () => {
  const on = {};
  keyboardOnOk({ addEventListener: (type, fn) => (on[type] = fn) });
  let active = null;
  const field = (form) => {
    const el = { tagName: "INPUT", readOnly: false, form, focus: () => focus(el) };
    form?.elements.push(el);
    return el;
  };
  const focus = (el) => {
    const relatedTarget = active;
    active = el;
    on.focusin({ target: el, relatedTarget });
  };
  /** Does the page get the key? */
  const press = (key) => {
    let kept = true;
    on.keydown({ key, target: active, preventDefault() {}, stopPropagation: () => (kept = false) });
    return kept;
  };
  const form = { elements: [] };
  const [name, password] = [field(form), field(form)];
  form.elements.push({ tagName: "BUTTON" });

  focus(name);
  assert.ok(name.readOnly);
  assert.ok(!press("Enter") && !name.readOnly); // OK: keyboard, the form is not sent
  assert.ok(!press("Enter") && active === password && !password.readOnly); // keyboard still open
  assert.ok(press("ArrowUp")); // closed with Back, then an arrow
  focus(name);
  assert.ok(name.readOnly);
  focus(password);
  assert.ok(password.readOnly);
  press("Enter");
  assert.ok(press("Enter") && password.readOnly); // the last one: the form is sent, keyboard closed

  const search = field(null);
  focus(search);
  press("Enter");
  press("ArrowLeft"); // the arrows of the keyboard move the cursor
  assert.ok(!search.readOnly);
  assert.ok(press("Enter") && search.readOnly);
});

test("TV scroll: one movement, never backwards, whatever the presses and the frame rate", () => {
  for (const ms of [16, 40, 64]) {
    let [at, speed, goal] = [0, 0, 0];
    const steps = [];
    for (let t = 0; t < 2000; t += ms) {
      goal = t < 200 ? 380 : t < 400 ? 680 : 1200; // three quick presses down
      const before = at;
      [at, speed] = glide(at, speed, goal, ms / 1000);
      assert.ok(at >= before && at <= goal, `${ms} ms: ${before} → ${at}`);
      steps.push(at - before);
    }
    assert.equal(at, 1200);
    const press = Math.ceil(200 / ms); // the second press does not slow the page down
    assert.ok(steps[press + 1] >= steps[press - 1] * 0.8, `${ms} ms: ${steps.slice(0, press + 3)}`);
  }
});

test("TV scroll: turns at once when the remote goes the other way", () => {
  const [at, speed] = glide(500, 2000, 0, 0.016); // was going down fast, now up
  assert.ok(at < 500 && speed < 0);
  assert.deepEqual(glide(300, 0, 300, 0.016), [300, 0]);
});
