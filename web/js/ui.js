// Small DOM helpers and the shared widgets (cards, rows, grids).

import {
  cardSubtitle, cardTitle, clockLabel, fmtRuntime, isFavorite, isPlayed, PERSON_TYPES, progress, ratingBadge, seriesYears, unplayedCount,
} from "./labels.js";

/** h("div.class#id", {attrs, on: {click}}, ...children) */
export function h(tag, attrs = {}, ...children) {
  if (attrs === null || typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs)) {
    children.unshift(attrs);
    attrs = {};
  }
  const [, name, rest] = /^([a-z0-9]+)(.*)$/i.exec(tag);
  const el = document.createElement(name);
  for (const m of rest.matchAll(/([.#])([\w-]+)/g)) {
    if (m[1] === ".") el.classList.add(m[2]);
    else el.id = m[2];
  }
  for (const [k, v] of Object.entries(attrs)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "on") for (const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
    else if (k === "class") el.classList.add(...String(v).split(/\s+/).filter(Boolean)); // keeps "div.a" classes
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k in el && k !== "list" && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

const KINDS = {
  poster: { w: 150, h: 225, img: "Primary" },
  thumb: { w: 280, h: 158, img: "Thumb" },
  person: { w: 110, h: 110, img: "Primary" },
};

/** Image of a card: [itemId, type, tag] following Jellyfin's fallbacks. */
export function imageRef(item, kind) {
  if (PERSON_TYPES.has(item.Type)) return item.PrimaryImageTag ? [item.Id, "Primary", item.PrimaryImageTag] : null;
  const tags = item.ImageTags || {};
  if (kind === "thumb") {
    if (item.Type === "Episode" && tags.Primary) return [item.Id, "Primary", tags.Primary];
    if (tags.Thumb) return [item.Id, "Thumb", tags.Thumb];
    if (item.ParentThumbItemId && item.ParentThumbImageTag) return [item.ParentThumbItemId, "Thumb", item.ParentThumbImageTag];
    if (item.BackdropImageTags?.length) return [item.Id, "Backdrop", item.BackdropImageTags[0]];
    if (item.ParentBackdropItemId && item.ParentBackdropImageTags?.length)
      return [item.ParentBackdropItemId, "Backdrop", item.ParentBackdropImageTags[0]];
    if (tags.Primary) return [item.Id, "Primary", tags.Primary];
    return null;
  }
  if (item.Type === "Episode" && item.SeriesId && item.SeriesPrimaryImageTag && kind === "poster")
    return [item.SeriesId, "Primary", item.SeriesPrimaryImageTag];
  if (tags.Primary) return [item.Id, "Primary", tags.Primary];
  if (item.AlbumId && item.AlbumPrimaryImageTag) return [item.AlbumId, "Primary", item.AlbumPrimaryImageTag];
  return null;
}

export function lazyImg(src, alt = "") {
  const img = h("img", { loading: "lazy", decoding: "async", alt, src });
  img.addEventListener("load", () => img.classList.add("loaded"));
  img.addEventListener("error", () => img.remove());
  return img;
}

const ROW_START = 8; // pictures loaded when a row comes near; the others once the remote is in it

/** TV: pictures of a row, loaded well before the remote gets there. `loading="lazy"` watches every picture
 *  at every frame of a scroll, which costs a TV box more than all the rest. */
function loadWhenNear(el, imgs) {
  const load = (list) => {
    for (const img of list) {
      if (!img.dataset.src) continue;
      img.src = img.dataset.src;
      delete img.dataset.src;
    }
  };
  for (const img of imgs) {
    img.dataset.src = img.src;
    img.removeAttribute("src");
    img.loading = "eager";
  }
  const seen = new IntersectionObserver((entries) => {
    if (!entries.some((e) => e.isIntersecting)) return;
    seen.disconnect();
    load(imgs.slice(0, ROW_START));
  }, { rootMargin: "2000px 0px" });
  seen.observe(el);
  el.addEventListener("focusin", () => load(imgs), { once: true });
}

const LONG_PRESS_MS = 480;

/** Long press (touch) or right click opens `menu`; the click that follows is dropped. */
function onLongPress(el, menu) {
  let timer = null;
  let at = null;
  let fired = 0;
  const cancel = () => clearTimeout(timer);
  const fire = () => {
    cancel();
    if (Date.now() - fired < 800) return; // Android sends contextmenu as well
    fired = Date.now();
    menu();
  };
  el.addEventListener("touchstart", (ev) => {
    at = [ev.touches[0].clientX, ev.touches[0].clientY];
    cancel();
    timer = setTimeout(fire, LONG_PRESS_MS);
  }, { passive: true });
  el.addEventListener("touchmove", (ev) => {
    if (at && Math.hypot(ev.touches[0].clientX - at[0], ev.touches[0].clientY - at[1]) > 10) cancel();
  }, { passive: true });
  el.addEventListener("touchend", cancel);
  el.addEventListener("touchcancel", cancel);
  el.addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    fire();
  });
  el.addEventListener("click", (ev) => {
    if (Date.now() - fired > 800) return;
    ev.stopImmediatePropagation();
    ev.preventDefault();
  }, true);
}

/** A clickable card. `ctx` = {client, open(item), play(item), menu(item, el)}.
 *  Context "resume": a play button and the time, a click plays. */
export function card(item, kind, ctx, context = "default") {
  const k = KINDS[kind];
  const ref = imageRef(item, kind);
  const pct = progress(item);
  const art = h(
    `div.art.art-${kind}`,
    h("span.placeholder", cardTitle(item, context).slice(0, 1).toUpperCase() || "?"),
    ref ? lazyImg(ctx.client.imageUrl(ref[0], ref[1], { tag: ref[2], maxHeight: k.h * 2 })) : null,
    isFavorite(item) && kind !== "person" ? h("span.heart", { title: "Dans ma liste" }, "♥\uFE0E") : null,
    isPlayed(item) ? h("span.badge.played", { title: "Vu" }, "✓") : null,
    unplayedCount(item) ? h("span.badge", String(unplayedCount(item))) : null,
    kind === "poster" && ratingBadge(item) ? h("span.rating", ratingBadge(item)) : null,
    context === "resume" ? h("span.play-ring") : null,
    kind === "thumb" && clockLabel(item) ? h("span.clock", clockLabel(item)) : null,
    pct > 0 ? h("span.progress", h("span", { style: { width: `${pct * 100}%` } })) : null,
  );
  const el = h(
    `button.card.card-${kind}`,
    {
      on: { click: () => (context === "resume" && ctx.play ? ctx.play(item) : ctx.open(item)) },
      title: cardTitle(item, context),
    },
    art,
    h("span.card-title", cardTitle(item, context)),
    h("span.card-sub", cardSubtitle(item, context)),
  );
  if (ctx.menu && kind !== "person") {
    onLongPress(el, () => ctx.menu(item, el, (fresh) => {
      const next = card(fresh, kind, ctx, context);
      el.replaceWith(next);
    }));
  }
  return el;
}

/** A titled horizontal row; `load` is a promise of items (row removed when empty).
 *  `make`: another card than card(). */
export function row(title, kind, ctx, load, { more, context, make = (it) => card(it, kind, ctx, context) } = {}) {
  const track = h("div.row-track", h("div.loading", "Chargement…"));
  const tv = document.body.classList.contains("tv");
  // TV: the row has its final height at once, so that nothing moves under the remote.
  if (tv) track.append(h(`div.card.card-${kind}.ghost`, h(`div.art.art-${kind}`), h("span.card-title", "\u00a0"), h("span.card-sub", "\u00a0")));
  const head = h(
    "div.row-head",
    h("h2", title),
    more ? h("button.see-all", { on: { click: more } }, "Tout voir", h("span", "›")) : null,
  );
  // TV: not reachable while loading, the row may still turn out empty and go.
  const all = tv && head.querySelector(".see-all");
  if (all) all.disabled = true;
  const el = h("section.row", head, track);
  Promise.resolve(load)
    .then((items) => {
      if (!items || !items.length) return el.remove();
      track.replaceChildren(...items.map((it) => make(it)));
      if (all) all.disabled = false;
      if (tv) loadWhenNear(el, [...track.querySelectorAll("img")]);
    })
    .catch((e) => {
      track.replaceChildren(h("div.error", e.message));
    });
  return el;
}

export function setTitle(text) {
  document.title = text ? `${text} — JellyPlayer` : "JellyPlayer";
}

export function toast(text, ms = 3500) {
  const t = h("div.toast", text);
  document.body.append(t);
  setTimeout(() => t.classList.add("show"), 10);
  setTimeout(() => {
    t.classList.remove("show");
    setTimeout(() => t.remove(), 400);
  }, ms);
}

/** A modal menu; resolves with the chosen option's value, or undefined. */
export function choose(title, options) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const close = (v) => {
      overlay.remove();
      document.removeEventListener("keydown", onKey, true);
      prev?.focus?.();
      resolve(v);
    };
    const onKey = (ev) => {
      if (ev.key === "Escape" || ev.key === "GoBack" || ev.key === "Backspace") {
        ev.preventDefault();
        ev.stopPropagation();
        close(undefined);
      }
    };
    const buttons = options.map((o) =>
      o.header
        ? h("div.menu-header", o.label)
        : h(
            "button.menu-item",
            { class: o.checked ? "checked" : undefined, on: { click: () => close(o.value) }, disabled: o.disabled },
            o.label,
            o.note ? h("small", o.note) : null,
          ),
    );
    const overlay = h(
      "div.modal",
      { on: { click: (ev) => ev.target === overlay && close(undefined) } },
      h("div.menu", h("h3", title), h("div.menu-list", buttons)),
    );
    document.addEventListener("keydown", onKey, true);
    document.body.append(overlay);
    (overlay.querySelector(".menu-item.checked") || overlay.querySelector(".menu-item"))?.focus();
  });
}

