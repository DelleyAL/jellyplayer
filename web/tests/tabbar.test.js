// The bottom bar: folded on a phone, never on an iPad, whichever way the screen changes.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

const clicks = [];
const media = [];
const classes = new Set();
const bar = {
  classList: {
    add: (c) => classes.add(c),
    remove: (c) => classes.delete(c),
    toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)),
  },
  contains: () => true,
};
globalThis.document = {
  addEventListener: (type, fn) => type === "click" && clicks.push(fn),
  querySelector: (s) => (s === ".tabbar" ? bar : null),
  querySelectorAll: () => [],
};
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
globalThis.addEventListener = globalThis.removeEventListener = () => {};
globalThis.scrollY = 0;
globalThis.location = { hash: "#/home", pathname: "/" };
globalThis.history = { pushState: (_state, _title, hash) => (location.hash = hash) };
globalThis.matchMedia = (query) => {
  const m = { query, matches: false, addEventListener: (_type, fn) => (m.changed = fn) };
  media.push(m);
  return m;
};

const { app } = await import("../js/state.js");
const { markNav } = await import("../js/shell.js");
app.route = markNav; // the page itself is not drawn here
const rule = media.find((m) => m.changed);

function screen(width, height) {
  const [, w, h] = /^\(min-width: (\d+)px\) and \(min-height: (\d+)px\)$/.exec(rule.query);
  const matches = width >= +w && height >= +h;
  if (matches === rule.matches) return; // as in a browser, told only when the answer changes
  rule.matches = matches;
  rule.changed();
}

function press(route) {
  const a = {
    dataset: { route },
    getAttribute: () => `#/${route}`,
    closest: () => (classes.has("mini") ? bar : null),
  };
  clicks[0]({ target: { closest: () => a }, preventDefault() {} });
}

const folded = () => classes.has("mini");

beforeEach(() => {
  location.hash = "#/home";
  screen(1194, 834);
  screen(390, 844);
});

test("the bar folds on phones and in a narrow Split View, not on an iPad", () => {
  for (const [w, h, expected] of [
    [1194, 834, false], [834, 1194, false], [744, 1133, false], [1133, 744, false],
    [390, 844, true], [844, 390, true], [956, 440, true], [375, 1024, true],
  ]) {
    screen(w, h);
    assert.equal(folded(), expected, `${w} x ${h}`);
  }
});

test("iPad: a press on a tab opens it at once and the bar stays open", () => {
  screen(1194, 834);
  press("libraries");
  assert.equal(location.hash, "#/libraries");
  assert.equal(folded(), false);
});

test("phone: the current tab opens the bar, a choice folds it", () => {
  press("home");
  assert.equal(location.hash, "#/home");
  assert.equal(folded(), false);
  press("libraries");
  assert.equal(location.hash, "#/libraries");
  assert.equal(folded(), true);
});

test("a bar opened on a narrow screen stays open once the screen is an iPad's", () => {
  press("home");
  screen(1194, 834);
  assert.equal(folded(), false);
  markNav(); // would fold a bar opened by hand
  assert.equal(folded(), false);
  screen(375, 1024);
  assert.equal(folded(), true);
});
