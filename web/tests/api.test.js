// Client and profile tests with a fake fetch: no server needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { AuthError, JellyfinClient, normalizeUrl } from "../js/api.js";
import { directionalDistance, sameLine } from "../js/nav.js";
import { buildProfile, fileAudioIndex, playedAudioIndex, playMethod } from "../js/profile.js";

function fakeFetch(responses) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url, init });
    const r = responses.shift() || { status: 200, body: {} };
    return { status: r.status, ok: r.status < 400, text: async () => JSON.stringify(r.body) };
  };
  fn.calls = calls;
  return fn;
}

test("normalizeUrl", () => {
  assert.equal(normalizeUrl(" jellyfin.local/ "), "http://jellyfin.local");
  assert.equal(normalizeUrl("https://x.y"), "https://x.y");
});

test("auth header only, token never in the url of API calls", async () => {
  const f = fakeFetch([{ status: 200, body: { Items: [] } }]);
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "dev", token: "SECRET", userId: "u1", device: "iPhone", fetchImpl: f });
  await c.userViews();
  const { url, init } = f.calls[0];
  assert.equal(url, "http://srv/UserViews?userId=u1");
  assert.match(init.headers.Authorization, /^MediaBrowser Client="JellyPlayer", Device="iPhone", DeviceId="dev", Version="[^"]+", Token="SECRET"$/);
  assert.ok(!url.includes("SECRET"));
});

test("login stores token and user, never the password", async () => {
  const f = fakeFetch([{ status: 200, body: { AccessToken: "T", User: { Id: "U", Name: "alr" } } }]);
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", fetchImpl: f });
  const r = await c.authenticate("alr", "pw");
  assert.deepEqual(r, { token: "T", userId: "U", userName: "alr", image: null });
  assert.deepEqual(JSON.parse(f.calls[0].init.body), { Username: "alr", Pw: "pw" });
});

test("quick connect: a code here, approved elsewhere", async () => {
  const f = fakeFetch([
    { status: 200, body: { Code: "123456", Secret: "S" } },
    { status: 200, body: { Authenticated: false } },
    { status: 200, body: { AccessToken: "T", User: { Id: "U", Name: "Noé", PrimaryImageTag: "p" } } },
    { status: 200, body: true },
  ]);
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", fetchImpl: f });
  assert.equal((await c.startCode()).Code, "123456");
  assert.equal(await c.codeApproved("S"), false);
  assert.deepEqual(await c.authenticateWithCode("S"), { token: "T", userId: "U", userName: "Noé", image: "p" });
  assert.equal(c.token, "T");
  await c.approveCode("654321", "V");
  assert.deepEqual(f.calls.map((x) => [x.init.method, x.url.replace("http://srv", "")]), [
    ["POST", "/QuickConnect/Initiate"],
    ["GET", "/QuickConnect/Connect?secret=S"],
    ["POST", "/Users/AuthenticateWithQuickConnect"],
    ["POST", "/QuickConnect/Authorize?code=654321&userId=V"],
  ]);
  assert.deepEqual(JSON.parse(f.calls[2].init.body), { Secret: "S" });
});

test("profile picture: through the app on TV, never with a token", () => {
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", token: "secret" });
  assert.equal(c.userImageUrl("U", "p"), "http://srv/UserImage?userId=U&tag=p");
  c.imageBase = "https://app/img";
  assert.equal(c.userImageUrl("U", "p"), "https://app/img/UserImage?userId=U&tag=p");
});

test("401 raises AuthError", async () => {
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", token: "t", userId: "u", fetchImpl: fakeFetch([{ status: 401, body: {} }]) });
  await assert.rejects(c.item("x"), AuthError);
});

test("items query: genres pipe-separated, lists comma-separated", async () => {
  const f = fakeFetch([{ status: 200, body: {} }]);
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", token: "t", userId: "u", fetchImpl: f });
  await c.items({ recursive: true, includeItemTypes: ["Movie", "Series"], genres: ["Action", "Science, fiction"], limit: 5 });
  const q = new URL(f.calls[0].url).searchParams;
  assert.equal(q.get("includeItemTypes"), "Movie,Series");
  assert.equal(q.get("genres"), "Action|Science, fiction");
  assert.equal(q.get("recursive"), "true");
});

