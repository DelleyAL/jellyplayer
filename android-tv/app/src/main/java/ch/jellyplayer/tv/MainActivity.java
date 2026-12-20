package ch.jellyplayer.tv;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.KeyEvent;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.WebViewAssetLoader;

import org.json.JSONObject;

/**
 * Hosts the web app (assets/web, same code as the iPhone / iPad version) in a WebView.
 * The page hands playback to {@link PlayerActivity} through the {@code JellyNative} bridge,
 * so files are read as they are (Direct Play), like on the PC.
 */
public class MainActivity extends Activity {
    static final String ORIGIN = "https://appassets.androidplatform.net";
    private static final int PLAY_REQUEST = 1;

    private WebView web;

    @SuppressLint({"SetJavaScriptEnabled", "JavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        web = new WebView(this);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true); // login kept in localStorage (token, never the password)
        s.setMediaPlaybackRequiresUserGesture(false);
        // The page comes from https://appassets…, the Jellyfin server is plain http on the LAN.
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return loader.shouldInterceptRequest(request.getUrl());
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

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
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
        if (requestCode != PLAY_REQUEST) return;
        boolean ended = data != null && data.getBooleanExtra(PlayerActivity.EXTRA_ENDED, false);
        String itemId = data != null ? data.getStringExtra(PlayerActivity.EXTRA_ITEM_ID) : null;
        JSONObject result = new JSONObject();
        try {
            result.put("ended", ended);
            result.put("itemId", itemId);
        } catch (Exception ignored) {
            // cannot happen with these values
        }
        web.evaluateJavascript("window.jellyNativeDone && jellyNativeDone(" + result + ")", null);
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

        @JavascriptInterface
        public void setServer(String url) {
            // nothing to keep natively for now: the page owns the session
        }
    }
}
