package ch.jellyplayer.tv;

import android.content.SharedPreferences;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/**
 * Asks Seerr for the page (« Demandes »): a page may not ask another site itself. The session is
 * a cookie, kept here for the Seerr that gave it and never sent to another one. Never logged.
 */
final class Seerr {
    private static final Pattern PATH = Pattern.compile("/api/v1/[^\\s#\\\\]*");
    private static final int TIMEOUT_MS = 20_000;

    interface Answer {
        /** `status` 0: no answer. */
        void got(int status, String text);
    }

    private final SharedPreferences kept;

    Seerr(SharedPreferences kept) {
        this.kept = kept;
    }

    /** Runs on its own thread, where `answer` is called too. */
    void ask(String server, String method, String path, String body, Answer answer) {
        new Thread(() -> {
            int status = 0;
            String text = "";
            try {
                if (!allowed(server, method, path)) throw new IOException("refused");
                HttpURLConnection c = (HttpURLConnection) new URL(server + path).openConnection();
                try {
                    c.setConnectTimeout(5000);
                    c.setReadTimeout(TIMEOUT_MS);
                    c.setInstanceFollowRedirects(false); // the cookie stays with this server
                    c.setUseCaches(false);
                    c.setRequestMethod(method);
                    String cookie = kept.getString(server, null);
                    if (cookie != null) c.setRequestProperty("Cookie", cookie);
                    if ("POST".equals(method)) {
                        byte[] data = body.getBytes(StandardCharsets.UTF_8);
                        if (data.length > 0) c.setRequestProperty("Content-Type", "application/json");
                        c.setDoOutput(true);
                        c.setFixedLengthStreamingMode(data.length);
                        try (OutputStream out = c.getOutputStream()) {
                            out.write(data);
                        }
                    }
                    int code = c.getResponseCode();
                    String fresh = session(c.getHeaderFields());
                    if (fresh != null) kept.edit().putString(server, fresh).apply();
                    text = read(code >= 400 ? c.getErrorStream() : c.getInputStream());
                    status = code;
                } finally {
                    c.disconnect();
                }
            } catch (IOException e) {
                status = 0;
            }
            answer.got(status, text);
        }, "seerr").start();
    }

    static boolean allowed(String server, String method, String path) {
        return server.matches("https?://[^/\\s@?#]+(/[^\\s?#]*)?")
                && ("GET".equals(method) || "POST".equals(method))
                && PATH.matcher(path).matches() && !path.contains("..");
    }

    /** « name=value » of the session cookie in an answer, or null. */
    static String session(Map<String, List<String>> headers) {
        for (Map.Entry<String, List<String>> h : headers.entrySet()) {
            if (!"Set-Cookie".equalsIgnoreCase(h.getKey())) continue; // the status line has no name
            for (String cookie : h.getValue())
                if (cookie.startsWith("connect.sid=")) return cookie.split(";", 2)[0];
        }
        return null;
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "";
        try (InputStream from = in) {
            ByteArrayOutputStream all = new ByteArrayOutputStream();
            byte[] part = new byte[16_384];
            for (int n; (n = from.read(part)) > 0; ) all.write(part, 0, n);
            return new String(all.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
