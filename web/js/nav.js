// Remote-control / keyboard navigation (TV boxes, iPad keyboard): arrows move the focus
// to the nearest focusable element in that direction, OK/Enter clicks, Back goes back.

const FOCUSABLE = "a[href], button:not([disabled]), input, select, [tabindex='0']";

function visible(el) {
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
}

function candidates(root) {
  return [...root.querySelectorAll(FOCUSABLE)].filter(visible);
}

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

/** Shows the focused element. On TV its line is centred on the screen; the page and the row
 *  are scrolled apart, since old WebViews drop one of two nested smooth scrolls. */
function reveal(el) {
  if (!document.body.classList.contains("tv") || el.closest(".modal")) {
    el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
    return;
  }
  const r = el.getBoundingClientRect();
  window.scrollTo({ top: Math.max(0, scrollY + r.top + r.height / 2 - innerHeight / 2), behavior: "smooth" });
  const track = el.closest(".row-track, .tabs, .topbar");
  if (!track) return;
  const t = track.getBoundingClientRect();
  const margin = 64; // same as --pad on TV
  let dx = 0;
  if (r.left < t.left + margin) dx = r.left - t.left - margin;
  else if (r.right > t.right - margin) dx = r.right - t.right + margin;
  if (dx) track.scrollTo({ left: track.scrollLeft + dx, behavior: "smooth" });
}

const KEYS = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };

/** `root` holds everything reachable, `start` where the focus begins when nothing has it. */
export function installNav({ onBack, root = () => document.querySelector("#page") || document.body, start = root }) {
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
    if (!active || active === document.body || !scope.contains(active)) {
      const first = scope === root() ? candidates(start() || scope)[0] : null;
      (first || list[0]).focus();
      return;
    }
    const from = active.getBoundingClientRect();
    let best = null;
    let bestD = Infinity;
    for (const el of list) {
      if (el === active) continue;
      if ((dir === "left" || dir === "right") && !sameLine(from, el.getBoundingClientRect())) continue;
      const d = directionalDistance(from, el.getBoundingClientRect(), dir);
      if (d < bestD) {
        bestD = d;
        best = el;
      }
    }
    if (best) {
      best.focus({ preventScroll: true });
      reveal(best);
    }
  });
}