/** A modal question with one line to type; resolves with the text, or undefined. */
export function ask(title, text, attrs = {}) {
  return new Promise((resolve) => {
    const prev = document.activeElement;
    const close = (v) => {
      overlay.remove();
      document.removeEventListener("keydown", onKey, true);
      prev?.focus?.();
      resolve(v);
    };
    const onKey = (ev) => {
      if (ev.key !== "Escape" && ev.key !== "GoBack") return;
      ev.preventDefault();
      ev.stopPropagation();
      close(undefined);
    };
    const input = h("input", { type: "text", autocomplete: "off", ...attrs });
    const form = h(
      "form.menu.ask",
      { novalidate: true, on: { submit: (ev) => { ev.preventDefault(); if (input.value.trim()) close(input.value); } } },
      h("h3", title),
      h("p", text),
      input,
      h("div.buttons", h("button.primary", { type: "submit" }, "Valider"), h("button", { type: "button", on: { click: () => close(undefined) } }, "Annuler")),
    );
    const overlay = h("div.modal.typing", { on: { click: (ev) => ev.target === overlay && close(undefined) } }, form);
    document.addEventListener("keydown", onKey, true);
    document.body.append(overlay);
    input.focus();
  });
}

/** Rating, tomatoes, year, genres and age, separated by bars (banner and details). */
export function metaRow(item, { genres = true } = {}) {
  const year = item.Type === "Series" ? seriesYears(item) : item.ProductionYear;
  const parts = [
    ratingBadge(item) ? h("span.m-star", h("i", "★"), ratingBadge(item)) : null,
    item.CriticRating != null ? h("span", `🍅 ${Math.round(item.CriticRating)}%`) : null,
    year ? h("span", String(year)) : null,
    item.Type !== "Series" && item.RunTimeTicks ? h("span", fmtRuntime(item.RunTimeTicks)) : null,
    genres && item.Genres?.length ? h("span.m-genres", item.Genres.slice(0, 3).join(", ")) : null,
    item.OfficialRating ? h("span.m-age", String(item.OfficialRating)) : null,
  ];
  return h("div.meta-row", parts.filter(Boolean));
}
