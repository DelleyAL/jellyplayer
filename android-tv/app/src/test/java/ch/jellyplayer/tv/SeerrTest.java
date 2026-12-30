package ch.jellyplayer.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.SharedPreferences;

import org.junit.Test;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.Proxy;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

/** « Demandes ». */
public class SeerrTest {
    private static final String SERVER = "http://seerr.example:5055";

    @Test
    public void onlyTheApiOfSeerrIsAsked() {
        assertTrue(Seerr.allowed(SERVER, "GET", "/api/v1/search?query=l%27%C3%AEle%20aux&language=fr"));
        assertTrue(Seerr.allowed("https://example.org/seerr", "POST", "/api/v1/request"));
        assertFalse(Seerr.allowed(SERVER, "DELETE", "/api/v1/request/1"));
        assertFalse(Seerr.allowed(SERVER, "GET", "/api/v1/../../other"));
        assertFalse(Seerr.allowed(SERVER, "GET", "/login"));
        assertFalse(Seerr.allowed(SERVER, "GET", "@elsewhere/api/v1/status"));
        assertFalse(Seerr.allowed("file:///data", "GET", "/api/v1/status"));
        assertFalse(Seerr.allowed("", "GET", "/api/v1/status"));
    }

    @Test
    public void sessionIsReadFromTheAnswer() {
        Map<String, List<String>> headers = new HashMap<>();
        headers.put(null, Collections.singletonList("HTTP/1.1 200 OK"));
        assertNull(Seerr.session(headers));
        headers.put("set-cookie", Arrays.asList("other=1; Path=/", "connect.sid=s%3Aabc.def; Path=/; HttpOnly"));
        assertEquals("connect.sid=s%3Aabc.def", Seerr.session(headers));
    }

    /** Saved settings, in memory: only what {@link Seerr} uses. */
    private static SharedPreferences memory(Map<String, String> kept) {
        ClassLoader loader = SeerrTest.class.getClassLoader();
        Object editor = Proxy.newProxyInstance(loader, new Class<?>[]{SharedPreferences.Editor.class}, (self, m, a) -> {
            if (m.getName().equals("putString")) kept.put((String) a[0], (String) a[1]);
            return m.getName().equals("putString") ? self : null;
        });
        return (SharedPreferences) Proxy.newProxyInstance(loader, new Class<?>[]{SharedPreferences.class},
                (self, m, a) -> m.getName().equals("edit") ? editor : kept.getOrDefault((String) a[0], (String) a[1]));
    }

    @Test
    public void theSessionComesBackToItsServerOnly() throws Exception {
        List<String> cookies = Collections.synchronizedList(new ArrayList<>());
        try (ServerSocket socket = new ServerSocket(0)) {
            Thread server = new Thread(() -> {
                for (int i = 0; i < 3; i++) {
                    try (Socket s = socket.accept()) {
                        BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
                        String cookie = "none";
                        for (String line; (line = in.readLine()) != null && !line.isEmpty(); )
                            if (line.startsWith("Cookie: ")) cookie = line.substring(8);
                        cookies.add(cookie);
                        String body = i == 0 ? "{\"id\":1}" : "{\"title\":\"L'\u00cele\"}";
                        s.getOutputStream().write(("HTTP/1.1 " + (i == 0 ? "200 OK" : "404 Not Found") + "\r\nContent-Length: "
                                + body.getBytes(StandardCharsets.UTF_8).length + (i == 0 ? "\r\nSet-Cookie: connect.sid=abc; Path=/" : "")
                                + "\r\nConnection: close\r\n\r\n" + body).getBytes(StandardCharsets.UTF_8));
                    } catch (Exception e) {
                        cookies.add(e.toString());
                    }
                }
            });
            server.start();
            Seerr seerr = new Seerr(memory(new HashMap<>()));
            LinkedBlockingQueue<String> answers = new LinkedBlockingQueue<>();
            Seerr.Answer answer = (status, text) -> answers.add(status + " " + text);
            String here = "http://127.0.0.1:" + socket.getLocalPort();
            seerr.ask(here, "GET", "/api/v1/auth/me", "", answer);
            assertEquals("200 {\"id\":1}", answers.poll(10, TimeUnit.SECONDS));
            seerr.ask(here, "GET", "/api/v1/movie/1", "", answer);
            assertEquals("404 {\"title\":\"L'\u00cele\"}", answers.poll(10, TimeUnit.SECONDS));
            seerr.ask(here.replace("127.0.0.1", "localhost"), "GET", "/api/v1/movie/1", "", answer);
            answers.poll(10, TimeUnit.SECONDS);
            assertEquals(Arrays.asList("none", "connect.sid=abc", "none"), cookies);
            seerr.ask(here, "GET", "/other", "", answer);
            assertEquals("0 ", answers.poll(10, TimeUnit.SECONDS));
        }
    }
}