test("playback reports carry the play method", async () => {
  const f = fakeFetch([{ status: 204, body: "" }]);
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", token: "t", userId: "u", fetchImpl: f });
  await c.reportStart({ itemId: "i", mediaSourceId: "m", playSessionId: "p", playMethod: "DirectStream", positionTicks: 5, subtitleIndex: null });
  const body = JSON.parse(f.calls[0].init.body);
  assert.equal(body.PlayMethod, "DirectStream");
  assert.equal(body.SubtitleStreamIndex, -1);
});

test("profile: HEVC copied in HLS, text subtitles as external files", () => {
  const p = buildProfile({ h264: true, hevc: true, aac: true, ac3: true, eac3: true, hls: true });
  const hls = p.TranscodingProfiles[0];
  assert.equal(hls.Protocol, "hls");
  assert.equal(hls.Container, "mp4");
  assert.equal(hls.VideoCodec, "hevc,h264");
  assert.equal(hls.AudioCodec, "aac,ac3,eac3");
  assert.ok(p.SubtitleProfiles.every((s) => s.Method === "External"));
  // WebVTT only: with SRT listed, the server sends SRT, which <track> cannot read
  assert.deepEqual(p.SubtitleProfiles.map((s) => s.Format), ["vtt"]);
  // without HEVC support the server must not be told to copy it
  assert.equal(buildProfile({ h264: true, aac: true }).TranscodingProfiles[0].VideoCodec, "h264");
});

test("play method from the server's answer", () => {
  assert.equal(playMethod({ SupportsDirectPlay: true }), "DirectPlay");
  assert.equal(playMethod({ TranscodingUrl: "/v/master.m3u8?TranscodeReasons=ContainerNotSupported,AudioCodecNotSupported" }), "DirectStream");
  assert.equal(playMethod({ TranscodingUrl: "/v/master.m3u8?TranscodeReasons=VideoCodecNotSupported" }), "Transcode");
  assert.equal(playMethod({ TranscodingUrl: "/v/master.m3u8?TranscodeReasons=SubtitleCodecNotSupported" }), "Transcode");
});

test("remote navigation prefers the neighbour in the same row", () => {
  const rect = (left, top, width = 100, height = 150) => ({ left, top, width, height });
  const from = rect(0, 0);
  const right = rect(120, 0);
  const below = rect(0, 170);
  assert.ok(directionalDistance(from, right, "right") < directionalDistance(from, below, "right"));
  assert.equal(directionalDistance(from, right, "left"), Infinity);
  assert.ok(directionalDistance(from, below, "down") < Infinity);
});

test("a server that never answers fails after the time limit", async () => {
  const hang = (_url, init) =>
    new Promise((_resolve, reject) => init.signal.addEventListener("abort", () => reject(new Error("aborted"))));
  const c = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", fetchImpl: hang });
  await assert.rejects(c.request("GET", "/System/Info/Public", { timeoutMs: 20 }), /ne répond pas/);
});

test("imageUrl goes through imageBase when given (Android TV)", () => {
  const base = { baseUrl: "http://192.0.2.10:8096", deviceId: "d" };
  const path = "/Items/i1/Images/Primary?quality=90&tag=t&maxHeight=450";
  const opts = { tag: "t", maxHeight: 450 };
  assert.equal(new JellyfinClient(base).imageUrl("i1", "Primary", opts), base.baseUrl + path);
  assert.equal(new JellyfinClient({ ...base, imageBase: "https://app/jf" }).imageUrl("i1", "Primary", opts), "https://app/jf" + path);
});

test("left / right stay on the same line", () => {
  const card = { left: 0, top: 300, width: 100, height: 150 };
  assert.ok(sameLine(card, { left: 120, top: 310, width: 100, height: 150 }));
  assert.ok(!sameLine(card, { left: 900, top: 20, width: 40, height: 40 }));
});

