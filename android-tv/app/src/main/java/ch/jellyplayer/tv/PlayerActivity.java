package ch.jellyplayer.tv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.KeyEvent;
import android.view.View;
import android.widget.Button;
import android.widget.SeekBar;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;
import org.videolan.libvlc.LibVLC;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.util.VLCVideoLayout;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Native player (libVLC): reads the original file like the PC app (Direct Play: HEVC, DTS,
 * TrueHD, PGS subtitles…, decoded by the box), reports the position to Jellyfin every 10 s
 * and on pause / seek / track change, and offers « Passer le générique ».
 *
 * Remote: OK = pause, ←/→ = −10 s / +30 s, ↑/↓ = controls, Back = stop.
 */
public class PlayerActivity extends Activity {
    static final String EXTRA_REQUEST = "request";
    static final String EXTRA_ENDED = "ended";
    static final String EXTRA_ITEM_ID = "itemId";

    private static final long PROGRESS_EVERY_MS = 10_000;
    private static final long OVERLAY_MS = 5_000;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService net = Executors.newSingleThreadExecutor();

    private LibVLC vlc;
    private MediaPlayer player;
    private Jellyfin jf;
    private JSONObject req;
    private String itemId;
    private String mediaSourceId;
    private String playSessionId = "";
    private final List<Tracks.Stream> streams = new ArrayList<>();
    private Integer audioIndex;
    private Integer subtitleIndex;
    private boolean tracksApplied;
    private boolean started;
    private boolean ended;
    private boolean stopped;

    private View overlay;
    private TextView title;
    private TextView time;
    private TextView status;
    private SeekBar seek;
    private Button playPause;
    private Button skip;

