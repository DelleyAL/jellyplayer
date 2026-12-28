// Banner at the top of the home page.

import { playTitle } from "./actions.js";
import { itemTint, resumeSeconds } from "./labels.js";
import { native } from "./player.js";
import { app, focusFirst, setTint } from "./state.js";
import { h, lazyImg, metaRow } from "./ui.js";

const HERO_EVERY_MS = 8000;

const POSTERS_KEY = "jellyplayer.posters"; // item id -> text-free poster, "" when none
let posters = {};
try {
  posters = JSON.parse(localStorage.getItem(POSTERS_KEY) || "{}");
} catch {
  posters = {};
}

/** Text-free poster of a title (the server asks TMDB), "" when there is none. */
async function cleanPoster(id) {
  if (posters[id] !== undefined) return posters[id];
  const late = new Promise((r) => setTimeout(() => r(undefined), 2500));
  const url = await Promise.race([app.client.cleanPoster(id).then((u) => u || ""), late]).catch(() => undefined);
  if (url === undefined) return ""; // slow or failed: ask again next time
  posters[id] = url;
  try {
    localStorage.setItem(POSTERS_KEY, JSON.stringify(posters));
  } catch {
    /* storage full: only this session */
  }
  return url;
}

export function heroBanner(items) {
  if (!items.length) return null;
  let i = 0;
  let timer = null;
  let turn = 0;
  const bg = h("div.hero-bg");
  const info = h("div.hero-info");
  const dots = h("div.hero-dots");
  const el = h("section.hero", bg, h("div.hero-shade"), info, dots);
  // Phone held upright: a tall poster without any text, the title written under it. The
  // server's own poster (title printed on it) is the fallback, then without our title.
  const tall = matchMedia("(max-width: 700px) and (orientation: portrait)").matches;
  const backdropOf = (it) => {
    const id = it.BackdropImageTags?.length ? it.Id : it.ParentBackdropItemId;
    const tag = it.BackdropImageTags?.[0] || it.ParentBackdropImageTags?.[0];
    return { url: app.client.imageUrl(id, "Backdrop", { tag, maxWidth: tall ? 1280 : 1920 }), printed: false };
  };
  const ownPoster = (it) => {
    const [id, tag] = it.Type === "Episode" ? [it.SeriesId, it.SeriesPrimaryImageTag] : [it.Id, it.ImageTags?.Primary];
    return id && tag ? { url: app.client.imageUrl(id, "Primary", { tag, maxHeight: 1400 }), printed: true } : null;
  };
  const picture = async (it) => {
    if (!tall) return backdropOf(it);
    const url = await cleanPoster(it.Type === "Episode" ? it.SeriesId : it.Id);
    return url ? { url, printed: false } : ownPoster(it) || backdropOf(it);
  };
  const logoUrl = (it) => {
    const logoId = it.ImageTags?.Logo ? it.Id : it.ParentLogoItemId;
    const logoTag = it.ImageTags?.Logo || it.ParentLogoImageTag;
    return logoId && logoTag ? app.client.imageUrl(logoId, "Logo", { tag: logoTag, maxWidth: 600 }) : null;
  };
  const pictures = items.map(picture);
  const preloaded = [];
  // Load every picture once at the start, so swiping never waits for the network.
  const preload = () =>
    items.forEach((it, n) =>
      pictures[n].then((p) => {
        for (const url of [p.url, tall ? null : logoUrl(it)]) {
          if (!url) continue;
          const im = new Image();
          im.decoding = "async";
          im.src = url;
          preloaded.push(im);
        }
      }),
    );
  const openItem = (it) => app.open(it.Type === "Episode" ? { Id: it.SeriesId, Type: "Series" } : it);
  const show = async (n) => {
    i = (n + items.length) % items.length;
    const mine = ++turn;
    const it = items[i];
    let p = await pictures[i];
    if (mine !== turn) return; // swiped again meanwhile
    const draw = (pic) => {
      const img = lazyImg(pic.url);
      img.loading = "eager";
      img.addEventListener("error", () => {
        const own = pic.printed ? null : tall ? ownPoster(it) : null;
        if (own && mine === turn) {
          pictures[items.indexOf(it)] = Promise.resolve(own);
          text(own);
          draw(own);
        }
      });
      bg.append(img);
      while (bg.children.length > 2) bg.firstChild.remove();
    };
    const name = it.Type === "Episode" ? it.SeriesName : it.Name;
    const text = (pic) => {
      const logo = tall ? null : logoUrl(it);
      const resume = resumeSeconds(it) > 0;
      info.replaceChildren(
        ...[
          pic.printed ? null : logo ? h("img.hero-logo", { src: logo, alt: name }) : h("h1", name),
          metaRow(it),
          h("p.hero-overview", it.Overview || ""),
          tall
            ? null
            : h(
                "div.buttons",
                h("button.primary", { on: { click: () => playTitle(it) } }, resume ? "▶ Reprendre" : "▶ Lire"),
                h("button", { on: { click: () => openItem(it) } }, "Plus d'infos"),
              ),
        ].filter(Boolean),
      );
      // TV: the remote starts on « Reprendre », unless it is already somewhere.
      if (native() && el.isConnected && document.activeElement === document.body && scrollY < 100) focusFirst(info);
    };
    text(p);
    draw(p);
    if (el.isConnected) setTint(itemTint(it));
    const onDot = dots.contains(document.activeElement);
    dots.replaceChildren(
      ...items.map((_, k) => h("button.dot", { class: k === i ? "on" : undefined, "aria-label": `Élément ${k + 1}`, on: { click: (ev) => { ev.stopPropagation(); restart(k); } } })),
    );
    if (onDot) dots.children[i].focus({ preventScroll: true });
  };
  const resume = () => {
    clearInterval(timer);
    timer = setInterval(() => (document.contains(el) ? show(i + 1) : clearInterval(timer)), HERO_EVERY_MS);
  };
  const restart = (n) => {
    show(n);
    resume();
  };
  if (tall) el.addEventListener("click", () => openItem(items[i]));
  el.addEventListener("mouseenter", () => clearInterval(timer));
  el.addEventListener("mouseleave", resume);
  el.addEventListener("focusin", () => clearInterval(timer));
  el.addEventListener("focusout", resume);

  // Swipe (iPhone / iPad): left = next, right = previous. Nothing moves with the finger:
  // the new picture fades in. A mostly vertical move is left to the page scroll.
  let touch = null;
  el.addEventListener("touchstart", (ev) => {
    const t = ev.touches[0];
    touch = { x: t.clientX, y: t.clientY, horizontal: null };
    clearInterval(timer);
  }, { passive: true });
  el.addEventListener("touchmove", (ev) => {
    if (!touch) return;
    const t = ev.touches[0];
    const dx = t.clientX - touch.x;
    const dy = t.clientY - touch.y;
    if (touch.horizontal === null && Math.hypot(dx, dy) > 8) touch.horizontal = Math.abs(dx) > Math.abs(dy);
  }, { passive: true });
  const endTouch = (ev) => {
    if (!touch) return;
    const t = ev.changedTouches[0];
    const dx = t ? t.clientX - touch.x : 0;
    const swiped = touch.horizontal && Math.abs(dx) > 50;
    touch = null;
    if (swiped) restart(dx < 0 ? i + 1 : i - 1);
    else resume(); // a tap: leave everything in place so the click still happens
  };
  el.addEventListener("touchend", endTouch);
  el.addEventListener("touchcancel", endTouch);
  setTimeout(() => restart(0)); // once in the page, for the background colour
  setTimeout(preload, 300); // after the first picture, which matters most
  return el;
}
