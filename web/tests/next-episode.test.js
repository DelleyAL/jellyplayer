// From one episode to the next: the page stays hidden on the TV, « Retour » shows the last episode.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

globalThis.document = { addEventListener() {}, querySelector: () => null };
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.location = { hash: "" };
globalThis.history = {
  pushState: (_state, _title, hash) => (location.hash = hash),
  replaceState: (_state, _title, hash) => (location.hash = hash),
};

const { app, returnFromPlayer, session } = await import("../js/state.js");
const { playItem } = await import("../js/player.js");
app.route = () => {};

/** What « Retour » shows when it finds the page `hash` under the player. */
function backTo(hash) {
  location.hash = hash;
  returnFromPlayer();
  return location.hash;
}

beforeEach(() => (session.followed = null));

test("« Retour » after several episodes shows the page of the last one", () => {
  app.playNext("e1", "e2", { startSeconds: 0 });
  app.playNext("e2", "e3", { startSeconds: 5 });
  assert.equal(location.hash, "#/play/e3");
  assert.deepEqual(session.pendingPlay, { startSeconds: 5 });
  assert.equal(backTo("#/item/e1"), "#/item/e3");
  assert.equal(backTo("#/item/e1"), "#/item/e1"); // once: later, that page is itself again
});

test("« Retour » to another page than the episode's leaves it as it is", () => {
  app.playNext("e1", "e2", {});
  assert.equal(backTo("#/home"), "#/home");
  assert.equal(backTo("#/item/e1"), "#/item/e1");
});

test("another playback starts again from its own page", () => {
  app.playNext("e1", "e2", {});
  app.playNext("f1", "f2", {});
  assert.equal(backTo("#/item/f1"), "#/item/f2");
});

test("TV: the page is hidden before the next episode, and « Retour » meanwhile opens no player", async (t) => {
  const calls = [];
  globalThis.JellyNative = { play: () => calls.push("play"), showLoading: (on) => calls.push(on) };
  t.after(() => {
    delete globalThis.JellyNative;
    delete globalThis.jellyNativeDone;
  });
  const episode = (Id) => ({ Id, Type: "Episode", SeriesId: "s", ParentIndexNumber: 1, MediaSources: [{ Id: "m" }] });
  let answer = Promise.resolve([]);
  const tv = {
    prefs: { lang: "vf", subtitles: "none" },
    client: {
      seriesTracks: async () => ({}),
      episodes: async () => [episode("e1"), episode("e2")],
      mediaSegments: () => answer,
    },
    back: () => calls.push("back"),
    playNext: (id, next) => calls.push([id, next]),
  };
  await playItem(tv, episode("e1"));
  await jellyNativeDone({ itemId: "e1", ended: true, next: true });
  assert.deepEqual(calls, ["play", true, ["e1", "e2"]]);

  let reply;
  answer = new Promise((resolve) => (reply = resolve));
  const opening = playItem(tv, episode("e2"));
  tv.stopPlayback(); // « Retour » while the server is still answering
  reply([]);
  await opening;
  assert.deepEqual(calls.filter((c) => c === "play"), ["play"]);
});
