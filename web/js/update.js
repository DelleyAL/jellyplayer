// « Mettre à jour » of the TV app: the releases on GitHub (same rules as jellyplayer/update.py).
// Every change of `main` gives a beta; the stable ones are betas promoted later. The box
// downloads and installs the file (Updater.java).

import { native } from "./player.js";
import { store } from "./state.js";
import { choose, h } from "./ui.js";

const RELEASES = "https://api.github.com/repos/DelleyAL/jellyplayer/releases";
const ASSET = "JellyPlayer-TV.apk";

/** A published release that has the TV app and its checksum, or null. */
export function readRelease(release) {
  const r = release || {};
  const tag = /^v(\d+\.\d+\.(\d+))$/.exec(r.tag_name);
  const asset = (r.assets || []).find((a) => a.name === ASSET);
  const sha256 = /^sha256:([0-9a-f]{64})$/.exec(asset?.digest)?.[1];
  if (!tag || r.draft || !sha256) return null;
  return { version: tag[1], build: Number(tag[2]), beta: !!r.prerelease, notes: (r.body || "").trim(), url: asset.browser_download_url, sha256 };
}

/** What the window says during an update. */
export function updateText({ state, percent, message }) {
  if (state === "permission") return "Autorise JellyPlayer à installer des applis, puis appuie sur Retour.";
  if (state === "download") return `Téléchargement… ${percent || 0} %`;
  if (state === "install") return "Installation… JellyPlayer va se fermer. Rouvre-le ensuite.";
  return message || "La mise à jour n'a pas marché.";
}

/** Asks GitHub: the newer version, null when this is the last one, undefined without an answer. */
export async function findUpdate() {
  if (!native()?.versionCode) return undefined;
  const { beta } = store.prefs;
  try {
    const r = await fetch(RELEASES + (beta ? "?per_page=10" : "/latest"), { cache: "no-store" });
    if (r.status === 404) return null; // no stable version yet
    if (!r.ok) return undefined;
    const releases = beta ? await r.json() : [await r.json()];
    const newer = releases.map(readRelease).filter((u) => u && u.build > native().versionCode());
    return newer.sort((a, b) => b.build - a.build)[0] || null;
  } catch {
    return undefined;
  }
}

export async function offerUpdate(update) {
  const yes = await choose(`Mise à jour ${update.version}${update.beta ? " (bêta)" : ""}`, [
    { label: "Installer maintenant", note: update.notes, value: true },
    { label: "Plus tard", value: false },
  ]);
  if (yes) install(update);
}

function install(update) {
  const text = h("p", updateText({ state: "download" }));
  const bar = h("i");
  const close = h("button.hidden", { on: { click: () => box.remove() } }, "Fermer");
  const box = h("div.modal", h("div.menu.update", h("h3", `Mise à jour ${update.version}`), text, h("div.update-bar", bar), close));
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
