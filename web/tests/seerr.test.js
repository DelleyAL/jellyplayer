// « Demandes »: the session with Seerr, and how each app reaches it.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";

import { guessAddress, nativeFetch, SeerrClient } from "../js/seerr.js";

/** Seerr with one user; `open` tells whether the browser's cookie is still good. */
function seerr({ rights = true } = {}) {
  const s = { open: false, codes: [], urls: [] };
  const me = { id: 1, permissions: 2, jellyfinUserId: "AB-CD" };
  const reply = (status, data) => ({ status, ok: status < 400, text: async () => (typeof data === "string" ? data : JSON.stringify(data)) });
  const fetchImpl = async (url, { method, body }) => {
    s.urls.push(`${method} ${url}`);
    if (url.includes("/status")) return reply(200, { version: "3.5.2" });
    if (url.endsWith("/initiate")) return reply(200, { code: "123456", secret: "s" });
    if (url.endsWith("/authenticate")) {
      assert.equal(JSON.parse(body).secret, "s");
      s.open = true;
      return reply(200, me);
    }
    if (!s.open) return reply(403, { status: 403, error: "no permission" });
    if (url.endsWith("/auth/me")) return reply(200, me);
    return rights ? reply(200, { pending: 3 }) : reply(403, { status: 403 });
  };
  s.client = new SeerrClient({ baseUrl: "/seerr/", fetchImpl });
  s.jellyfin = { userId: "abcd", approveCode: async (code, user) => s.codes.push(`${code} ${user}`) };
  s.signIns = () => s.urls.filter((u) => u.endsWith("/authenticate")).length;
  return s;
}

test("signs in without a password, then uses the same session", async () => {
  const s = seerr();
  assert.equal((await s.client.open(s.jellyfin)).id, 1);
  assert.deepEqual(s.codes, ["123456 abcd"]);
  await s.client.open(s.jellyfin);
  assert.equal(s.signIns(), 1);
  assert.equal(await s.client.waitingCount(), 3);
});

test("the session of somebody else is not used", async () => {
  const s = seerr();
  s.open = true;
  await s.client.open({ ...s.jellyfin, userId: "ffff" });
  assert.equal(s.signIns(), 1);
});

test("signs in again, once, when the session has ended", async () => {
  const s = seerr();
  await s.client.open(s.jellyfin);
  s.open = false;
  assert.deepEqual(await Promise.all([s.client.waitingCount(), s.client.waitingCount()]), [3, 3]);
  assert.equal(s.signIns(), 2);
});

test("a missing right is told, without signing in again", async () => {
  const s = seerr({ rights: false });
  await s.client.open(s.jellyfin);
  await assert.rejects(s.client.decide(1, true), /n'en a pas le droit/);
  assert.equal(s.signIns(), 1);
});

test("spaces are sent as Seerr wants them", async () => {
  const s = seerr();
  await s.client.open(s.jellyfin);
  await s.client.search("l'île & co");
  assert.equal(s.urls.at(-1), "GET /seerr/api/v1/search?query=l'%C3%AEle%20%26%20co&language=fr");
});

test("categories: the kind asked for, page after page", async () => {
  const urls = [];
  const client = new SeerrClient({ baseUrl: "/seerr", fetchImpl: async (url) => {
    urls.push(url.replace("/seerr/api/v1", ""));
    const data = { totalPages: 900, genre: { name: "Drame" }, results: [{ id: 1, mediaType: "movie" }, { id: 2, mediaType: "tv" }, { id: 3, mediaType: "person" }] };
    return { status: 200, ok: true, text: async () => JSON.stringify(url.includes("genreslider") ? [{ id: 18, name: "Drame" }] : data) };
  } });
  const series = await client.discover("trending/tv");
  assert.deepEqual([series.titles.map((t) => t.id), series.more], [[2], true]);
  assert.equal((await client.discover("tv/genre/18", 500)).more, false); // TMDB gives no more
  assert.equal((await client.discover("tv/genre/18")).name, "Séries · Drame");
  await client.tiles("genreslider/tv");
  await client.tiles("genreslider/tv");
  await client.discover("tv"); // not only French productions
  assert.equal(urls.pop(), "/discover/tv?page=1");
  assert.deepEqual(urls, ["/discover/trending?page=1&language=fr&mediaType=tv", "/discover/tv/genre/18?page=500&language=fr",
    "/discover/tv/genre/18?page=1&language=fr", "/discover/genreslider/tv?language=fr"]);
});

test("another site at this address is not taken for Seerr", async () => {
  const at = (status, text) => new SeerrClient({ baseUrl: "/seerr", fetchImpl: async () => ({ status, ok: status < 400, text: async () => text }) }).version();
  await assert.rejects(at(404, "<html>"), /pas à cette adresse/);
  await assert.rejects(at(200, "<html>"), /pas à cette adresse/); // a site that always shows its first page
  await assert.rejects(at(200, "{}"), /pas à cette adresse/);
  assert.equal(await at(200, '{"version":"3.5.2"}'), "3.5.2");
});

test("suggested address", () => {
  assert.equal(guessAddress("http://jellyfin.example.lan", false), "/seerr");
  assert.equal(guessAddress("http://jellyfin.example.lan", true), "http://seerr.example.lan");
  assert.equal(guessAddress("http://media.example.lan:8096", true), "http://media.example.lan:5055");
});

test("TV: the app asks, the answer comes back to the right question", async () => {
  const asked = [];
  const url = "http://seerr.example.lan";
  const client = new SeerrClient({ baseUrl: url, fetchImpl: nativeFetch({ seerr: (...a) => asked.push(a) }, url) });
  const [first, second, third] = [client.ask("GET", "/a"), client.ask("POST", "/b", { json: { x: 1 } }), client.ask("GET", "/c")];
  third.catch(() => {});
  assert.deepEqual(asked.map((a) => a.slice(1)), [
    [url, "GET", "/api/v1/a", ""], [url, "POST", "/api/v1/b", '{"x":1}'], [url, "GET", "/api/v1/c", ""]]);
  globalThis.jellySeerr(asked[1][0], 200, '{"n":2}');
  globalThis.jellySeerr(asked[0][0], 200, '{"n":1}');
  globalThis.jellySeerr(asked[2][0], 0, "");
  globalThis.jellySeerr(9999, 200, "{}"); // answered too late: ignored
  assert.deepEqual([await first, await second], [{ n: 1 }, { n: 2 }]);
  await assert.rejects(third, /ne répond pas/);
});

test("nothing that the browser of an older TV box does not know (Chrome 91)", () => {
  const dir = new URL("../js/", import.meta.url);
  for (const f of readdirSync(dir)) assert.doesNotMatch(readFileSync(new URL(f, dir), "utf8"), /\.at\(|structuredClone|Object\.hasOwn|\.findLast|\.toSorted/, f);
});
