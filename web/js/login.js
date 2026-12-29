// Sign-in (password or code) and profiles: « Qui regarde ? », change, add, sign out.

import { AuthError, JellyfinClient, normalizeUrl, NotFoundError } from "./api.js";
import { native } from "./player.js";
import { colorOf, deviceIdFor, forget, initial, pick, readCode, showCode, signedIn } from "./profiles.js";
import { app, makeClient, save, session, setTint, store } from "./state.js";
import { ask, choose, h, setTitle, toast } from "./ui.js";

const CHOSEN_KEY = "jellyplayer.chosen"; // someone was chosen since the app opened
// Opened under /jellyplayer/ (served next to Jellyfin by a relay): Jellyfin has the same address.
const OWN_SERVER = location.pathname.startsWith("/jellyplayer/") ? location.origin : "";

/** A whole screen, without the bars. */
function bareScreen(name, content, back) {
  document.body.dataset.page = name;
  setTint("");
  session.backHere = back || null;
  window.onpopstate = null; // no page to come back to until someone is chosen
  document.body.replaceChildren(content);
}

export function renderLogin(message = "", { userName = "", back = null, add = false } = {}) {
  setTitle("Connexion");
  // type=text: with type=url, iOS refuses an address without http:// and says nothing.
  const url = h("input", {
    type: "text",
    inputmode: "url",
    value: store.serverUrl || OWN_SERVER || "http://jellyfin.local",
    autocapitalize: "off",
    autocorrect: "off",
    spellcheck: "false",
  });
  const user = h("input", { value: userName || "", autocapitalize: "off", autocorrect: "off", autocomplete: "username" });
  const pass = h("input", { type: "password", autocomplete: "current-password" });
  const err = h("div.error", message);
  const btn = h("button.primary", { type: "submit" }, "Se connecter");
  const codeBtn = h("button", { type: "button", on: { click: () => useCode() } }, "Se connecter avec un code");
  const attempt = async (name, signIn) => {
    btn.disabled = codeBtn.disabled = true;
    err.textContent = "";
    try {
      const serverUrl = normalizeUrl(url.value);
      const c = new JellyfinClient({ baseUrl: serverUrl, deviceId: deviceIdFor(store, name) });
      await c.publicInfo();
      await signIn(c);
    } catch (e) {
      err.textContent =
        e instanceof AuthError
          ? "Utilisateur ou mot de passe incorrect."
          : e instanceof NotFoundError
            ? "Pas de serveur Jellyfin à cette adresse (essaie http://jellyfin.local)."
            : `Connexion impossible : ${e.message}. Hors de la maison, Tailscale doit être activé.`;
    } finally {
      btn.disabled = codeBtn.disabled = false;
      btn.textContent = "Se connecter";
    }
  };
  const again = () => renderLogin("", { userName: user.value, back, add });
  const useCode = () => attempt("", (c) => renderCode(c, again));
  const form = h(
    "form.login",
    {
      novalidate: true,
      on: {
        submit: (ev) => {
          ev.preventDefault();
          btn.textContent = "Connexion…";
          const name = user.value.trim();
          attempt(name, async (c) => welcome(c, await c.authenticate(name, pass.value)));
        },
      },
    },
    h("h1", add ? "Ajouter un profil" : "JellyPlayer"),
    h("label", "Serveur", url),
    h("label", "Utilisateur", user),
    h("label", "Mot de passe", pass),
    err,
    btn,
    codeBtn,
    back ? h("button.link", { type: "button", on: { click: () => back() } }, "Retour") : null,
  );
  bareScreen("login", h("main.login-page", form), back);
  // On a TV, typing with the remote is slow: the code comes first.
  (native() ? codeBtn : userName ? pass : user).focus();
}

const CODE_EVERY_MS = 2500;

/** Sign in without a password: this screen shows a code, a phone already signed in accepts it. */
async function renderCode(c, back) {
  const big = h("div.big-code", "…");
  const note = h("p.meta", "");
  const cancel = h("button", { type: "button", on: { click: () => back() } }, "Annuler");
  const screen = h(
    "main.login-page",
    h(
      "div.login.code",
      h("h1", "Connexion avec un code"),
      h("p", "Sur un téléphone déjà connecté, ouvre JellyPlayer, touche ••• en haut à droite, puis Connecter une TV, et tape ce code :"),
      big,
      note,
      cancel,
    ),
  );
  bareScreen("login", screen, back);
  cancel.focus();
  const wait = () => new Promise((r) => setTimeout(r, CODE_EVERY_MS));
  let code = null;
  while (screen.isConnected) {
    try {
      if (!code) {
        code = await c.startCode();
        big.textContent = showCode(code.Code);
      }
      await wait();
      if (!screen.isConnected) return;
      if (await c.codeApproved(code.Secret)) {
        const r = await c.authenticateWithCode(code.Secret);
        if (screen.isConnected) welcome(c, r);
        return;
      }
      note.textContent = "";
    } catch (e) {
      if (e instanceof NotFoundError && code) code = null; // too old: another one
      else {
        note.textContent = e instanceof AuthError ? "Ce serveur n'accepte pas les codes : utilise le mot de passe." : e.message;
        await wait();
      }
    }
  }
}

