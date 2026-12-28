// What can be done with a title from anywhere: play, quick menu of a card, random pick.

import { episodeCode, isFavorite, isPlayed, PLAYABLE_TYPES, resumeSeconds } from "./labels.js";
import { app, go, session } from "./state.js";
import { choose, toast } from "./ui.js";

/** What the cards need (ui.js). */
export const cardCtx = () => ({ client: app.client, open: app.open, play: playTitle, menu: quickMenu });

/** Long press / right click on a card. `update(item)` redraws the card. */
async function quickMenu(item, el, update) {
  const c = app.client;
  const title = item.Type === "Episode" ? `${item.SeriesName} · ${episodeCode(item)}` : item.Name;
  const video = PLAYABLE_TYPES.has(item.Type) || item.Type === "Series";
  if (!video) return app.open(item);
  const resume = resumeSeconds(item) > 0;
  const v = await choose(title, [
    { label: resume ? "Reprendre la lecture" : "Lire", value: "play" },
    { label: "Voir la fiche", value: "open" },
    { label: isFavorite(item) ? "Retirer de ma liste" : "Ajouter à ma liste", value: "fav" },
    { label: isPlayed(item) ? "Marquer comme non vu" : "Marquer comme vu", value: "seen" },
    ...(resume ? [{ label: "Retirer de « Reprendre »", value: "forget" }] : []),
  ]);
  const ud = item.UserData || {};
  try {
    if (v === "play") return playTitle(item);
    if (v === "open") return app.open(item);
    if (v === "fav") {
      await c.setFavorite(item.Id, !ud.IsFavorite);
      update({ ...item, UserData: { ...ud, IsFavorite: !ud.IsFavorite } });
      toast(ud.IsFavorite ? "Retiré de ma liste" : "Ajouté à ma liste");
    } else if (v === "seen") {
      await c.setPlayed(item.Id, !ud.Played);
      update({ ...item, UserData: { ...ud, Played: !ud.Played, PlaybackPositionTicks: 0, PlayedPercentage: 0, UnplayedItemCount: 0 } });
      toast(ud.Played ? "Marqué comme non vu" : "Marqué comme vu");
    } else if (v === "forget") {
      await c.clearResume(item.Id);
      el.remove();
      toast("Retiré de « Reprendre »");
    }
  } catch (e) {
    toast(e.message);
  }
}

/** Opens an unwatched film or series at random. */
export async function surpriseMe() {
  try {
    const r = await app.client.items({
      recursive: true, includeItemTypes: ["Movie", "Series"], sortBy: ["Random"], filters: ["IsUnplayed"], limit: 2,
    });
    const it = (r.Items || []).find((x) => x.Id !== session.surprise);
    if (!it) return toast("Tu as déjà tout vu !");
    const again = session.surprise && location.hash === `#/item/${session.surprise}`;
    session.surprise = it.Id;
    go(`#/item/${it.Id}`, { replace: !!again });
  } catch (e) {
    toast(e.message);
  }
}

export async function playTitle(item) {
  if (item.Type === "Series") {
    const next = await app.client.nextUp(1, item.Id).catch(() => []);
    if (next[0]) return startPlay(next[0], { startSeconds: resumeSeconds(next[0]) });
    return app.open(item);
  }
  startPlay(item, { startSeconds: resumeSeconds(item) });
}

export function startPlay(item, opts) {
  session.pendingPlay = opts;
  go(`#/play/${item.Id}`);
}
