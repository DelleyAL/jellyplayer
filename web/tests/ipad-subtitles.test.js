// Safari on iPad refuses a video that has an English <track> while it opens: they come later there.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

class FakeNode extends EventTarget {
  constructor(name = "") {
    super();
    Object.assign(this, { name, children: [], dataset: {}, style: {}, textContent: "" });
    this.classList = { add() {}, remove() {}, toggle() {}, contains: () => false };
    if (name === "track") this.track = { mode: "disabled" };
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
  remove() {}
  focus() {}
}

class FakeVideo extends FakeNode {
  currentTime = 0;
  videoWidth = 640;
  error = null;
  canPlayType = () => "probably";
  play = async () => {};
  pause() {}
  load() {}
  get textTracks() {
    return this.children.map((c) => c.track);
  }
  set src(_url) {
    this.tracksWhenOpened = this.children.length;
    queueMicrotask(() => this.dispatchEvent(new Event("loadedmetadata")));
  }
  at(...times) {
    for (const t of times) {
      this.currentTime = t;
      this.dispatchEvent(new Event("timeupdate"));
    }
  }
}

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
const device = (userAgent, maxTouchPoints) =>
  Object.defineProperty(globalThis, "navigator", { value: { userAgent, maxTouchPoints }, configurable: true });
const IPAD = ["Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/27.2 Safari/605.1.15", 5];
const IPHONE = ["Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X)", 5];

const { playItem } = await import("../js/player.js");

const subtitle = (Index, Language) => ({ Index, Type: "Subtitle", Codec: "subrip", Language, DeliveryMethod: "External", DeliveryUrl: `/${Index}.vtt` });
const SOURCE = {
  Id: "m",
  SupportsDirectPlay: true,
  MediaStreams: [subtitle(0, "fra"), { Index: 1, Type: "Video", Codec: "h264" }, { Index: 2, Type: "Audio", Language: "eng" }, subtitle(3, "eng")],
};
const ITEM = { Id: "i", Type: "Movie", Name: "Film", RunTimeTicks: 36e9, MediaSources: [SOURCE] };

async function start(t, startSeconds = 0, subtitleIndex = 3) {
  const client = {
    playbackInfo: async () => ({ PlaySessionId: "p", MediaSources: [SOURCE] }),
    streamUrl: () => "/original",
    absolute: (url) => url,
    mediaSegments: async () => [],
    reportStart: async () => {},
    reportProgress: async () => {},
    reportStopped: async () => {},
  };
  const app = { client, prefs: { lang: "vo", subtitles: "auto" }, back() {} };
  t.after(await playItem(app, ITEM, { startSeconds, subtitleIndex }));
}
const modes = () => video.children.map((c) => c.track.mode);

beforeEach(() => (page = new FakeNode("page")));

test("iPad: no subtitle while the video opens, all of them once it has played", async (t) => {
  device(...IPAD);
  await start(t);
  assert.equal(video.tracksWhenOpened, 0);
  video.at(0.25, 0.5, 0.75);
  assert.deepEqual(modes(), []);
  video.at(1, 1.25);
  assert.deepEqual(modes(), ["disabled", "showing"]);
  video.at(1.5, 1.75, 2, 2.25, 2.5);
  assert.equal(video.children.length, 2); // given once
});

test("iPad: resumed, or moved to another place, the video must still have played", async (t) => {
  device(...IPAD);
  await start(t, 600);
  video.at(600, 900, 30);
  assert.deepEqual(modes(), []);
  video.at(30.5, 31, 31.5);
  assert.deepEqual(modes(), ["disabled", "showing"]);
});

test("iPad: a subtitle the browser turns on by itself goes away", async (t) => {
  device(...IPAD);
  await start(t, 0, null);
  video.at(0.5, 1);
  video.children[0].track.mode = "showing"; // the browser's choice
  await new Promise((resolve) => setTimeout(resolve, 150));
  assert.deepEqual(modes(), ["disabled", "disabled"]);
});

test("iPhone: one subtitle per language, and the parts in another language with French audio", async (t) => {
  device(...IPHONE);
  const before = SOURCE.MediaStreams;
  t.after(() => (SOURCE.MediaStreams = before));
  SOURCE.MediaStreams = [{ Index: 2, Type: "Audio", Language: "fre" }, { ...subtitle(3, "fre"), IsForced: true }, subtitle(4, "fre"), { ...subtitle(5, "fre"), IsHearingImpaired: true }];
  await start(t);
  assert.deepEqual(modes(), ["showing", "disabled"]); // #3 and #4, not #5
});

test("iPhone: the subtitles are there from the start", async (t) => {
  device(...IPHONE);
  await start(t);
  assert.equal(video.tracksWhenOpened, 2);
  assert.deepEqual(modes(), ["disabled", "showing"]);
});
