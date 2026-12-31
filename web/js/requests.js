// « Demandes »: films and series that are not in the library, requested through Seerr.

import { normalizeUrl } from "./api.js";
import { categoryPage, discoverRows } from "./discover.js";
import { native } from "./player.js";
import { askedBy, askedFor, decides, guessAddress, isWaiting, nameOf, nativeFetch, picture, seasonsOf, SeerrClient, stateOf, yearOf } from "./seerr.js";
import { app, go, page, save, store } from "./state.js";
import { choose, h, lazyImg, row, setTitle, toast } from "./ui.js";

let current = null; // {userId, url, client, me}

/** Is Seerr set up on this device? */
export const canRequest = () => !!store.seerrUrl;

const clientAt = (url) => new SeerrClient({ baseUrl: url, fetchImpl: native()?.seerr ? nativeFetch(native(), url) : undefined });

/** Phone: the site may pass Seerr on at /seerr (web/nginx.conf). True when it was just found. */
export async function findSeerr() {
  if (native() || store.seerrUrl !== undefined) return false; // chosen, or switched off, in the settings
  const url = guessAddress(store.serverUrl, false);
  if (!(await clientAt(url).version().catch(() => null))) return false;
  store.seerrUrl = url;
  save();
  return true;
}

/** Settings: the address of Seerr on this device; `changed()` once it is saved. */
export function seerrSettings(changed) {
  const input = h("input", { inputmode: "url", enterkeyhint: "go", autocapitalize: "off", autocorrect: "off", spellcheck: "false", "aria-label": "Adresse de Seerr", value: store.seerrUrl || guessAddress(store.serverUrl, !!native()) });
  const message = h("p.meta.small");
  const set = (url) => {
    store.seerrUrl = url;
    save();
    changed();
  };
  const connect = async () => {
    const text = input.value.trim().replace(/\/+$/, "");
    const url = text.startsWith("/") ? text : normalizeUrl(text);
    message.textContent = "Recherche de Seerr…";
    try {
      if (!url) throw new Error("Il manque l'adresse.");
      await clientAt(url).version();
      set(url);
    } catch (e) {
      message.textContent = e.message;
    }
  };
  // TV: the keyboard opens with OK only. Opened by the focus, it kept the arrows for itself.
  input.readOnly = !!native();
  input.addEventListener("blur", () => (input.readOnly = !!native()));
  input.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter") return;
    ev.preventDefault();
    if (!input.readOnly) return void connect();
    input.blur(); // the keyboard only comes with a new focus
    input.readOnly = false;
    input.focus();
  });
  return [
    h("h3", "Demandes (Seerr)"),
    h("p.meta.small", "Pour demander un film ou une série qui n'est pas dans la médiathèque."),
    canRequest() ? h("p.meta", `Connecté à ${store.seerrUrl}`) : input,
    message,
    h("div.buttons", canRequest()
      ? h("button", { "data-key": "seerr", on: { click: () => set("") } }, "Désactiver les demandes")
      : h("button", { "data-key": "seerr", on: { click: connect } }, "Activer les demandes")),
  ];
}

/** Seerr, signed in as the person watching. */
async function seerr() {
  if (current?.userId !== store.userId || current.url !== store.seerrUrl) {
    const client = clientAt(store.seerrUrl);
    current = { userId: store.userId, url: store.seerrUrl, client };
    current.me = client.open(app.client);
    current.me.catch(() => (current = null)); // tried again at the next page
  }
  const { client, me } = current;
  return { client, me: await me };
}

/** The number of requests to decide, on the « Demandes » tab. Nothing for the others. */
export async function markWaiting() {
  if (!canRequest()) return;
  const n = await seerr().then(({ client, me }) => (decides(me) ? client.waitingCount() : 0)).catch(() => 0);
  for (const a of document.querySelectorAll('[data-route="requests"]')) {
    a.querySelector(".waiting-count")?.remove();
    if (n) a.append(h("span.waiting-count", { title: `${n} à valider` }, String(n)));
  }
}

/** Accepts or refuses `r` while `buttons` are off; `decided()` once it is done. */
async function decide(client, r, accept, buttons, decided) {
  for (const b of buttons) b.disabled = true;
  try {
    await client.decide(r.id, accept);
    toast(accept ? "Demande acceptée" : "Demande refusée");
    markWaiting();
    decided();
  } catch (e) {
    toast(e.message);
    for (const b of buttons) b.disabled = false;
  }
}

/** A card of the home page with ✓ and ✕ on its poster. ✕ asks again: it is small and near ✓. */
function quickCard(client, t, decided) {
  const refuse = async () => {
    const sure = await choose(`Refuser « ${nameOf(t)} » ?`, [{ label: "Refuser la demande", value: true }, { label: "Annuler", value: false }]);
    if (sure) decide(client, t.request, false, buttons, decided);
  };
  const buttons = [
    h("button.quick-yes", { title: "Accepter", "aria-label": `Accepter ${nameOf(t)}`, on: { click: () => decide(client, t.request, true, buttons, decided) } }, "✓"),
    h("button.quick-no", { title: "Refuser", "aria-label": `Refuser ${nameOf(t)}`, on: { click: refuse } }, "✕"),
  ];
  const poster = requestCard(t, { who: true });
  // Remote: the buttons lie on the poster, where nav.js sees nothing below nor above.
  const onKey = (ev) => {
    const to = ev.key === "ArrowDown" && ev.target === poster ? buttons[0] : ev.key === "ArrowUp" && ev.target !== poster ? poster : null;
    if (!to) return;
    ev.preventDefault();
    ev.stopPropagation();
    to.focus();
  };
  return h("div.quick", { on: { keydown: onKey } }, poster, h("div.quick-buttons", buttons));
}

