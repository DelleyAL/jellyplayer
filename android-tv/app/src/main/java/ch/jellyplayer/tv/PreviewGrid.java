package ch.jellyplayer.tv;

import org.json.JSONObject;

/**
 * Jellyfin's « trickplay » pictures: one small picture every 10 s of film, stored on big sheets
 * of 10 × 10. Finds the sheet and the place on it for a moment of the film.
 */
final class PreviewGrid {
    final int size; // the width asked from the server, part of the address
    final int width;
    final int height;
    private final int columns;
    private final int rows;
    private final int count;
    private final long intervalMs;

    private PreviewGrid(int size, int width, int height, int columns, int rows, int count, long intervalMs) {
        this.size = size;
        this.width = width;
        this.height = height;
        this.columns = columns;
        this.rows = rows;
        this.count = count;
        this.intervalMs = intervalMs;
    }

    /** Null when the server has no (usable) pictures for this film. */
    static PreviewGrid of(int size, int width, int height, int columns, int rows, int count, long intervalMs) {
        boolean usable = size > 0 && width > 0 && height > 0 && columns > 0 && rows > 0 && count > 0 && intervalMs > 0;
        return usable ? new PreviewGrid(size, width, height, columns, rows, count, intervalMs) : null;
    }

    /** As sent by the page. */
    static PreviewGrid from(JSONObject o) {
        return o == null ? null : of(o.optInt("size"), o.optInt("width"), o.optInt("height"), o.optInt("columns"),
                o.optInt("rows"), o.optInt("count"), o.optLong("interval"));
    }

    /** The picture closest to this moment. */
    int picture(long ms) {
        return (int) Math.max(0, Math.min(count - 1, (ms + intervalMs / 2) / intervalMs));
    }

    int sheet(int picture) {
        return picture / (columns * rows);
    }

    int sheets() {
        return sheet(count - 1) + 1;
    }

    int left(int picture) {
        return picture % columns * width;
    }

    int top(int picture) {
        return picture % (columns * rows) / columns * height;
    }
}
