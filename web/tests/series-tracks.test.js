// Tracks chosen by hand, kept for the series on the server.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import { JellyfinClient } from "../js/api.js";
import { autoStreams, autoSubtitle, playItem, seriesChoice } from "../js/player.js";

afterEach(() => delete globalThis.JellyNative);

/** A server that keeps display preferences, as Jellyfin does. */
function server() {
  let prefs = { Id: "s1", SortBy: "SortName", CustomPrefs: { other: "1" } };
  const urls = [];
  const fetchImpl = async (url, init) => {
    urls.push(url);
    if (init.method === "POST") prefs = JSON.parse(init.body);
    return { status: 200, ok: true, text: async () => JSON.stringify(prefs) };
  };
  const client = new JellyfinClient({ baseUrl: "http://srv", deviceId: "d", token: "T", userId: "u1", fetchImpl });
  return { client, urls, prefs: () => prefs };
}
const episode = { Type: "Episode", SeriesId: "s1" };

test("a choice is there for the next episode, on another device too", async () => {
  const { client, urls, prefs } = server();
  const first = await seriesChoice(client, episode);
  assert.deepEqual(first.kept, {});
  first.keep({ audio: { Language: "jpn" } });
  first.keep({ subtitle: { Language: "fre" } }); // right after: both must stay
  await first.saved();
  assert.deepEqual((await seriesChoice(client, episode)).kept, { audio: { Language: "jpn" }, subtitle: { Language: "fre" } });
  await first.keep({ subtitle: null });
  assert.equal((await seriesChoice(client, episode)).kept.subtitle, null);
  assert.equal(prefs().SortBy, "SortName");
  assert.equal(prefs().CustomPrefs.other, "1");
  assert.equal(urls[0], "http://srv/DisplayPreferences/s1?userId=u1&client=JellyPlayer");
});

test("nothing for a film, and no answer blocks nothing", async () => {
  const { client, urls } = server();
  await (await seriesChoice(client, { Type: "Movie" })).keep({ subtitle: null });
  assert.equal(urls.length, 0);
  client.request = async () => {
    throw new Error("down");
  };
  const tracks = await seriesChoice(client, episode);
  await tracks.keep({ subtitle: null });
  assert.deepEqual(tracks.kept, { subtitle: null });
});

test("image subtitles without asking: on the TV only, text ones elsewhere", () => {
  const sub = (Index, Codec) => ({ Index, Codec, Type: "Subtitle", Language: "fre" });
  const audio = { Index: 1, Type: "Audio", Language: "jpn" };
  const prefs = { lang: "vf", subtitles: "none" };
  const kept = { subtitle: { Language: "fre" } };
  assert.deepEqual(autoStreams([audio, sub(2, "PGSSUB"), sub(3, "subrip")], prefs, kept), [1, 3]);
  assert.deepEqual(autoStreams([audio, sub(2, "PGSSUB")], prefs, kept), [1, null]);
  const french = { Index: 1, Type: "Audio", Language: "fre" };
  const forced = { ...sub(2, "PGSSUB"), IsForced: true };
  assert.equal(autoSubtitle([french, forced], 1, prefs, {}), null);
  globalThis.JellyNative = {};
  assert.deepEqual(autoStreams([audio, sub(2, "PGSSUB")], prefs, kept), [1, 2]);
  assert.equal(autoSubtitle([french, forced], 1, prefs, {}), 2);
});

test("TV: what was chosen in the native player goes to the next episode and to the server", async () => {
  const { client, prefs } = server();
  const MediaStreams = [
    { Index: 1, Type: "Audio", Language: "fre" },
    { Index: 2, Type: "Audio", Language: "jpn" },
    { Index: 3, Type: "Subtitle", Codec: "PGSSUB", Language: "fre" },
  ];
  const item = { ...episode, Id: "e1", MediaSources: [{ Id: "m", MediaStreams }] };
  client.episodes = async () => [item, { ...episode, Id: "e2" }];
  client.mediaSegments = async () => [];
  let sent;
  globalThis.JellyNative = { play: (json) => (sent = JSON.parse(json)), showLoading() {} };
  const went = [];
  const app = { client, prefs: { lang: "vf", subtitles: "none" }, back: () => went.push("back"), playNext: (id, next, opts) => went.push([id, next, opts.kept]) };
  await playItem(app, item);
  assert.deepEqual([sent.audioIndex, sent.subtitleIndex], [1, null]);
  // the box follows the audio without knowing the rules
  assert.deepEqual(sent.audio.map((o) => [o.index, o.subtitleIndex]), [[1, null], [2, null]]);
  await jellyNativeDone({ itemId: "e1", ended: true, next: true, audioIndex: 2, subtitleIndex: 3 });
  const kept = { audio: { Language: "jpn" }, subtitle: { Language: "fre" } };
  assert.deepEqual(went, [["e1", "e2", kept]]);

  await playItem(app, item, { kept });
  assert.deepEqual([sent.audioIndex, sent.subtitleIndex], [2, 3]);
  await jellyNativeDone({ itemId: "e1", ended: false, subtitleIndex: null }); // turned off, then left
  assert.equal(went[1], "back");
  assert.deepEqual(JSON.parse(prefs().CustomPrefs.tracks), { ...kept, subtitle: null });
  delete globalThis.jellyNativeDone;
});
