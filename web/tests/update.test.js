// « Mettre à jour » of the TV app.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const { store } = await import("../js/state.js");
const { findUpdate, readRelease, updateText } = await import("../js/update.js");

const RELEASES = "https://api.github.com/repos/DelleyAL/jellyplayer/releases";
const sha256 = "ab".repeat(32);
const release = (build, prerelease = false) => ({
  tag_name: `v0.5.${build}`, prerelease, body: "- Nouveau\n",
  assets: [{ name: "other.zip" }, { name: "JellyPlayer-TV.apk", digest: `sha256:${sha256}`, browser_download_url: `https://github.example/${build}.apk` }],
});
const realFetch = globalThis.fetch;

afterEach(() => {
  delete globalThis.JellyNative;
  globalThis.fetch = realFetch;
  store.prefs.beta = false;
});

/** The TV app in version 9, and what GitHub answers. */
function box(answer) {
  globalThis.JellyNative = { versionCode: () => 9 };
  const asked = [];
  globalThis.fetch = async (url) => {
    asked.push(url);
    if (answer instanceof Error) throw answer;
    if (typeof answer === "number") return new Response("{}", { status: answer });
    return new Response(typeof answer === "string" ? answer : JSON.stringify(answer));
  };
  return asked;
}

test("only a complete release counts", () => {
  assert.deepEqual(readRelease(release(10, true)), {
    version: "0.5.10", build: 10, beta: true, notes: "- Nouveau", url: "https://github.example/10.apk", sha256,
  });
  for (const bad of [null, {}, { ...release(10), draft: true }, { ...release(10), assets: [] }, { ...release(10), tag_name: "nightly" },
    { ...release(10), assets: [{ name: "JellyPlayer-TV.apk" }] }])
    assert.equal(readRelease(bad), null);
});

test("stable versions by default, never back to an older one", async () => {
  const asked = box(release(10));
  assert.equal((await findUpdate()).version, "0.5.10");
  assert.deepEqual(asked, [`${RELEASES}/latest`]);
  for (const answer of [release(9), release(8), 404]) {
    box(answer);
    assert.equal(await findUpdate(), null);
  }
});

test("betas when asked for: the newest of both kinds", async () => {
  store.prefs.beta = true;
  const asked = box([release(10), release(12, true), release(11, true)]);
  assert.equal((await findUpdate()).build, 12);
  assert.deepEqual(asked, [`${RELEASES}?per_page=10`]);
  box([release(13), release(12, true)]);
  assert.equal((await findUpdate()).build, 13);
});

test("« last version » is only said when GitHub answered", async () => {
  for (const answer of [403, 500, "<html>", new TypeError("offline")]) {
    box(answer);
    assert.equal(await findUpdate(), undefined);
  }
});

test("nothing is asked outside the TV app", async () => {
  const asked = box(release(10));
  delete globalThis.JellyNative;
  assert.equal(await findUpdate(), undefined);
  assert.deepEqual(asked, []);
});

test("texts of the steps", () => {
  assert.equal(updateText({ state: "download", percent: 42 }), "Téléchargement… 42 %");
  assert.match(updateText({ state: "install" }), /Rouvre-le/);
  assert.equal(updateText({ state: "failed", message: "Mise à jour annulée." }), "Mise à jour annulée.");
  assert.ok(updateText({ state: "failed" }));
});
