package ch.jellyplayer.tv;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.HttpResponseCache;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.IOException;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Arrays;
import java.util.HashMap;
import java.util.regex.Pattern;

/**
 * Hosts the web app (assets/web, same code as the iPhone / iPad version) in a WebView.
 * The page hands playback to {@link PlayerActivity} through the {@code JellyNative} bridge,
 * so files are read as they are (Direct Play), like on the PC.
 */
public class MainActivity extends Activity {
    static final String ORIGIN = "https://appassets.androidplatform.net";
    private static final int PLAY_REQUEST = 1;
    private static final int INSTALL_PERMISSION_REQUEST = 2;

    private static final String IMAGES = "/jf";
    private static final Pattern IMAGE_PATH = Pattern.compile("/Items/[^/]+/Images/[A-Za-z]+|/UserImage");
    private static final long IMAGE_CACHE_BYTES = 200L * 1024 * 1024;

    private WebView web;
    private TextView loading; // from one episode to the next: hides the page
    private volatile String server = "";
    private Seerr seerr;
    private String[] update; // {address, checksum} waiting for the permission to install

    @SuppressLint({"SetJavaScriptEnabled", "JavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        try {
            HttpResponseCache.install(new File(getCacheDir(), "images"), IMAGE_CACHE_BYTES);
        } catch (IOException ignored) {
            // no disk cache: pictures are downloaded again
        }
        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0)
            WebView.setWebContentsDebuggingEnabled(true); // debug builds only
        seerr = new Seerr(getSharedPreferences("seerr", MODE_PRIVATE));
        web = new WebView(this);
        loading = new TextView(this);
        loading.setText("Chargement…"); // as in the player
        loading.setTextColor(getColor(R.color.text));
        loading.setTextSize(20);
        loading.setGravity(Gravity.CENTER);
        loading.setBackgroundColor(Color.BLACK);
        loading.setVisibility(View.GONE);
        FrameLayout screen = new FrameLayout(this);
        screen.addView(web);
        screen.addView(loading);
        setContentView(screen);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true); // login kept in localStorage (token, never the password)
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUseWideViewPort(true); // follow the page's viewport (1280 px wide on TV)
        s.setLoadWithOverviewMode(true);
        // The page comes from https://appassets…, the Jellyfin server is plain http on the LAN.
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                String path = url.getPath();
                if (path != null && path.startsWith(IMAGES + "/") && ORIGIN.equals(url.getScheme() + "://" + url.getHost()))
                    return image(path.substring(IMAGES.length()), url.getEncodedQuery());
                return loader.shouldInterceptRequest(url);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (ORIGIN.equals(url.getScheme() + "://" + url.getHost())) return false;
                // Trailers and other links: let Android open them (YouTube app…).
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, url));
                } catch (Exception ignored) {
                    // no app for this link
                }
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient());
        web.addJavascriptInterface(new Bridge(), "JellyNative");
        web.setFocusable(true);
        web.requestFocus();
        if (savedInstanceState == null) web.loadUrl(ORIGIN + "/assets/web/index.html");
        else web.restoreState(savedInstanceState);
    }

    /**
     * Pictures of the Jellyfin server, read natively: the WebView does not show http pictures
     * in an https page. Only picture paths go through, without any token.
     */
    private WebResourceResponse image(String path, String query) {
        if (server.isEmpty() || !IMAGE_PATH.matcher(path).matches()) return notFound();
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(server + path + (query == null ? "" : "?" + query))
                    .openConnection();
            c.setConnectTimeout(5000);
            c.setReadTimeout(15000);
            if (c.getResponseCode() != 200) {
                c.disconnect();
                return notFound();
            }
            String type = c.getContentType();
            return new WebResourceResponse(type == null ? "image/jpeg" : type.split(";")[0].trim(), null,
                    c.getInputStream());
        } catch (IOException e) {
            return notFound();
        }
    }

    private static WebResourceResponse notFound() {
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not Found", new HashMap<>(),
                new ByteArrayInputStream(new byte[0]));
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    private void showLoading(boolean on) {
        loading.setVisibility(on ? View.VISIBLE : View.GONE);
    }

    /** The next player is open (or the app was left): the page can come back underneath. */
    @Override
    protected void onStop() {
        super.onStop();
        showLoading(false);
    }

    /** Behind the loading screen, the page gets no key but Back. */
    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        boolean hidden = loading.getVisibility() == View.VISIBLE;
        if (hidden && event.getKeyCode() == KeyEvent.KEYCODE_BACK) showLoading(false);
        else if (hidden && !event.isSystem()) return true;
        return super.dispatchKeyEvent(event);
    }

    /** Back key: the page goes back (closes a menu, previous page); at home, quit. */
    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK) {
            web.evaluateJavascript("window.jellyBack ? jellyBack() : false", value -> {
                if (!"true".equals(value)) finish();
            });
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == INSTALL_PERMISSION_REQUEST && update != null) {
            if (mayInstall()) download();
            else tellUpdate(Updater.FAILED, 0, "Il faut autoriser JellyPlayer à installer des applis.");
        }
        if (requestCode != PLAY_REQUEST) return;
        boolean ended = data != null && data.getBooleanExtra(PlayerActivity.EXTRA_ENDED, false);
        String itemId = data != null ? data.getStringExtra(PlayerActivity.EXTRA_ITEM_ID) : null;
        boolean next = data != null && data.getBooleanExtra(PlayerActivity.EXTRA_NEXT, false);
        showLoading(next); // now: the page would be seen before it hears of it
        JSONObject result = new JSONObject();
        try {
            result.put("ended", ended);
            result.put("next", next);
            result.put("itemId", itemId);
            if (data != null && data.hasExtra(PlayerActivity.EXTRA_AUDIO))
                result.put("audioIndex", data.getIntExtra(PlayerActivity.EXTRA_AUDIO, -1));
            if (data != null && data.hasExtra(PlayerActivity.EXTRA_SUBTITLE)) {
                int index = data.getIntExtra(PlayerActivity.EXTRA_SUBTITLE, PlayerActivity.NO_SUBTITLE);
                result.put("subtitleIndex", index == PlayerActivity.NO_SUBTITLE ? JSONObject.NULL : index);
            }
        } catch (Exception ignored) {
            // cannot happen with these values
        }
        web.evaluateJavascript("window.jellyNativeDone ? (jellyNativeDone(" + result + "), true) : false", heard -> {
            if (!"true".equals(heard)) showLoading(false); // the page was loaded again meanwhile
        });
    }

    // -- « Mettre à jour » -----------------------------------------------------------------------

    private boolean mayInstall() {
        return Build.VERSION.SDK_INT < 26 || getPackageManager().canRequestPackageInstalls();
    }

    private void startUpdate() {
        if (mayInstall()) {
            download();
            return;
        }
        tellUpdate("permission", 0, "");
        try {
            startActivityForResult(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + getPackageName())), INSTALL_PERMISSION_REQUEST);
        } catch (ActivityNotFoundException e) {
            tellUpdate(Updater.FAILED, 0, "Dans les réglages de la box, autorise JellyPlayer à installer des applis inconnues.");
        }
    }

    private void download() {
        String[] u = update;
        update = null;
        new Thread(() -> Updater.run(getApplicationContext(), u[0], u[1],
                (state, percent, message) -> runOnUiThread(() -> tellUpdate(state, percent, message))), "update").start();
    }

    private void tellUpdate(String state, int percent, String message) {
        if (isDestroyed()) return;
        JSONObject step = new JSONObject();
        try {
            step.put("state", state).put("percent", percent).put("message", message);
        } catch (JSONException ignored) {
            // cannot happen with these values
        }
        web.evaluateJavascript("window.jellyUpdate && jellyUpdate(" + step + ")", null);
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    /** Called by the page (js/player.js). Runs on a WebView thread. */
    private class Bridge {
        @JavascriptInterface
        public void play(String json) {
            runOnUiThread(() -> {
                Intent i = new Intent(MainActivity.this, PlayerActivity.class);
                i.putExtra(PlayerActivity.EXTRA_REQUEST, json);
                startActivityForResult(i, PLAY_REQUEST);
            });
        }

        /** Black screen over the page, from one episode to the next. */
        @JavascriptInterface
        public void showLoading(boolean on) {
            runOnUiThread(() -> MainActivity.this.showLoading(on));
        }

        @JavascriptInterface
        public void setServer(String url) {
            server = url == null ? "" : url.replaceAll("/+$", "");
        }

        @JavascriptInterface
        public int versionCode() {
            return BuildConfig.VERSION_CODE;
        }

        @JavascriptInterface
        public String versionName() {
            return BuildConfig.VERSION_NAME;
        }

        /** Steps come back through {@code jellyUpdate(...)}. */
        @JavascriptInterface
        public void installUpdate(String address, String sha256) {
            runOnUiThread(() -> {
                update = new String[]{address, sha256};
                startUpdate();
            });
        }

        /** One question to Seerr (js/seerr.js); the answer comes back through {@code jellySeerr(...)}. */
        @JavascriptInterface
        public void seerr(int call, String server, String method, String path, String body) {
            seerr.ask(server, method, path, body, (status, text) -> runOnUiThread(() -> {
                if (!isDestroyed())
                    web.evaluateJavascript("jellySeerr(" + call + "," + status + "," + JSONObject.quote(text) + ")", null);
            }));
        }

        /** Names of the video players, for the settings page. */
        @JavascriptInterface
        public String videoModes() {
            return new JSONArray(Arrays.asList(PlayerActivity.VIDEO_LABELS)).toString();
        }

        /** Where the page reads the server's pictures, see {@link #image}. */
        @JavascriptInterface
        public String imageBase() {
            return ORIGIN + IMAGES;
        }
    }
}