/** Someone has just signed in on this device. */
function welcome(c, who) {
  const old = signedIn(store, { ...who, serverUrl: c.baseUrl, deviceId: c.deviceId });
  if (old) new JellyfinClient({ baseUrl: old.serverUrl, deviceId: old.deviceId, token: old.token }).logout().catch(() => {});
  save();
  openProfile();
}

export function avatar(p) {
  const el = h("span.avatar", { style: { background: colorOf(store, p.userId) } }, initial(p.userName));
  if (p.image) {
    const img = h("img", { src: app.client.userImageUrl(p.userId, p.image), alt: "" });
    img.addEventListener("error", () => img.remove()); // the letter is underneath
    el.append(img);
  }
  return el;
}

/** « Qui regarde ? » — at the start when there are several people, and to change. */
export function showProfiles({ back = null } = {}) {
  setTitle("Qui regarde ?");
  if (!app.client) makeClient();
  const again = () => showProfiles({ back });
  const open = (p) => {
    if (!p.token) return renderLogin("Reconnecte ce profil.", { userName: p.userName, back: again });
    pick(store, p.userId);
    save();
    openProfile();
  };
  const people = store.profiles.map((p) =>
    h("button.person", { class: p.userId === store.userId ? "last" : undefined, on: { click: () => open(p) } }, avatar(p), h("span.person-name", p.userName)));
  bareScreen(
    "profiles",
    h(
      "main.who-page",
      h("h1", "Qui regarde ?"),
      h(
        "div.people",
        people,
        h("button.person.add", { on: { click: () => renderLogin("", { add: true, back: again }) } }, h("span.avatar", "+"), h("span.person-name", "Ajouter un profil")),
      ),
      back ? h("button.pill", { on: { click: () => back() } }, "Retour") : null,
    ),
    back,
  );
  (document.querySelector(".person.last") || document.querySelector(".person")).focus();
}

export const changeProfile = () => showProfiles({ back: app.start });

/** From here on, everything shown belongs to the person chosen. */
function openProfile() {
  session.homeCache = null;
  session.surprise = null;
  session.pendingPlay = null;
  try {
    sessionStorage.setItem(CHOSEN_KEY, "1");
  } catch {
    // private browsing: asked again after a reload
  }
  history.replaceState(null, "", "#/home");
  app.start();
}

export const alreadyChosen = () => {
  try {
    return sessionStorage.getItem(CHOSEN_KEY) === "1";
  } catch {
    return false;
  }
};

/** Name and picture as they are on the server now. */
export function refreshMe() {
  const c = app.client;
  app.admin = false;
  c.me()
    .then((u) => {
      if (c !== app.client) return;
      app.admin = !!u.Policy?.IsAdministrator;
      const image = u.PrimaryImageTag || null;
      if (u.Name === store.userName && image === (store.image || null)) return;
      Object.assign(store, { userName: u.Name, image });
      save();
      document.querySelector(".nav.who")?.replaceChildren(avatar(store), h("span", store.userName));
    })
    .catch(() => {}); // the pages themselves say when the server does not answer
}

export async function signOut() {
  const c = app.client;
  await c.logout().catch(() => {});
  forget(store);
  save();
  session.homeCache = null;
  session.surprise = null;
  makeClient(); // late answers for the person who left are ignored
  if (store.profiles.length) showProfiles();
  else renderLogin("", { userName: store.userName });
}

/** Phone: accepts the code shown by a TV, for oneself or for somebody else. */
export async function connectTV() {
  const c = app.client;
  const code = readCode(await ask("Connecter une TV", "Tape le code affiché sur la TV.", { inputmode: "numeric", maxlength: "7", placeholder: "123 456" }));
  if (!code) return;
  const mine = store.profiles.filter((p) => p.token && p.serverUrl === store.serverUrl);
  const all = app.admin ? await c.users().catch(() => []) : [];
  const people = mine.map((p) => ({ id: p.userId, name: p.userName }));
  for (const u of all) if (!u.Policy?.IsDisabled && !people.some((p) => p.id === u.Id)) people.push({ id: u.Id, name: u.Name });
  let id = store.userId;
  if (people.length > 1) {
    id = await choose("Quel profil ouvrir sur la TV ?", people.map((p) => ({ label: p.name, value: p.id, checked: p.id === store.userId })));
    if (!id) return;
  }
  const own = mine.find((p) => p.userId === id);
  const by = own ? new JellyfinClient({ baseUrl: own.serverUrl, deviceId: own.deviceId, token: own.token, userId: own.userId }) : c;
  try {
    await by.approveCode(code, id);
    toast("C'est fait : le profil s'ouvre sur la TV.");
  } catch (e) {
    toast(e instanceof NotFoundError ? "Ce code n'existe pas ou n'est plus valable." : e instanceof AuthError ? "Ce profil doit d'abord se reconnecter ici." : e.message);
  }
}
