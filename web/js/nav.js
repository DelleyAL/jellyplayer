// Remote-control / keyboard navigation (TV boxes, iPad keyboard): arrows move the focus
// to the nearest focusable element in that direction, OK/Enter clicks, Back goes back.

const FOCUSABLE = "a[href], button:not([disabled]), input, select, [tabindex='0']";

const shown = (el) => getComputedStyle(el).visibility !== "hidden"; // slow: asked last

/** Everything the remote can reach in `root`, with its place: [element, rect]. Measured once
 *  per press: a home page has more than a hundred cards. */
function candidates(root) {
  const all = [...root.querySelectorAll(FOCUSABLE)].map((el) => [el, el.getBoundingClientRect()]);
  return all.filter(([, r]) => r.width > 0 && r.height > 0);
}

const firstOf = (list) => (list.find(([el]) => shown(el)) || [])[0];

/** Distance from rect `a` to rect `b` going `dir`, Infinity if `b` is not that way.
 *  Up and down leave the line: a neighbour whose middle is within `a`'s height does not count
 *  (the focused button is a little larger, so its middle is never exactly its neighbour's). */
export function directionalDistance(a, b, dir) {
  const ac = { x: a.left + a.width / 2, y: a.top + a.height / 2 };
  const bc = { x: b.left + b.width / 2, y: b.top + b.height / 2 };
  let main;
  let cross;
  switch (dir) {
    case "left":
      main = a.left - (b.left + b.width);
      cross = Math.abs(ac.y - bc.y);
      if (bc.x >= ac.x) return Infinity;
      break;
    case "right":
      main = b.left - (a.left + a.width);
      cross = Math.abs(ac.y - bc.y);
      if (bc.x <= ac.x) return Infinity;
      break;
    case "up":
      main = a.top - (b.top + b.height);
      cross = Math.abs(ac.x - bc.x);
      if (bc.y >= a.top) return Infinity;
      break;
    default:
      main = b.top - (a.top + a.height);
      cross = Math.abs(ac.x - bc.x);
      if (bc.y <= a.top + a.height) return Infinity;
  }
  // Overlapping edges count as touching; sideways offset weighs more than distance so a
  // row's neighbour wins over a closer card in the next row.
  return Math.max(main, 0) + cross * 2;
}

/** Do the rects overlap vertically? ←/→ stay on their line (no jump from a row to the bar). */
export function sameLine(a, b) {
  return a.top < b.top + b.height && b.top < a.top + a.height;
}

/** Where the remote goes from rect `from`: the nearest of `list` ([element, rect]) in direction
 *  `dir`, or null. Up and down never jump over what lies straight in the way: the middle of a
 *  small button can be far from the middle of a wide field, and a button further down nearer. */
export function nextTo(from, list, dir, usable = () => true) {
  const sideways = dir === "left" || dir === "right";
  const near = list
    .filter(([, r]) => !sideways || sameLine(from, r))
    .map((c) => [directionalDistance(from, c[1], dir), c])
    .filter(([d]) => d < Infinity)
    .sort((a, b) => a[0] - b[0])
    .map(([, c]) => c);
  let best = near.find(([el]) => usable(el)) || null;
  if (!best || sideways) return best;
  const inTheWay = ([el, r]) => {
    const passed = dir === "down" ? r.top + r.height <= best[1].top : r.top >= best[1].top + best[1].height;
    return passed && r.left < from.left + from.width && from.left < r.left + r.width && usable(el);
  };
  for (let c = near.find(inTheWay); c; c = near.find(inTheWay)) best = c;
  return best;
}

// TV: one continuous movement follows the remote, a press only changes where it goes. The
// browser's own smooth scroll starts again at each press, and on a slow box from a position
// already out of date: the picture jumped backwards.
const PULL = 16; // per second; higher = faster

/** Next [position, speed] towards `goal` after `dt` seconds: keeps its speed from one goal to
 *  the next, never passes the goal, never goes the wrong way. */
export function glide(at, speed, goal, dt) {
  const gap = at - goal;
  if (speed * gap > 0) speed = 0; // the other way: turn at once
  const fade = Math.exp(-PULL * dt);
  const push = (speed + PULL * gap) * dt;
  const left = (gap + push) * fade;
  if (Math.abs(left) < 0.5 || left * gap < 0) return [goal, 0];
  return [goal + left, (speed - PULL * push) * fade];
}

const between = (v, max) => Math.round(Math.min(Math.max(v, 0), Math.max(max, 0)));

/** The line of the focused element in the middle of the screen. */
const pageMove = {
  read: () => scrollY,
  write: (v) => window.scrollTo(0, v),
  goal: (el) => {
    const r = el.getBoundingClientRect();
    return between(scrollY + r.top + r.height / 2 - innerHeight / 2, document.documentElement.scrollHeight - innerHeight);
  },
};

