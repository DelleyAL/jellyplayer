// What the player tries when the browser refuses the file: the video copied, then converted.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

/** The little of the DOM that the player needs. */
class FakeNode extends EventTarget {
  constructor(name = "") {
    super();
    Object.assign(this, { name, children: [], dataset: {}, style: {}, textContent: "" });
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
  }
  append(...nodes) {
    this.children.push(...nodes);
  }
  replaceChildren(...nodes) {
    this.children = nodes;
  }
  setAttribute() {}
  removeAttribute() {}
  querySelector = () => null;
  querySelectorAll = () => [];
  remove() {}
  focus() {}
}

/** A <video> that reads only what `reads(url)` accepts: "yes", "sound" (no picture), or an error code. */
class FakeVideo extends FakeNode {
  currentTime = 0;
  videoWidth = 0;
  paused = false;
  error = null;
  textTracks = [];
  opened = [];
  canPlayType = () => "probably";
  play = async () => {};
  pause() {}
  load() {}
  set src(url) {
    this.opened.push(url);
    const answer = reads(url);
    this.currentTime = 0;
    this.videoWidth = answer === "yes" ? 640 : 0;
    this.error = typeof answer === "number" ? { code: answer } : null;
    queueMicrotask(() => this.dispatchEvent(new Event(this.error ? "error" : "loadedmetadata")));
  }
  /** Plays up to `seconds`. */
  reach(seconds) {
    this.currentTime = seconds;
    this.dispatchEvent(new Event("timeupdate"));
  }
}

let reads;
let video;
let page;
globalThis.Node = FakeNode;
globalThis.window = new EventTarget();
globalThis.document = {
  body: new FakeNode("body"),
  querySelector: () => page,
  createTextNode: (text) => Object.assign(new FakeNode("#text"), { textContent: text }),
  createElement: (name) => (name === "video" ? (video = new FakeVideo(name)) : new FakeNode(name)),
};

const { playItem } = await import("../js/player.js");

const ITEM = {
  Id: "i",
  Type: "Movie",
  Name: "Film",
  RunTimeTicks: 36e9,
  MediaSources: [{ Id: "m", MediaStreams: [{ Index: 0, Type: "Video", Codec: "hevc" }, { Index: 1, Type: "Audio", Language: "fre" }] }],
};

/** Starts the film at 100 s on a server that gives the original file when it may; `container`:
 *  "mkv" is never read as it is. */
async function start(t, container = "mp4") {
  const asked = [];
  const stopped = [];
  const client = {
    playbackInfo: async (_id, o) => {
      asked.push(o.copyVideo ? (o.directPlay ? "direct" : "copy") : "convert");
      const original = o.directPlay && container === "mp4";
      const source = { ...ITEM.MediaSources[0], SupportsDirectPlay: original };
      if (!original) source.TranscodingUrl = `/${o.copyVideo ? "copy" : "convert"}?AudioStreamIndex=1`;
      return { PlaySessionId: `p${asked.length}`, MediaSources: [source] };
    },
    streamUrl: () => "/original",
    absolute: (url) => url,
    mediaSegments: async () => [],
    reportStart: async (s) => (client.started = s),
    reportProgress: async () => {},
    reportStopped: async (s) => stopped.push([s.playSessionId, s.positionTicks / 1e7]),
  };
  const stop = await playItem({ client, prefs: { lang: "vf", subtitles: "none" }, back() {} }, ITEM, { startSeconds: 100 });
  t.after(stop);
  return { client, asked, stopped, status: () => page.children[0].children.find((c) => c.textContent)?.textContent };
}
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));

beforeEach(() => (page = new FakeNode("page")));

test("a file the browser reads is never converted", async (t) => {
  reads = () => "yes";
  const { client, asked } = await start(t);
  video.reach(102);
  await settle();
  assert.deepEqual(asked, ["direct"]);
  assert.equal(client.started.playMethod, "DirectPlay");
  assert.equal(video.currentTime, 102);
});

test("original file refused: the video is copied first", async (t) => {
  reads = (url) => (url === "/original" ? 4 : "yes");
  const { client, asked } = await start(t);
  assert.deepEqual(asked, ["direct", "copy"]);
  assert.notEqual(client.started.playMethod, "Transcode");
  assert.equal(video.currentTime, 100);
});

test("copied video refused: converted, and the stream refused is given up where the film was", async (t) => {
  reads = (url) => (url.startsWith("/convert") ? "yes" : 4);
  const { client, asked, stopped } = await start(t, "mkv");
  assert.deepEqual(asked, ["direct", "convert"]);
  assert.deepEqual(stopped, [["p1", 100]]);
  assert.equal(client.started.playMethod, "Transcode");
  assert.equal(client.started.playSessionId, "p2");
});

test("sound without picture, then an error while playing: goes on from there", async (t) => {
  reads = (url) => (url === "/original" ? "sound" : "yes");
  const { asked } = await start(t);
  video.reach(101.5);
  await settle();
  assert.deepEqual(asked, ["direct", "copy"]);
  assert.equal(video.currentTime, 101.5);
  video.currentTime = 150;
  video.error = { code: 3 };
  video.dispatchEvent(new Event("error"));
  await settle();
  assert.deepEqual(asked, ["direct", "copy", "convert"]);
  assert.equal(video.currentTime, 150);
});

test("nothing works: the message, and the resume position is kept", async (t) => {
  reads = () => 4;
  const { asked, stopped, status } = await start(t);
  assert.deepEqual(asked, ["direct", "copy", "convert"]);
  assert.equal(status(), "Lecture impossible dans ce navigateur");
  window.dispatchEvent(new Event("pagehide")); // the page is left
  await settle();
  assert.deepEqual(stopped.at(-1), ["p3", 100]);
});

test("a lost connection converts nothing", async (t) => {
  reads = () => 2;
  const { asked } = await start(t);
  assert.deepEqual(asked, ["direct"]);
});
