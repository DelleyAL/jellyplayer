// Page of a film, series or episode.

import { cardCtx, playTitle, startPlay, surpriseMe } from "./actions.js";
import {
  audioOptions, cast, endsAt, episodeCode, fmtTime, isFavorite,
  isPlayed, itemTint, peopleLine, PLAYABLE_TYPES, remainingLabel, resumeSeconds,
  tagline, techChips, trailers,
} from "./labels.js";
import { autoStreams, autoSubtitle, seriesChoice, subtitleLines } from "./player.js";
import { onError } from "./shell.js";
import { app, page, session, setTint } from "./state.js";
import { card, choose, h, imageRef, lazyImg, metaRow, row, setTitle, toast } from "./ui.js";

function backdrop(item) {
  const id = item.BackdropImageTags?.length ? item.Id : item.ParentBackdropItemId;
  const tag = item.BackdropImageTags?.[0] || item.ParentBackdropImageTags?.[0];
  if (!id || !tag) return h("div.details-bg");
  return h("div.details-bg", lazyImg(app.client.imageUrl(id, "Backdrop", { tag, maxWidth: 1920 })));
}

export async function renderItem(id) {
  const c = app.client;
  const item = await c.item(id);
  setTitle(item.Name);
  setTint(itemTint(item));
  const ctx = cardCtx();
  const poster = imageRef(item, "poster");
  const resume = resumeSeconds(item);
  const playable = PLAYABLE_TYPES.has(item.Type);

  // Audio / subtitles chosen before playing (the iPhone's own player cannot switch the
  // audio of a stream): VF / VO rules by default, as on the PC.
  const source = (item.MediaSources || [])[0];
  const picks = {};
  const picked = new Set(); // changed by hand here
  const trackRow = h("div.track-picks");
  if (playable && source) {
    const streams = source.MediaStreams || [];
    const { kept } = await seriesChoice(c, item);
    [picks.audioIndex, picks.subtitleIndex] = autoStreams(streams, app.prefs, kept);
    const audio = audioOptions(source);
    const subs = subtitleLines(source);
    const label = (list, index) => (list.find((o) => o.index === index) || list[0] || {}).label || "—";
    const audioBtn = h("button.pick", { on: { click: async () => {
      const v = await choose("Audio", audio.map((o) => ({ label: o.label, value: o.index, checked: o.index === picks.audioIndex })));
      if (v === undefined) return;
      picks.audioIndex = v;
      picked.add("audio");
      audioBtn.lastChild.textContent = label(audio, v);
      if (picked.has("subtitle")) return;
      picks.subtitleIndex = autoSubtitle(streams, v, app.prefs, kept);
      subBtn.lastChild.textContent = label(subs, picks.subtitleIndex);
    } } }, h("small", "Audio"), h("span", label(audio, picks.audioIndex)));
    const subBtn = h("button.pick", { on: { click: async () => {
      const main = subs.filter((o) => !o.secondary);
      const others = subs.filter((o) => o.secondary);
      const opt = (o) => ({ label: o.label, value: o.index, checked: o.index === picks.subtitleIndex, note: o.image ? "image : le serveur devra convertir la vidéo" : undefined });
      const list = [...main.map(opt), ...(others.length ? [{ header: true, label: "Autres langues" }, ...others.map(opt)] : [])];
      const v = await choose("Sous-titres", list);
      if (v === undefined) return;
      picks.subtitleIndex = v;
      picked.add("subtitle");
      subBtn.lastChild.textContent = label(subs, v);
    } } }, h("small", "Sous-titres"), h("span", label(subs, picks.subtitleIndex)));
    if (audio.length > 1) trackRow.append(audioBtn);
    if (subs.length > 1) trackRow.append(subBtn);
  }
  const play = (startSeconds) => startPlay(item, { startSeconds, ...picks, picked: [...picked] });

  const main = h("div.buttons.main-buttons");
  if (playable) {
    if (resume > 0) {
      main.append(
        h("button.primary.play", { on: { click: () => play(resume) } }, `▶ Reprendre à ${fmtTime(resume)}`),
        h("button.secondary", { on: { click: () => play(0) } }, "↺ Depuis le début"),
      );
    } else main.append(h("button.primary.play", { on: { click: () => play(0) } }, "▶ Lecture"));
  } else if (item.Type === "Series") {
    main.append(h("button.primary.play", { on: { click: () => playTitle(item) } }, "▶ Lecture"));
  }

  const actions = h("div.actions");
  if (playable || item.Type === "Series") {
    let fav = isFavorite(item);
    const icon = h("span.action-icon", fav ? "♥\uFE0E" : "♡\uFE0E");
    const btn = h("button.action", {
      class: fav ? "on" : undefined,
      on: {
        click: async () => {
          try {
            await c.setFavorite(item.Id, !fav);
          } catch (e) {
            return toast(e.message);
          }
          fav = !fav;
          icon.textContent = fav ? "♥\uFE0E" : "♡\uFE0E";
          btn.classList.toggle("on", fav);
          toast(fav ? "Ajouté à ma liste" : "Retiré de ma liste");
        },
      },
    }, icon, h("span", "Ma liste"));
    actions.append(btn);
  }
  const tr = trailers(item);
  if (tr.length) {
    actions.append(
      h("button.action", {
        on: {
          click: async () => {
            const url = tr.length === 1 ? tr[0].url : await choose("Bande-annonce", tr.map((t) => ({ label: t.name, value: t.url })));
            if (url) window.open(url, "_blank", "noopener");
          },
        },
      }, h("span.action-icon", "🎬"), h("span", "Bande-annonce")),
    );
  }
  if (playable || item.Type === "Series") {
    let watched = isPlayed(item);
    const icon = h("span.action-icon", watched ? "✓" : "○");
    const text = h("span", watched ? "Vu" : "Pas vu");
    actions.append(
      h("button.action", {
        on: {
          click: async () => {
            await c.setPlayed(item.Id, !watched).catch(onError);
            watched = !watched;
            icon.textContent = watched ? "✓" : "○";
            text.textContent = watched ? "Vu" : "Pas vu";
            toast(watched ? "Marqué comme vu" : "Marqué comme non vu");
          },
        },
      }, icon, text),
    );
  }

  if (session.surprise === item.Id) {
    actions.append(h("button.action", { on: { click: surpriseMe } }, h("span.action-icon", "↻"), h("span", "Un autre")));
  }

  const logoId = item.ImageTags?.Logo ? item.Id : item.Type !== "Episode" ? item.ParentLogoItemId : null;
  const logoTag = item.ImageTags?.Logo || (item.Type !== "Episode" ? item.ParentLogoImageTag : null);
  const director = peopleLine(item, ["Director"]);
  const writers = peopleLine(item, ["Writer"]);
  const credits = [director && `Réalisation : ${director}`, writers && `Scénario : ${writers}`].filter(Boolean).join(" · ");
  const overview = h("p.overview", { on: { click: () => overview.classList.toggle("open") } }, item.Overview || "");
  const head = h(
    "section.details",
    backdrop(item),
    h(
      "div.details-body",
      poster ? h("div.details-poster", lazyImg(c.imageUrl(poster[0], poster[1], { tag: poster[2], maxHeight: 600 }))) : null,
      h(
        "div.details-info",
        item.Type === "Episode"
          ? h("a.series-link", { href: `#/item/${item.SeriesId}` }, `${item.SeriesName} · ${episodeCode(item)}`)
          : null,
        logoId && logoTag
          ? h("img.details-logo", { src: c.imageUrl(logoId, "Logo", { tag: logoTag, maxWidth: 800 }), alt: item.Name })
          : h("h1", item.Name),
        tagline(item) ? h("div.tagline", tagline(item)) : null,
        metaRow(item, { genres: false }),
        playable ? h("div.meta", [remainingLabel(item), endsAt(item, resume)].filter(Boolean).join(" · ")) : null,
        source ? h("div.tech", techChips(source).map((t) => h("span", t))) : null,
        h("div.chips", (item.Genres || []).map((g) => h("a.chip", { href: `#/genre/${encodeURIComponent(g)}` }, g))),
        main,
        trackRow.childElementCount ? trackRow : null,
        actions.childElementCount ? actions : null,
        overview,
        credits ? h("div.meta.credits", credits) : null,
      ),
    ),
  );
  page().replaceChildren(head);
  if (item.Type === "Series") page().append(await seasonsBlock(item));
  const people = cast(item).map((p) => ({ ...p, Type: p.Type || "Actor" }));
  if (people.length) page().append(row("Distribution", "person", ctx, people));
  if (item.Type !== "Episode") page().append(row("Vous pourriez aussi aimer", "poster", ctx, c.similar(item.Id)));
  main.querySelector("button")?.focus({ preventScroll: true });
}

async function seasonsBlock(series) {
  const c = app.client;
  const ctx = cardCtx();
  const seasons = await c.seasons(series.Id);
  const tabs = h("div.tabs");
  const list = h("div.episodes");
  const el = h("section.seasons", tabs, list);
  const next = (await c.nextUp(1, series.Id).catch(() => []))[0];
  const show = async (season) => {
    for (const b of tabs.children) b.classList.toggle("active", b.dataset.id === season.Id);
    list.replaceChildren(h("div.loading", "Chargement…"));
    const eps = await c.episodes(series.Id, season.Id);
    list.replaceChildren(
      ...eps.map((e) =>
        h(
          "div.episode",
          card(e, "thumb", ctx, "season"),
          h("p.episode-overview", e.Overview || ""),
        ),
      ),
    );
  };
  tabs.append(...seasons.map((s) => h("button.tab", { "data-id": s.Id, on: { click: () => show(s) } }, s.Name)));
  const first = seasons.find((s) => next && s.Id === next.SeasonId) || seasons.find((s) => s.IndexNumber !== 0) || seasons[0];
  if (first) show(first);
  return el;
}
