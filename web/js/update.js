// « Mettre à jour » of the TV app. A small file next to the phone app, on the relay of the
// server, says which version is the last one; the box downloads and installs it (Updater.java).

import { native } from "./player.js";
import { choose, h } from "./ui.js";

const MANIFEST = "/jellyplayer/tv.json";

/** The version announced by the server when it is newer than `current`, or null. */
export function newerVersion(manifest, current) {
  const m = manifest || {};
  const usable = Number.isInteger(m.versionCode) && typeof m.url === "string" && /^[0-9a-f]{64}$/.test(m.sha256 || "");
  return usable && m.versionCode > current ? m : null;
}

/** What the window says during an update. */
export function updateText({ state, percent, message }) {
  if (state === "permission") return "Autorise JellyPlayer à installer des applis, puis appuie sur Retour.";
  if (state === "download") return `Téléchargement… ${percent || 0} %`;
  if (state === "install") return "Installation… JellyPlayer va se fermer. Rouvre-le ensuite.";
  return message || "La mise à jour n'a pas marché.";
}

/** Asks the server: the new version, null when this is the last one, undefined without an answer. */
export async function findUpdate(serverUrl) {
  if (!native()?.versionCode) return undefined;
  try {
    const address = serverUrl + MANIFEST;
    const r = await fetch(address, { cache: "no-store" });
    if (!r.ok) return undefined;
    const m = newerVersion(await r.json(), native().versionCode());
    return m && { ...m, url: new URL(m.url, address).href };
  } catch {
    return undefined;
  }
}

export async function offerUpdate(update) {
  const yes = await choose(`Mise à jour ${update.versionName}`, [
    { label: "Installer maintenant", note: update.notes, value: true },
    { label: "Plus tard", value: false },
  ]);
  if (yes) install(update);
}

function install(update) {
  const text = h("p", updateText({ state: "download" }));
  const bar = h("i");
  const close = h("button.hidden", { on: { click: () => box.remove() } }, "Fermer");
  const box = h("div.modal", h("div.menu.update", h("h3", `Mise à jour ${update.versionName}`), text, h("div.update-bar", bar), close));
  document.body.append(box);
  // Called by the app at each step.
  globalThis.jellyUpdate = (step) => {
    text.textContent = updateText(step);
    bar.style.width = `${step.state === "install" ? 100 : step.percent || 0}%`;
    const over = step.state === "failed";
    close.classList.toggle("hidden", !over);
    if (over) close.focus();
  };
  native().installUpdate(update.url, update.sha256);
}