/** The focused card inside its row. */
const trackMove = (track) => ({
  read: () => track.scrollLeft,
  write: (v) => (track.scrollLeft = v),
  goal: (el) => {
    const r = el.getBoundingClientRect();
    const t = track.getBoundingClientRect();
    const margin = 64; // same as --pad on TV
    let dx = 0;
    if (r.left < t.left + margin) dx = r.left - t.left - margin;
    else if (r.right > t.right - margin) dx = r.right - t.right + margin;
    return between(track.scrollLeft + dx, track.scrollWidth - track.clientWidth);
  },
});

const moves = new Map(); // what scrolls (the page, a row) → its movement
let lastFrame = 0;

function follow(box, how, el) {
  const m = moves.get(box);
  if (m) return void (m.el = el);
  if (!moves.size) {
    lastFrame = performance.now();
    requestAnimationFrame(frame);
  }
  moves.set(box, { ...how, el, at: how.read(), speed: 0 });
}

function frame(now) {
  const dt = Math.min(Math.max(now - lastFrame, 1), 64) / 1000;
  lastFrame = now;
  const steps = [];
  for (const [box, m] of moves) {
    if (!m.el.isConnected) {
      moves.delete(box); // another page meanwhile
      continue;
    }
    const real = m.read();
    if (Math.abs(real - m.at) > 2) m.at = real; // a row above has just grown
    const goal = m.goal(m.el);
    [m.at, m.speed] = glide(m.at, m.speed, goal, dt);
    steps.push(m);
    if (m.at === goal) moves.delete(box);
  }
  for (const m of steps) m.write(m.at); // after every measure: one layout per frame
  if (moves.size) requestAnimationFrame(frame);
}

/** Shows the focused element. On TV its line is centred on the screen. */
function reveal(el) {
  if (!document.body.classList.contains("tv") || el.closest(".modal")) {
    el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
    return;
  }
  follow(window, pageMove, el);
  const track = el.closest(".row-track, .tabs, .topbar");
  if (track) follow(track, trackMove(track), el);
}

const KEYS = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };

/** TV: the keyboard opens with OK only. Opened by the focus, it kept the arrows for itself. A
 *  field is read-only until OK; Android then opens its keyboard by itself. */
export function keyboardOnOk(doc = document) {
  const isField = (el) => el?.tagName === "INPUT";
  doc.addEventListener("focusin", ({ target, relatedTarget: from }) => {
    // From a field being typed in: its keyboard went on to the next one and stays open.
    if (isField(target)) target.readOnly = !(isField(from) && !from.readOnly);
  });
  doc.addEventListener("keydown", (ev) => {
    const el = ev.target;
    if (!isField(el)) return;
    if (ev.key === "ArrowUp" || ev.key === "ArrowDown") el.readOnly = true; // the keyboard is closed
    if (ev.key !== "Enter") return;
    const fields = [...(el.form?.elements || [])].filter(isField);
    const next = fields[fields.indexOf(el) + 1];
    if (!el.readOnly && !next) return void (el.readOnly = true); // done typing: the page acts
    ev.preventDefault(); // a form is sent from its last field only
    ev.stopPropagation();
    if (el.readOnly) el.readOnly = false;
    else next.focus();
  }, true);
}

/** `root` holds everything reachable, `start` where the focus begins when nothing has it. */
export function installNav({ onBack, root = () => document.querySelector("#page") || document.body, start = root }) {
  // Where the focus was, in the page: its row may disappear (empty once loaded).
  let place = null;
  document.addEventListener("keydown", (ev) => {
    const dir = KEYS[ev.key];
    const active = document.activeElement;
    const typing = active && (active.tagName === "INPUT" || active.tagName === "SELECT");
    if (ev.key === "Escape" || ev.key === "GoBack" || ev.key === "BrowserBack" || (ev.key === "Backspace" && !typing)) {
      if (onBack && onBack()) ev.preventDefault();
      return;
    }
    if (!dir) return;
    if (typing && (dir === "left" || dir === "right")) return;
    if (active && active.closest("[data-own-keys]")) return; // the player handles its keys
    const scope = document.querySelector(".modal") || root();
    const list = candidates(scope);
    if (!list.length) return;
    ev.preventDefault();
    const lost = !active || active === document.body || !scope.contains(active);
    const here = lost && scope === root() && place && place.page === location.hash && scrollY > 0;
    if (lost && !here) {
      const first = scope === root() ? firstOf(candidates(start() || scope)) : null;
      (first || firstOf(list))?.focus();
      return;
    }
    const from = here ? { ...place, top: place.top - scrollY } : active.getBoundingClientRect();
    const best = nextTo(from, list.filter(([el]) => el !== active), dir, shown);
    if (!best) return;
    const [el, r] = best;
    place = { page: location.hash, left: r.left, top: r.top + scrollY, width: r.width, height: r.height };
    el.focus({ preventScroll: true });
    reveal(el);
  });
}