/** « Accepter » and « Refuser » for a request; `decided()` once it is done. */
function decisionButtons(client, r, decided) {
  const act = (accept) => decide(client, r, accept, buttons, decided);
  const buttons = [
    h("button.primary", { on: { click: () => act(true) } }, "Accepter"),
    h("button", { on: { click: () => act(false) } }, "Refuser"),
  ];
  return h("div.decision-buttons", buttons);
}

/** A request to decide, in the list of the « Demandes » page. */
function decision(client, r, decided) {
  const src = picture(r.title.posterPath, "w185");
  return h(
    "div.decision",
    h("button.decision-title", { title: "Voir la fiche", on: { click: () => go(`#/request/${r.title.mediaType}/${r.title.id}`) } },
      h("span.decision-art", src ? lazyImg(src) : null),
      h("span.decision-text", h("strong", nameOf(r.title) || "Titre inconnu"), h("span", askedFor(r, r.title.mediaType)), h("span", `Demandé par ${askedBy(r)}`))),
    decisionButtons(client, r, () => decided(r)),
  );
}

function waitingList(client, requests, decided) {
  if (!requests.length) return null;
  return h("section.waiting", h("h2", "À valider"), requests.map((r) => decision(client, r, decided)));
}

const badge = (state) => (state ? h(`span.req-state.${state.key}`, state.label) : null);

/** `who`: also say who asked (home page). */
function requestCard(t, { who = false } = {}) {
  const src = picture(t.posterPath);
  return h(
    "button.card.card-poster",
    { title: nameOf(t), "data-title": `${t.mediaType}/${t.id}`, on: { click: () => go(`#/request/${t.mediaType}/${t.id}`) } },
    h("div.art.art-poster", h("span.placeholder", nameOf(t).slice(0, 1).toUpperCase()), src ? lazyImg(src) : null, badge(stateOf(t.mediaInfo))),
    h("span.card-title", nameOf(t)),
    h("span.card-sub", who && t.request?.requestedBy ? `Par ${askedBy(t.request)}` : [t.mediaType === "tv" ? "Série" : "Film", yearOf(t)].filter(Boolean).join(" · ")),
  );
}

const requestRow = (title, list, { more, make = (t) => requestCard(t) } = {}) =>
  list.length ? row(title, "poster", null, list, { more, make }) : null;

/** Home page: the last requests and where they are, those that wait first. Those who decide see
 *  everybody's, the others their own. Drawn in `slot`, left empty without Seerr or without any request. */
export async function homeRequests(slot) {
  if (!canRequest()) return;
  const { client, me } = await seerr();
  const all = decides(me);
  const draw = async () => {
    const list = await client.requested(all ? null : me.id);
    const waits = (t) => (isWaiting(t.request) ? 0 : 1);
    const make = (t) => (all && isWaiting(t.request) ? quickCard(client, t, draw) : requestCard(t, { who: all }));
    const el = requestRow("Demandes récentes", list.sort((a, b) => waits(a) - waits(b)), { make, more: () => go("#/requests") });
    slot.replaceChildren(...(el ? [el] : []));
  };
  await draw();
}

export async function renderRequests() {
  setTitle("Demandes");
  const input = h("input.search", { type: "search", placeholder: "Un film ou une série à demander…", autocapitalize: "off" });
  const results = h("div", h("div.loading", "Chargement…"));
  page().replaceChildren(h("div.page-head", h("h1", "Demandes")), input, results);
  let round = 0;
  let timer = null;
  const show = async (load) => {
    const mine = ++round;
    let nodes;
    try {
      nodes = await load(await seerr());
    } catch (e) {
      nodes = [h("div.status.error", e.message)];
    }
    if (mine === round) results.replaceChildren(...nodes.filter(Boolean));
  };
  const idle = () => show(async ({ client, me }) => {
    const top = h("div");
    const draw = async () => {
      const [waiting, mine] = await Promise.all([decides(me) ? client.waiting() : [], client.requested(me.id)]);
      top.replaceChildren(...[waitingList(client, waiting, decided), requestRow("Mes demandes", mine)].filter(Boolean));
    };
    const suggested = discoverRows(client, requestCard); // loads meanwhile
    // The answer shows above, and on the poster of the title in the rows below.
    const decided = async (r) => {
      draw().catch((e) => toast(e.message));
      const fresh = await client.title(r.title.mediaType, r.title.id).catch(() => null);
      for (const el of fresh ? results.querySelectorAll(`[data-title="${fresh.mediaType}/${fresh.id}"]`) : []) el.replaceWith(requestCard(fresh));
    };
    await draw();
    return [top, ...suggested];
  });
  const search = (q) => show(async ({ client }) => {
    const found = await client.search(q);
    return [found.length ? h("div.grid", found.map((t) => requestCard(t))) : h("div.status", `Aucun résultat pour « ${q} ».`)];
  });
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    timer = setTimeout(() => (q.length < 2 ? idle() : search(q)), 400);
  });
  await idle();
}

