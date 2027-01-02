// Settings page.

import { homeRows } from "./labels.js";
import { canRequest, seerrSettings } from "./requests.js";
import { changeProfile, connectTV, renderLogin, signOut } from "./login.js";
import { native } from "./player.js";
import { several } from "./profiles.js";
import { app, page, save, store } from "./state.js";
import { markNav, shell } from "./shell.js";
import { h, setTitle } from "./ui.js";
import { findUpdate, offerUpdate } from "./update.js";

export function renderSettings() {
  setTitle("Réglages");
  // Drawn again after each choice: the remote stays on the same button.
  const redraw = (focus, bars = false) => {
    save();
    const y = scrollY;
    if (bars) {
      shell();
      markNav();
    }
    renderSettings();
    scrollTo(0, y);
    page().querySelector(`[data-key="${focus}"]`)?.focus({ preventScroll: true });
  };
  const opt = (name, value, label) =>
    h("button.pill", {
      class: store.prefs[name] === value ? "active" : undefined,
      "data-key": `${name}-${value}`,
      on: {
        click: () => {
          store.prefs[name] = value;
          redraw(`${name}-${value}`);
        },
      },
    }, label);
  const videoModes = native()?.videoModes ? JSON.parse(native().videoModes()) : [];
  const rows = homeRows(store.prefs.home).filter((r) => r.id !== "requests" || canRequest());
  const saveRows = (focus) => {
    store.prefs.home = rows.map(({ id, on }) => ({ id, on }));
    redraw(focus);
  };
  const swap = (i, j, key) => {
    [rows[i], rows[j]] = [rows[j], rows[i]];
    saveRows(key);
  };
  const homeEditor = h(
    "div.home-editor",
    rows.map((r, i) =>
      h(
        "div.home-line",
        h("button.toggle", {
          class: r.on ? "on" : undefined, role: "switch", "aria-checked": String(r.on), "data-key": `on-${r.id}`,
          on: { click: () => { r.on = !r.on; saveRows(`on-${r.id}`); } },
        }, h("span.toggle-knob"), h("span.toggle-label", r.label)),
        h("button.move", { disabled: i === 0, "aria-label": `Monter ${r.label}`, "data-key": `up-${r.id}`, on: { click: () => swap(i, i - 1, `up-${r.id}`) } }, "↑"),
        h("button.move", { disabled: i === rows.length - 1, "aria-label": `Descendre ${r.label}`, "data-key": `down-${r.id}`, on: { click: () => swap(i, i + 1, `down-${r.id}`) } }, "↓"),
      ),
    ),
  );
  page().replaceChildren(
    h("div.page-head", h("h1", "Réglages")),
    h(
      "div.settings",
      h("h3", "Langue par défaut"),
      h("div.buttons", opt("lang", "vf", "VF (français)"), opt("lang", "vo", "VO (version originale)")),
      h("h3", "Sous-titres"),
      h("div.buttons", opt("subtitles", "auto", "Automatiques"), opt("subtitles", "none", "Jamais par défaut")),
      h("p.meta.small", "Les passages dans une autre langue que le film restent sous-titrés en français."),
      videoModes.length ? [
        h("h3", "Lecteur vidéo"),
        h("p.meta.small", "Laisse sur « Automatique » : la box choisit ce qui marche. À changer seulement si l'image d'un film a un problème."),
        h("div.buttons", opt("videoMode", -1, "Automatique (conseillé)"), videoModes.map((label, i) => opt("videoMode", i, label))),
      ] : null,
      h("h3", "Page d'accueil"),
      h("p.meta.small", "Choisis les rangées affichées et leur ordre."),
      homeEditor,
      seerrSettings(() => {
        // The « Demandes » tab comes or goes.
        if (location.hash === "#/settings") return redraw("seerr", true);
        shell(); // Seerr answered late: another page is open
        app.route();
      }),
      h("h3", "Profils"),
      h("p.meta", `${store.userName || ""} sur ${store.serverUrl}`),
      h("p.meta.small", "Un profil par personne : chacun a ses reprises, ses épisodes vus et sa liste."),
      h(
        "div.buttons",
        several(store) ? h("button", { on: { click: changeProfile } }, "Changer de profil") : null,
        h("button", { on: { click: () => renderLogin("", { add: true, back: app.start }) } }, "Ajouter un profil"),
        native() ? null : h("button", { on: { click: connectTV } }, "Connecter une TV"),
        h("button", { on: { click: signOut } }, several(store) ? `Retirer ${store.userName} de cet appareil` : "Se déconnecter"),
      ),
      native()?.versionCode ? updateLine(opt) : null,
      h("p.meta.small", native() ? "Application TV · lecture directe du fichier original." : "Version web · ajoutez-la à l'écran d'accueil depuis le menu Partager."),
    ),
  );
}

/** TV app: its version, and the button when the server has a newer one. */
function updateLine(opt) {
  const text = h("p.meta", `Version ${native().versionName()}`);
  const buttons = h("div.buttons");
  const look = async () => {
    text.textContent = `Version ${native().versionName()} · recherche…`;
    const u = await findUpdate();
    text.textContent = `Version ${native().versionName()} · ${
      u ? `la ${u.version}${u.beta ? " (bêta)" : ""} est disponible` : u === null ? "c'est la dernière" : "GitHub ne répond pas"}`;
    buttons.replaceChildren(
      u ? h("button.primary", { on: { click: () => offerUpdate(u) } }, "Mettre à jour")
        : h("button", { on: { click: async () => { await look(); buttons.querySelector("button")?.focus(); } } }, "Rechercher une mise à jour"),
    );
  };
  look();
  return [
    h("h3", "Mise à jour"),
    text,
    buttons,
    h("p.meta.small", "Les versions bêta arrivent plus tôt, mais sont moins testées."),
    h("div.buttons", opt("beta", false, "Versions stables"), opt("beta", true, "Versions bêta")),
  ];
}
