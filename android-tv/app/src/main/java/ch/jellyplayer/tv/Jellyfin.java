package ch.jellyplayer.tv;

import android.util.Log;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;

/**
 * Minimal Jellyfin client for the player: PlaybackInfo and the playback reports.
 * Auth with the {@code Authorization: MediaBrowser ...} header only. Never logs the token.
 */
final class Jellyfin {
    private static final String TAG = "JellyPlayer";
    static final long TICKS_PER_SECOND = 10_000_000L;

    final String server;
    private final String token;
    final String userId;
    private final String deviceId;

    Jellyfin(String server, String token, String userId, String deviceId) {
        this.server = server.replaceAll("/+$", "");
        this.token = token;
        this.userId = userId;
        this.deviceId = deviceId;
    }

    private static String quote(String v) {
        return v.replace("\\", "").replace("\"", "").replace(",", " ");
    }

    String authHeader() {
        return "MediaBrowser Client=\"JellyPlayer\", Device=\"" + quote(android.os.Build.MODEL)
                + "\", DeviceId=\"" + quote(deviceId) + "\", Version=\"" + BuildConfig.VERSION_NAME + "\", Token=\"" + quote(token) + "\"";
    }

    static String enc(String v) {
        try {
            return URLEncoder.encode(v, "UTF-8");
        } catch (Exception e) {
            return v;
        }
    }

    /** Original file, never transcoded. Needs the auth header, or {@link #withKey}. */
    String streamUrl(String itemId, String mediaSourceId) {
        return server + "/Videos/" + itemId + "/stream?static=true&mediaSourceId=" + enc(mediaSourceId);
    }

    String subtitleUrl(String itemId, String mediaSourceId, int index, String codec) {
        String c = codec == null ? "srt" : codec.toLowerCase();
        String fmt = c.equals("subrip") ? "srt" : c.equals("webvtt") ? "vtt" : c;
        return server + "/Videos/" + itemId + "/" + mediaSourceId + "/Subtitles/" + index + "/Stream." + fmt;
    }

    /** For libVLC, which cannot send headers. */
    String withKey(String url) {
        return url + (url.contains("?") ? "&" : "?") + "ApiKey=" + enc(token);
    }

    JSONObject request(String method, String path, JSONObject body) throws Exception {
        String text = new String(bytes(method, path, body), StandardCharsets.UTF_8);
        return text.isEmpty() ? new JSONObject() : new JSONObject(text);
    }

    private byte[] bytes(String method, String path, JSONObject body) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(server + path).openConnection();
        c.setRequestMethod(method);
        c.setConnectTimeout(5000);
        c.setReadTimeout(15000);
        c.setRequestProperty("Authorization", authHeader());
        if (body != null) {
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            try (OutputStream out = c.getOutputStream()) {
                out.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
        }
        int code = c.getResponseCode();
        if (code >= 400) {
            c.disconnect();
            throw new Exception("Erreur serveur " + code + " sur " + path);
        }
        try (InputStream in = c.getInputStream()) {
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            byte[] chunk = new byte[8192];
            int n;
            while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
            return buf.toByteArray();
        } finally {
            c.disconnect();
        }
    }

    /** PlaySessionId of a new playback (PlaybackInfo is only used for that, as on the PC). */
    String playSessionId(String itemId) throws Exception {
        JSONObject r = request("GET", "/Items/" + itemId + "/PlaybackInfo?userId=" + enc(userId), null);
        return r.optString("PlaySessionId", "");
    }

    static String previewPath(String itemId, String mediaSourceId, int size, int sheet) {
        return "/Videos/" + itemId + "/Trickplay/" + size + "/" + sheet + ".jpg?mediaSourceId=" + enc(mediaSourceId);
    }

    /** A sheet of preview pictures, see {@link PreviewGrid}. */
    byte[] previewSheet(String itemId, String mediaSourceId, int size, int sheet) throws Exception {
        return bytes("GET", previewPath(itemId, mediaSourceId, size, sheet), null);
    }

    static JSONObject body(String itemId, String mediaSourceId, String playSessionId, long positionTicks,
                           boolean paused, Integer audioIndex, Integer subtitleIndex) {
        JSONObject b = new JSONObject();
        try {
            b.put("ItemId", itemId);
            b.put("MediaSourceId", mediaSourceId);
            b.put("PlaySessionId", playSessionId);
            b.put("PlayMethod", "DirectPlay");
            b.put("CanSeek", true);
            b.put("IsPaused", paused);
            b.put("PositionTicks", positionTicks);
            b.put("SubtitleStreamIndex", subtitleIndex == null ? -1 : subtitleIndex);
            if (audioIndex != null) b.put("AudioStreamIndex", audioIndex);
        } catch (Exception ignored) {
            // cannot happen with these values
        }
        return b;
    }

    /** Sends a playback log to the server's log folder. */
    void sendLog(String text) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(server + "/ClientLog/Document").openConnection();
            c.setRequestMethod("POST");
            c.setConnectTimeout(5000);
            c.setReadTimeout(10000);
            c.setRequestProperty("Authorization", authHeader());
            c.setRequestProperty("Content-Type", "text/plain");
            c.setDoOutput(true);
            try (OutputStream out = c.getOutputStream()) {
                out.write(text.getBytes(StandardCharsets.UTF_8));
            }
            if (c.getResponseCode() >= 400) Log.w(TAG, "Journal refusé : " + c.getResponseCode());
            c.disconnect();
        } catch (Exception e) {
            Log.w(TAG, "Journal non envoyé (" + e.getClass().getSimpleName() + ")");
        }
    }

    void report(String path, JSONObject body) {
        try {
            request("POST", path, body);
        } catch (Exception e) {
            Log.w(TAG, "Rapport de lecture non envoyé : " + path + " (" + e.getMessage() + ")");
        }
    }
}
