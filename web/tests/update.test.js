// « Mettre à jour » of the TV app.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import { findUpdate, newerVersion, updateText } from "../js/update.js";

const sha256 = "ab".repeat(32);
const manifest = { versionCode: 10, versionName: "0.3.1", url: "http://ha:8123/local/tv.apk", sha256 };
const realFetch = globalThis.fetch;

afterEach(() => {
  delete globalThis.JellyNative;
  globalThis.fetch = realFetch;
});

/** The TV app in version 9, and what the server answers. */
function box(answer) {
  globalThis.JellyNative = { versionCode: () => 9 };
  const asked = [];
  globalThis.fetch = async (url) => {
    asked.push(url);
    if (answer instanceof Error) throw answer;
    return new Response(typeof answer === "string" ? answer : JSON.stringify(answer), { status: answer === "404" ? 404 : 200 });
  };
  return asked;
}

test("only a newer and complete announcement counts", () => {
  assert.equal(newerVersion(manifest, 9), manifest);
  assert.equal(newerVersion(manifest, 10), null);
  assert.equal(newerVersion(manifest, 11), null); // never back to an older version
  for (const bad of [null, {}, { ...manifest, sha256: "" }, { ...manifest, sha256: undefined }, { ...manifest, versionCode: "10" }, { ...manifest, url: 3 }])
    assert.equal(newerVersion(bad, 9), null);
});

test("asks the server next to the phone app", async () => {
  const asked = box(manifest);
  assert.equal((await findUpdate("http://srv:8096")).versionName, "0.3.1");
  assert.deepEqual(asked, ["http://srv:8096/jellyplayer/tv.json"]);
  box({ ...manifest, url: "tv.apk" });
  assert.equal((await findUpdate("http://srv:8096")).url, "http://srv:8096/jellyplayer/tv.apk");
});

test("« last version » is only said when the server answered", async () => {
  box({ ...manifest, versionCode: 9 });
  assert.equal(await findUpdate("http://srv"), null);
  for (const answer of ["404", "<html>", new TypeError("offline")]) {
    box(answer);
    assert.equal(await findUpdate("http://srv"), undefined);
  }
});

test("nothing is asked outside the TV app", async () => {
  const asked = box(manifest);
  delete globalThis.JellyNative;
  assert.equal(await findUpdate("http://srv"), undefined);
  assert.deepEqual(asked, []);
});

test("texts of the steps", () => {
  assert.equal(updateText({ state: "download", percent: 42 }), "Téléchargement… 42 %");
  assert.match(updateText({ state: "install" }), /Rouvre-le/);
  assert.equal(updateText({ state: "failed", message: "Mise à jour annulée." }), "Mise à jour annulée.");
  assert.ok(updateText({ state: "failed" }));
});
