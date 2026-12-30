// Several people on one device.
import assert from "node:assert/strict";
import { test } from "node:test";

import { colorOf, deviceIdFor, expire, forget, initial, openState, pick, readCode, remember, several, showCode, signedIn } from "../js/profiles.js";

const URL = "http://srv";
const who = (n, more) => ({ serverUrl: URL, deviceId: `dev-${n}`, token: `tok-${n}`, userId: `id-${n}`, userName: n, image: null, ...more });
const family = () => {
  const s = openState({});
  signedIn(s, who("Sam"));
  signedIn(s, who("Noé"));
  return s;
};

test("the state saved before the profiles becomes the first one, untouched", () => {
  const old = { serverUrl: URL, token: "t", userId: "u", userName: "Sam", deviceId: "d", serverName: "nas", prefs: { lang: "vo", videoMode: 2, home: [{ id: "resume", on: true }] } };
  const s = openState(structuredClone(old));
  for (const k of ["serverUrl", "token", "userId", "userName", "deviceId", "serverName"]) assert.equal(s[k], old[k]);
  assert.deepEqual(s.prefs, { lang: "vo", subtitles: "auto", videoMode: 2, beta: false, home: [{ id: "resume", on: true }] });
  assert.equal(s.profiles.length, 1);
  assert.equal(several(s), false); // nothing asked at the start
  assert.deepEqual(openState(structuredClone(s)), s); // reading again changes nothing
});

test("damaged states never stop the app", () => {
  for (const raw of [null, undefined, [], "x", 3, { profiles: "x" }, { profiles: [null, 3, {}, { userId: "u" }] }, { prefs: null }]) {
    const s = openState(raw);
    assert.deepEqual(s.profiles, []);
    assert.ok(s.deviceId);
    assert.equal(s.prefs.lang, "vf");
  }
});

test("each person keeps their session and choices", () => {
  const s = family();
  assert.equal(s.userName, "Noé");
  s.prefs.lang = "vo";
  s.prefs.home = [{ id: "nextup", on: false }];
  assert.ok(pick(s, "id-Sam"));
  assert.deepEqual([s.token, s.deviceId, s.userName, s.prefs.lang, s.prefs.home], ["tok-Sam", "dev-Sam", "Sam", "vf", undefined]);
  assert.ok(pick(s, "id-Noé"));
  assert.deepEqual([s.token, s.deviceId, s.prefs.lang, s.prefs.home], ["tok-Noé", "dev-Noé", "vo", [{ id: "nextup", on: false }]]);
  assert.equal(pick(s, "nobody"), false);
  assert.equal(s.userName, "Noé");
});

test("the video player's mode belongs to the screen", () => {
  const s = family();
  s.prefs.videoMode = 1;
  pick(s, "id-Sam");
  assert.equal(s.prefs.videoMode, 1);
  s.prefs.videoMode = 0;
  pick(s, "id-Noé");
  assert.equal(s.prefs.videoMode, 0);
});

test("changing a choice of one person never touches the other", () => {
  const s = family();
  const other = JSON.stringify(s.profiles[0]);
  s.prefs.lang = "vo";
  remember(s);
  assert.equal(JSON.stringify(s.profiles[0]), other);
  assert.equal(s.profiles[1].prefs.lang, "vo");
});

test("signing in again replaces the session, and tells which one to close", () => {
  const s = family();
  s.prefs.lang = "vo";
  assert.equal(signedIn(s, who("Noé", { token: "new", deviceId: "dev-new" })).token, "tok-Noé");
  assert.deepEqual([s.profiles.length, s.token, s.prefs.lang], [2, "new", "vo"]);
  assert.equal(signedIn(s, who("Noé", { token: "newer", deviceId: "dev-new" })), null); // same device id: the server did it
});

test("the first sign-in keeps the device's choices, the next ones start fresh", () => {
  const s = openState({ prefs: { lang: "vo" } });
  signedIn(s, who("Sam"));
  assert.equal(s.prefs.lang, "vo");
  signedIn(s, who("Noé"));
  assert.equal(s.prefs.lang, "vf");
});

test("leaving: only that person goes", () => {
  const s = family();
  forget(s);
  assert.deepEqual([s.token, s.userId, s.userName, s.profiles.map((p) => p.userName)], [null, null, null, ["Sam"]]);
  assert.deepEqual(openState(structuredClone(s)).profiles.map((p) => p.userName), ["Sam"]);
  pick(s, "id-Sam");
  forget(s);
  assert.deepEqual([s.profiles, s.userName, s.serverUrl], [[], "Sam", URL]); // the form is filled in for the next time
});

test("an expired session keeps the person and their choices", () => {
  const s = family();
  s.prefs.lang = "vo";
  expire(s);
  assert.deepEqual([s.profiles.length, s.profiles[1].token, s.profiles[1].prefs.lang], [2, null, "vo"]);
  assert.equal(signedIn(s, who("Noé", { token: "again" })), null);
  assert.equal(s.prefs.lang, "vo");
});

test("no two people share a device id", () => {
  const first = openState({});
  assert.equal(deviceIdFor(first, "Sam"), first.deviceId);
  const s = family();
  assert.equal(deviceIdFor(s, " noé "), "dev-Noé"); // same person again
  const ids = [deviceIdFor(s, "Tom"), deviceIdFor(s, ""), deviceIdFor(s)];
  assert.equal(new Set([...ids, "dev-Sam", "dev-Noé"]).size, 5);
});

test("circle and code", () => {
  const s = family();
  assert.notEqual(colorOf(s, "id-Sam"), colorOf(s, "id-Noé"));
  assert.ok(colorOf(s, "nobody"));
  assert.deepEqual(["noé", " émile", "", null, "🐱 chat"].map(initial), ["N", "É", "?", "?", "🐱"]);
  assert.equal(showCode("123456"), "123 456");
  assert.equal(showCode("1234"), "1234");
  assert.equal(readCode(" 123 456 "), "123456");
});