/** Everything in a category of the « Demandes » page. */
export async function renderDiscover(key) {
  await categoryPage((await seerr()).client, key, requestCard);
}

/** In the search of the library: what could be requested. null when there is nothing to show. */
export async function requestResults(query) {
  if (!canRequest()) return null;
  const { client } = await seerr();
  const found = await client.search(query);
  return requestRow("Pas dans ta médiathèque", found.filter((t) => stateOf(t.mediaInfo)?.key !== "available").slice(0, 20));
}

export async function renderRequest(arg) {
  const [kind, id] = arg.split("/");
  const { client, me } = await seerr();
  const refresh = async () => show(await client.title(kind, id));
  await refresh();

  function show(t) {
    setTitle(nameOf(t));
    const state = stateOf(t.mediaInfo);
    const seasons = kind === "tv" ? seasonsOf(t) : [];
    const chosen = new Set(seasons.filter((s) => !s.state).map((s) => s.number));
    const back = picture(t.backdropPath, "w1280");
    const poster = picture(t.posterPath, "w500");

    const send = h("button.primary.play", { on: { click: request } });
    const label = () => {
      send.disabled = kind === "tv" && !chosen.size;
      send.textContent = kind === "movie" ? "＋ Demander ce film" : chosen.size > 1 ? `＋ Demander ${chosen.size} saisons` : "＋ Demander 1 saison";
    };
    label();
    async function request() {
      send.disabled = true;
      try {
        await client.add(t, [...chosen].sort((a, b) => a - b));
        toast(decides(me) ? "C'est demandé !" : "C'est demandé, il reste à attendre la validation.");
        markWaiting();
        await refresh();
      } catch (e) {
        toast(e.message);
        label();
      }
    }
    const season = (s) => {
      const btn = h(
        "button.season",
        { disabled: !!s.state, class: chosen.has(s.number) ? "on" : undefined, "aria-pressed": String(chosen.has(s.number)) },
        h("span.season-check", s.state ? "" : "✓"),
        h("span", `Saison ${s.number}`),
        h("small", `${s.episodes} épisodes`),
        badge(s.state),
      );
      btn.addEventListener("click", () => {
        if (!chosen.delete(s.number)) chosen.add(s.number);
        btn.classList.toggle("on", chosen.has(s.number));
        btn.setAttribute("aria-pressed", String(chosen.has(s.number)));
        label();
      });
      return btn;
    };

    const inLibrary = t.mediaInfo?.jellyfinMediaId;
    const open = inLibrary && ["available", "partial"].includes(state?.key)
      ? h("button.primary.play", { on: { click: () => go(`#/item/${inLibrary}`) } }, "▶ Voir dans ma médiathèque")
      : null;
    const canSend = kind === "movie" ? !state || state.key === "declined" : seasons.some((s) => !s.state);
    const waiting = decides(me) ? (t.mediaInfo?.requests || []).filter(isWaiting) : [];
    const facts = [
      t.voteAverage ? h("span.m-star", h("i", "★"), t.voteAverage.toFixed(1)) : null,
      yearOf(t) ? h("span", yearOf(t)) : null,
      t.runtime ? h("span", `${t.runtime} min`) : null,
      seasons.length ? h("span", `${seasons.length} saison${seasons.length > 1 ? "s" : ""}`) : null,
      t.genres?.length ? h("span.m-genres", t.genres.slice(0, 3).map((g) => g.name).join(", ")) : null,
    ];
    page().replaceChildren(h(
      "section.details",
      h("div.details-bg", back ? lazyImg(back) : null),
      h(
        "div.details-body",
        poster ? h("div.details-poster", lazyImg(poster)) : null,
        h(
          "div.details-info",
          h("h1", nameOf(t)),
          h("div.meta-row", facts.filter(Boolean)),
          state ? h("div.req-line", badge(state)) : null,
          // Right under « En attente »: who asked, and the answer.
          waiting.map((r) => h(
            "div.answer",
            h("span.meta", [`Demandé par ${askedBy(r)}`, kind === "tv" ? askedFor(r, kind) : null].filter(Boolean).join(" · ")),
            decisionButtons(client, r, refresh),
          )),
          h("div.buttons.main-buttons", open, canSend ? send : null),
          h("p.overview.open", t.overview || "Pas de résumé en français."),
          seasons.length ? h("div.season-list", seasons.map(season)) : null,
        ),
      ),
    ));
    if (waiting.length) send.classList.remove("primary"); // the answer comes first
    (page().querySelector(".answer button") || open || (canSend ? send : null))?.focus({ preventScroll: true });
  }
}