test("favorites, forgotten position and text-free poster", async () => {
  const calls = [];
  const images = [
    { Url: "https://image.tmdb.org/t/p/original/fr.jpg", Language: "fr", Height: 3000, Width: 2000 },
    { Url: "https://elsewhere.test/x.jpg", Language: "", Height: 3000, Width: 2000 },
    { Url: "https://image.tmdb.org/t/p/original/clean.jpg", Language: "", Height: 3000, Width: 2000 },
  ];
  const c = new JellyfinClient({
    baseUrl: "http://srv", deviceId: "d", userId: "u",
    fetchImpl: async (url, init) => {
      calls.push([init.method, String(url), init.body]);
      return new Response(JSON.stringify({ Images: images }));
    },
  });
  await c.setFavorite("i", true);
  await c.setFavorite("i", false);
  await c.clearResume("i");
  assert.deepEqual(calls.map((x) => x[0]), ["POST", "DELETE", "POST"]);
  assert.equal(calls[0][1], "http://srv/UserFavoriteItems/i?userId=u");
  assert.equal(calls[2][1], "http://srv/UserItems/i/UserData?userId=u");
  assert.equal(calls[2][2], '{"PlaybackPositionTicks":0}');
  assert.equal(await c.cleanPoster("i"), "https://image.tmdb.org/t/p/w780/clean.jpg");
});

test("playbackInfo: direct play can be refused to get another audio track", async () => {
  const bodies = [];
  const c = new JellyfinClient({
    baseUrl: "http://srv",
    deviceId: "d",
    userId: "u",
    token: "tok",
    fetchImpl: async (_url, init) => {
      bodies.push(JSON.parse(init.body));
      return new Response("{}", { status: 200 });
    },
  });
  await c.playbackInfo("i", { audioIndex: 2 });
  await c.playbackInfo("i", { audioIndex: 2, directPlay: false });
  assert.equal(bodies[0].EnableDirectPlay, true);
  assert.equal(bodies[1].EnableDirectPlay, false);
  assert.equal(bodies[1].AudioStreamIndex, 2);
});

test("profile: 10-bit H.264 is only left as it is where it can be read", () => {
  const limits = (codecs) => buildProfile(codecs).CodecProfiles.flatMap((c) => c.Conditions.map((x) => [c.Codec, x.Property, x.Value]));
  assert.deepEqual(limits({ h264: true, aac: true }), [["h264", "VideoBitDepth", "8"]]);
  assert.deepEqual(limits({ h264: true, h264TenBit: true, aac: true }), []);
});

test("fileAudioIndex: the audio a <video> plays from the original file", () => {
  const streams = [
    { Type: "Subtitle", Index: 0, IsExternal: true },
    { Type: "Video", Index: 1 },
    { Type: "Audio", Index: 3, Language: "jpn" },
    { Type: "Audio", Index: 2, Language: "eng" },
  ];
  // The first audio of the file, whatever DefaultAudioStreamIndex the server returned
  // (it echoes the track asked for: issue #4).
  assert.equal(fileAudioIndex(streams), 2);
  assert.equal(fileAudioIndex([...streams.slice(0, 3), { Type: "Audio", Index: 2, IsDefault: false }, { Type: "Audio", Index: 4, IsDefault: true }]), 4);
  assert.equal(fileAudioIndex([{ Type: "Video", Index: 0 }]), null);
  assert.equal(fileAudioIndex(undefined), null);
});

test("the track shown is the one the server sends, not the one asked for", () => {
  const MediaStreams = [
    { Index: 1, Type: "Audio", IsDefault: true },
    { Index: 2, Type: "Audio" },
  ];
  const url = "/videos/x/master.m3u8?DeviceId=d&AudioStreamIndex=1&VideoCodec=h264";
  assert.equal(playedAudioIndex({ MediaStreams, TranscodingUrl: url, DefaultAudioStreamIndex: 2 }), 1);
  assert.equal(playedAudioIndex({ MediaStreams, TranscodingUrl: "/videos/x/master.m3u8", DefaultAudioStreamIndex: 2 }), 2);
  assert.equal(playedAudioIndex({ MediaStreams, DefaultAudioStreamIndex: 2 }), 1); // original file
  assert.equal(playedAudioIndex({ MediaStreams: [] }), null);
});