    private final Runnable hideOverlay = () -> overlay.setVisibility(View.GONE);
    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            updateTime();
            updateSkip();
            ui.postDelayed(this, 500);
        }
    };
    private final Runnable progress = new Runnable() {
        @Override
        public void run() {
            report("/Sessions/Playing/Progress");
            ui.postDelayed(this, PROGRESS_EVERY_MS);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_player);
        overlay = findViewById(R.id.overlay);
        title = findViewById(R.id.title);
        time = findViewById(R.id.time);
        status = findViewById(R.id.status);
        seek = findViewById(R.id.seek);
        playPause = findViewById(R.id.playpause);
        skip = findViewById(R.id.skip);

        try {
            req = new JSONObject(getIntent().getStringExtra(EXTRA_REQUEST));
            jf = new Jellyfin(req.getString("server"), req.getString("token"), req.getString("userId"),
                    req.getString("deviceId"));
            itemId = req.getString("itemId");
            mediaSourceId = req.getString("mediaSourceId");
            JSONArray s = req.optJSONArray("streams");
            for (int i = 0; s != null && i < s.length(); i++) {
                JSONObject o = s.getJSONObject(i);
                streams.add(new Tracks.Stream(o.getInt("Index"), o.optString("Type"), o.optBoolean("IsExternal")));
            }
            audioIndex = req.isNull("audioIndex") ? null : req.getInt("audioIndex");
            subtitleIndex = req.isNull("subtitleIndex") ? null : req.getInt("subtitleIndex");
        } catch (Exception e) {
            finishWith(false);
            return;
        }
        title.setText(req.optString("title"));
        status.setText("Chargement…");

        findViewById(R.id.back10).setOnClickListener(v -> seekBy(-10));
        findViewById(R.id.fwd30).setOnClickListener(v -> seekBy(30));
        playPause.setOnClickListener(v -> togglePause());
        findViewById(R.id.audio).setOnClickListener(v -> pickTrack(true));
        findViewById(R.id.subs).setOnClickListener(v -> pickTrack(false));
        skip.setOnClickListener(v -> skipSegment());

        ArrayList<String> options = new ArrayList<>();
        options.add("--network-caching=3000"); // old server, Wi-Fi: a little more buffer
        options.add("--audio-time-stretch");
        vlc = new LibVLC(this, options);
        player = new MediaPlayer(vlc);
        VLCVideoLayout layout = findViewById(R.id.video);
        player.attachViews(layout, null, true, false);
        player.setEventListener(this::onEvent);

        net.execute(() -> {
            try {
                playSessionId = jf.playSessionId(itemId);
            } catch (Exception e) {
                playSessionId = "";
            }
            ui.post(this::startMedia);
        });
    }

    private void startMedia() {
        if (isFinishing()) return;
        Media media = new Media(vlc, Uri.parse(jf.streamUrl(itemId, mediaSourceId)));
        media.setHWDecoderEnabled(true, false);
        double start = req.optDouble("startSeconds", 0);
        if (start > 0) media.addOption(":start-time=" + start);
        // External subtitles (Jellyfin lists them first): VLC appends them after the
        // embedded ones, in this order (see Tracks).
        JSONArray s = req.optJSONArray("streams");
        for (int i = 0; s != null && i < s.length(); i++) {
            JSONObject o = s.optJSONObject(i);
            if (o != null && "Subtitle".equals(o.optString("Type")) && o.optBoolean("IsExternal")) {
                media.addSlave(new Media.Slave(Media.Slave.Type.Subtitle, 4,
                        jf.subtitleUrl(itemId, mediaSourceId, o.optInt("Index"), o.optString("Codec"))));
            }
        }
        player.setMedia(media);
        media.release();
        player.play();
        showOverlay();
        ui.post(tick);
    }

    private void onEvent(MediaPlayer.Event ev) {
        switch (ev.type) {
            case MediaPlayer.Event.Playing:
                status.setText("");
                playPause.setText("Pause");
                applyTracks();
                if (!started) {
                    started = true;
                    report("/Sessions/Playing");
                    ui.postDelayed(progress, PROGRESS_EVERY_MS);
                } else {
                    report("/Sessions/Playing/Progress");
                }
                break;
            case MediaPlayer.Event.ESAdded:
                applyTracks();
                break;
            case MediaPlayer.Event.Paused:
                playPause.setText("Lecture");
                report("/Sessions/Playing/Progress");
                break;
            case MediaPlayer.Event.Buffering:
                status.setText(ev.getBuffering() < 100f ? String.format(Locale.FRANCE, "%.0f %%", ev.getBuffering()) : "");
                break;
            case MediaPlayer.Event.EndReached:
                ended = true;
                finishWith(true);
                break;
            case MediaPlayer.Event.EncounteredError:
                status.setText("Lecture impossible");
                break;
            default:
                break;
        }
    }

    /** Selects the audio / subtitle tracks chosen by the page (VF / VO rules). */
    private void applyTracks() {
        if (tracksApplied) return;
        int[] audioIds = ids(player.getAudioTracks());
        if (audioIds.length == 0) return;
        tracksApplied = true;
        if (audioIndex != null) {
            Integer id = Tracks.toVlc(streams, "Audio", audioIds, audioIndex);
            if (id != null) player.setAudioTrack(id);
        }
        int[] subIds = ids(player.getSpuTracks());
        Integer subId = subtitleIndex == null ? null : Tracks.toVlc(streams, "Subtitle", subIds, subtitleIndex);
        player.setSpuTrack(subId != null ? subId : -1);
    }

    private static int[] ids(MediaPlayer.TrackDescription[] tracks) {
        if (tracks == null) return new int[0];
        int[] out = new int[tracks.length];
        for (int i = 0; i < tracks.length; i++) out[i] = tracks[i].id;
        return out;
    }

    private long positionMs() {
        return player == null ? 0 : Math.max(0, player.getTime());
    }

    private void report(String path) {
        if (playSessionId == null || stopped && !path.endsWith("Stopped")) return;
        JSONObject body = Jellyfin.body(itemId, mediaSourceId, playSessionId,
                positionMs() * (Jellyfin.TICKS_PER_SECOND / 1000), player != null && !player.isPlaying(),
                audioIndex, subtitleIndex);
        net.execute(() -> jf.report(path, body));
    }

    private void seekBy(int seconds) {
        long target = Math.max(0, positionMs() + seconds * 1000L);
        long length = player.getLength();
        if (length > 0) target = Math.min(target, length - 1000);
        player.setTime(target);
        report("/Sessions/Playing/Progress");
        showOverlay();
    }

    private void togglePause() {
        if (player.isPlaying()) player.pause();
        else player.play();
        showOverlay();
    }

    /** Audio / subtitle menu with the French names computed by the page. */
    private void pickTrack(boolean audio) {
        JSONArray opts = req.optJSONArray(audio ? "audio" : "subtitles");
        if (opts == null || opts.length() == 0) return;
        String[] labels = new String[opts.length()];
        Integer[] values = new Integer[opts.length()];
        int checked = -1;
        Integer current = audio ? audioIndex : subtitleIndex;
        for (int i = 0; i < opts.length(); i++) {
            JSONObject o = opts.optJSONObject(i);
            labels[i] = o.optString("label");
            values[i] = o.isNull("index") ? null : o.optInt("index");
            if ((values[i] == null && current == null) || (values[i] != null && values[i].equals(current))) checked = i;
        }
        ui.removeCallbacks(hideOverlay);
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(audio ? "Audio" : "Sous-titres")
                .setSingleChoiceItems(labels, checked, (d, which) -> {
                    d.dismiss();
                    Integer v = values[which];
                    if (audio) {
                        Integer id = v == null ? null : Tracks.toVlc(streams, "Audio", ids(player.getAudioTracks()), v);
                        if (id != null) {
                            player.setAudioTrack(id);
                            audioIndex = v;
                        }
                    } else {
                        Integer id = v == null ? null : Tracks.toVlc(streams, "Subtitle", ids(player.getSpuTracks()), v);
                        player.setSpuTrack(id != null ? id : -1);
                        subtitleIndex = id != null ? v : null;
                    }
                    report("/Sessions/Playing/Progress");
                    showOverlay();
                })
                .setOnDismissListener(d -> showOverlay())
                .show();
    }

    // -- « Passer le générique » (Intro Skipper segments, sent by the page) ----------------

    private JSONObject currentSegment() {
        JSONArray segs = req.optJSONArray("segments");
        double t = positionMs() / 1000.0;
        for (int i = 0; segs != null && i < segs.length(); i++) {
            JSONObject s = segs.optJSONObject(i);
            if (s != null && t >= s.optDouble("start") && t < s.optDouble("end") - 1) return s;
        }
        return null;
    }

    private void updateSkip() {
        JSONObject seg = currentSegment();
        if (seg == null) {
            if (skip.getVisibility() == View.VISIBLE) {
                boolean hadFocus = skip.hasFocus();
                skip.setVisibility(View.GONE);
                if (hadFocus && overlay.getVisibility() == View.VISIBLE) playPause.requestFocus();
            }
            return;
        }
        skip.setText(seg.optString("label") + " ›");
        if (skip.getVisibility() != View.VISIBLE) {
            skip.setVisibility(View.VISIBLE);
            if (overlay.getVisibility() != View.VISIBLE) skip.requestFocus();
        }
    }

    private void skipSegment() {
        JSONObject seg = currentSegment();
        if (seg == null) return;
        player.setTime((long) (seg.optDouble("end") * 1000));
        report("/Sessions/Playing/Progress");
    }

    // -- overlay and remote --------------------------------------------------------------------

    private void showOverlay() {
        overlay.setVisibility(View.VISIBLE);
        if (!overlay.hasFocus() && !skip.hasFocus()) playPause.requestFocus();
        ui.removeCallbacks(hideOverlay);
        ui.postDelayed(hideOverlay, OVERLAY_MS);
    }

    private void updateTime() {
        if (player == null) return;
        long pos = positionMs();
        long len = Math.max(0, player.getLength());
        time.setText(fmt(pos) + " / " + fmt(len));
        if (len > 0) seek.setProgress((int) (pos * 1000 / len));
        seek.setMax(1000);
    }

    static String fmt(long ms) {
        long s = ms / 1000;
        return String.format(Locale.FRANCE, "%d:%02d:%02d", s / 3600, s % 3600 / 60, s % 60);
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent ev) {
        if (ev.getAction() == KeyEvent.ACTION_DOWN && overlay.getVisibility() == View.VISIBLE) {
            ui.removeCallbacks(hideOverlay);
            ui.postDelayed(hideOverlay, OVERLAY_MS);
        }
        return super.dispatchKeyEvent(ev);
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        boolean overlayShown = overlay.getVisibility() == View.VISIBLE;
        switch (keyCode) {
            case KeyEvent.KEYCODE_BACK:
                if (overlayShown) {
                    hideOverlay.run();
                    return true;
                }
                finishWith(false);
                return true;
            case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
            case KeyEvent.KEYCODE_MEDIA_PLAY:
            case KeyEvent.KEYCODE_MEDIA_PAUSE:
                togglePause();
                return true;
            case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD:
                seekBy(30);
                return true;
            case KeyEvent.KEYCODE_MEDIA_REWIND:
                seekBy(-10);
                return true;
            case KeyEvent.KEYCODE_MEDIA_STOP:
                finishWith(false);
                return true;
            default:
                break;
        }
        if (!overlayShown && !skip.hasFocus()) {
            switch (keyCode) {
                case KeyEvent.KEYCODE_DPAD_CENTER:
                case KeyEvent.KEYCODE_ENTER:
                    togglePause();
                    return true;
                case KeyEvent.KEYCODE_DPAD_LEFT:
                    seekBy(-10);
                    return true;
                case KeyEvent.KEYCODE_DPAD_RIGHT:
                    seekBy(30);
                    return true;
                case KeyEvent.KEYCODE_DPAD_UP:
                case KeyEvent.KEYCODE_DPAD_DOWN:
                    showOverlay();
                    return true;
                default:
                    break;
            }
        }
        return super.onKeyDown(keyCode, event);
    }

    private void finishWith(boolean reachedEnd) {
        if (stopped) return;
        if (player != null) report("/Sessions/Playing/Stopped");
        stopped = true;
        Intent data = new Intent();
        data.putExtra(EXTRA_ENDED, reachedEnd);
        data.putExtra(EXTRA_ITEM_ID, itemId);
        setResult(RESULT_OK, data);
        finish();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (player != null && player.isPlaying()) player.pause();
    }

    @Override
    protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        if (!stopped && player != null) {
            report("/Sessions/Playing/Stopped");
            stopped = true;
        }
        if (player != null) {
            player.stop();
            player.detachViews();
            player.release();
        }
        if (vlc != null) vlc.release();
        net.shutdown(); // queued reports still go out
        super.onDestroy();
    }
}
