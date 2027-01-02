package ch.jellyplayer.tv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Native player: reads the original file like the PC app (Direct Play), with Android's player
 * ({@link ExoEngine}) or libVLC as a fallback. Reports the position to Jellyfin every 10 s
 * and on pause / seek / track change, and offers « Passer le générique ».
 *
 * Remote, as on Netflix: OK = pause. ←/→ = the film waits while the bar moves by −10 s / +30 s
 * (presses add up, held = faster and faster, see {@link Scrub}) with a picture of the place
 * ({@link Previews}); OK = play there, Back = stay here. ↓ = buttons, Back = stop.
 */
public class PlayerActivity extends Activity {
    static final String EXTRA_REQUEST = "request";
    static final String EXTRA_ENDED = "ended";
    static final String EXTRA_NEXT = "next";
    static final String EXTRA_ITEM_ID = "itemId";
    /** Tracks chosen by hand in the menus (absent: none), kept by the page for the series. */
    static final String EXTRA_AUDIO = "audioIndex";
    static final String EXTRA_SUBTITLE = "subtitleIndex"; // NO_SUBTITLE: turned off
    static final int NO_SUBTITLE = -1;

    private static final long PROGRESS_EVERY_MS = 10_000;
    private static final long OVERLAY_MS = 5_000;
    /** Buttons −10 s / +30 s: the film jumps this long after the last press. */
    private static final long JUMP_AFTER_PRESS_MS = 700;
    private static final int PREVIEW_WIDTH_DP = 256;
    /** VLC gives its old position for a moment after a jump. */
    private static final long JUMP_SETTLES_MS = 2_000;
    /** This long without a new picture although the film is downloaded: try the next mode. */
    private static final long NO_PICTURE_MS = 6_000;
    /** Pictures moving for this long: the mode works, keep it for this film or series. */
    private static final long WORKS_MS = 15_000;
    private static final long LOG_EVERY_MS = 5_000;

    // How the video is played.
    private static final int VIDEO_EXO = 0;
    private static final int VIDEO_EXO_STRONG = 1;
    private static final int VIDEO_EXO_ASYNC = 2;
    static final int VIDEO_EXO_TUNNEL = 3;
    static final int VIDEO_VLC = 4;
    static final int VIDEO_SOFTWARE = 5;
    /**
     * The mode tried after each one. Tunnel and VLC with the box decoder are only chosen by hand:
     * their picture counters cannot be trusted (VLC counts pictures while the screen is frozen).
     */
    static final int[] NEXT_MODE = {VIDEO_EXO_STRONG, VIDEO_EXO_ASYNC, VIDEO_SOFTWARE, VIDEO_SOFTWARE,
            VIDEO_SOFTWARE, -1};
    static final String[] VIDEO_LABELS = {
            "Android (normal)", "Android, en-têtes simplifiés", "Android, mode asynchrone", "Android, mode tunnel", "VLC",
            "VLC sans le décodeur de la box (lent)"};
    /** Mode found to work for a film or series (+ its id). Modes chosen by hand were in "mode3:". */
    private static final String PREF_VIDEO_MODE = "mode4:";
    static final int VIDEO_AUTO = -1;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService net = Executors.newSingleThreadExecutor();

    private ViewGroup video;
    private Engine player;
    private Jellyfin jf;
    private JSONObject req;
    private String itemId;
    private String mediaSourceId;
    private String playSessionId = "";
    private final List<Tracks.Stream> streams = new ArrayList<>();
    private Integer audioIndex;
    private Integer pickedAudio; // chosen in the menu
    private Integer subtitleIndex;
    private boolean pickedSubtitle; // chosen in the menu, or turned off
    private boolean tracksApplied;
    private boolean started;
    private boolean ended;
    private boolean stopped;
    private boolean watched; // left during the end credits
    private int videoMode;
    private int chosenMode = VIDEO_AUTO; // in the app's settings
    private boolean firstOverlay = true;
    private long noPictureMs; // time spent playing since the last new picture
    private int lastPictures;
    private long worksMs;
    private long sinceLogMs;
    private String modeKey = "";

    static final float[] SPEEDS = {0.75f, 1f, 1.25f, 1.5f, 1.75f, 2f};
    static final String[] SPEED_LABELS = {"0,75×", "Normale", "1,25×", "1,5×", "1,75×", "2×"};
    static final int SLEEP_AT_END = -1;
    static final int[] SLEEP_MINUTES = {0, SLEEP_AT_END, 15, 30, 45, 60, 90};
    static final String[] SLEEP_LABELS =
            {"Désactivé", "À la fin du film ou de l'épisode", "15 min", "30 min", "45 min", "1 h", "1 h 30"};
    private int speedChoice = 1;
    // Static: a timer started during an episode goes on during the next one.
    private static int sleepChoice;
    private static long sleepDeadline;
    private final Runnable sleep = () -> {
        sleepChoice = 0;
        resumeOnCancel = false;
        if (player != null && !player.isPaused()) player.pause();
        Toast.makeText(this, "Minuteur : lecture en pause. Bonne nuit !", Toast.LENGTH_LONG).show();
        showOverlay();
    };
    private final PlayLog log = new PlayLog();

    private View overlay;
    private TextView title;
    private TextView time;
    private TextView status;
    private SeekBar seek;
    private Button playPause;
    private Button skip;
    private TextView bubble;
    private TextView hint;
    private View buttons;
    private ImageView preview;
    private Previews previews; // null: the server has no pictures of this film

    private final Scrub scrub = new Scrub();
    private final Runnable jump = () -> jumpToTarget(false);
    private boolean choosing; // on the bar: the film waits for OK or Back
    private boolean resumeOnCancel;
    private long lastMoveMs;
    private long lastJumpAtMs = -JUMP_SETTLES_MS;
    private long lastJumpToMs;
    private int swallowedKey; // pressed for the bar: its release is not for the buttons

    private final Runnable hideOverlay = () -> overlay.setVisibility(View.GONE);
    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            updateTime();
            updateSkip();
            checkPicture();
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
        bubble = findViewById(R.id.bubble);
        hint = findViewById(R.id.hint);
        buttons = findViewById(R.id.buttons);
        preview = findViewById(R.id.preview);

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

        preparePreviews();
        findViewById(R.id.back10).setOnClickListener(v -> press(false));
        findViewById(R.id.fwd30).setOnClickListener(v -> press(true));
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() { // finger or mouse
            @Override
            public void onProgressChanged(SeekBar bar, int seconds, boolean fromUser) {
                if (!fromUser || !scrub.active()) return;
                scrub.moveTo(seconds * 1000L);
                showTarget();
            }

            @Override
            public void onStartTrackingTouch(SeekBar bar) {
                choose();
            }

            @Override
            public void onStopTrackingTouch(SeekBar bar) {
                jumpToTarget(resumeOnCancel);
            }
        });
        playPause.setOnClickListener(v -> togglePause());
        findViewById(R.id.audio).setOnClickListener(v -> pickTrack(true));
        findViewById(R.id.subs).setOnClickListener(v -> pickTrack(false));
        findViewById(R.id.options).setOnClickListener(v -> pickOption());
        JSONArray all = req.optJSONArray("streams");
        for (int i = 0; all != null && i < all.length(); i++) {
            JSONObject o = all.optJSONObject(i);
            if (o == null) continue;
            log.add("stream " + o.optInt("Index") + " " + o.optString("Type") + " " + o.optString("Codec")
                    + (o.optBoolean("IsExternal") ? " external" : ""));
        }
        log.add("chosen: audio " + audioIndex + ", subtitle " + subtitleIndex + ", start " + req.optDouble("startSeconds", 0));
        // Per film or series: a file the decoder dislikes must not change how the others play.
        modeKey = PREF_VIDEO_MODE + req.optString("groupId", itemId);
        chosenMode = req.optInt("videoMode", VIDEO_AUTO);
        videoMode = startMode(chosenMode, getPreferences(MODE_PRIVATE).getInt(modeKey, VIDEO_EXO));
        net.execute(log::addDevice);
        skip.setOnClickListener(v -> skipSegment());
        long left = sleepDeadline - android.os.SystemClock.elapsedRealtime();
        if (SLEEP_MINUTES[sleepChoice] <= 0 || left <= 0) sleepChoice = 0;
        else ui.postDelayed(sleep, left);

        video = findViewById(R.id.video);

        net.execute(() -> {
            try {
                playSessionId = jf.playSessionId(itemId);
            } catch (Exception e) {
                playSessionId = "";
            }
            ui.post(() -> {
                if (isFinishing()) return;
                startMedia(req.optDouble("startSeconds", 0));
                ui.post(tick);
            });
        });
    }

    /** The mode of the settings, or else the one that worked for this film or series. */
    static int startMode(int chosen, int worked) {
        if (chosen >= 0 && chosen < NEXT_MODE.length) return chosen;
        return worked >= 0 && worked < NEXT_MODE.length ? worked : VIDEO_EXO;
    }

    private void startMedia(double start) {
        endMove();
        tracksApplied = false;
        noPictureMs = 0;
        lastPictures = 0;
        worksMs = 0;
        log.add("== mode " + videoMode + " (" + VIDEO_LABELS[videoMode] + ") from " + start + " s");
        List<String[]> external = new ArrayList<>(); // {path, codec}, Jellyfin's order
        JSONArray s = req.optJSONArray("streams");
        for (int i = 0; s != null && i < s.length(); i++) {
            JSONObject o = s.optJSONObject(i);
            if (o != null && "Subtitle".equals(o.optString("Type")) && o.optBoolean("IsExternal"))
                external.add(new String[]{jf.subtitleUrl(itemId, mediaSourceId, o.optInt("Index"), o.optString("Codec")),
                        o.optString("Codec")});
        }
        String url = jf.streamUrl(itemId, mediaSourceId);
        if (videoMode <= VIDEO_EXO_TUNNEL) {
            ExoEngine.Codec codec = videoMode == VIDEO_EXO_TUNNEL ? ExoEngine.Codec.TUNNEL
                    : videoMode == VIDEO_EXO_ASYNC ? ExoEngine.Codec.ASYNC : ExoEngine.Codec.SYNC;
            HevcHeaders.Mode headers = videoMode == VIDEO_EXO ? HevcHeaders.Mode.LATENCY : HevcHeaders.Mode.STRONG;
            player = new ExoEngine(this, video, url, jf.authHeader(), streams, external, codec, headers, log, events());
        } else {
            List<String> urls = new ArrayList<>();
            for (String[] e : external) urls.add(jf.withKey(e[0]));
            player = new VlcEngine(this, video, jf.withKey(url), streams, urls, videoMode == VIDEO_SOFTWARE, events());
        }
        status.setText("Chargement…");
        player.open(start);
        if (speedChoice != 1) player.setSpeed(SPEEDS[speedChoice]);
        showOverlay();
    }

    /** Downloaded but no new picture (black, frozen or endless loading): next video mode. */
    private void checkPicture() {
        if (player == null || stopped) return;
        sinceLogMs += 500;
        if (sinceLogMs >= LOG_EVERY_MS) {
            sinceLogMs = 0;
            log.add(player.describe());
        }
        if (player.isPaused()) return;
        int pictures = Math.max(0, player.picturesShown());
        if (pictures != lastPictures) {
            noPictureMs = 0;
            worksMs += 500;
            if (worksMs == WORKS_MS) {
                log.add("mode " + videoMode + " works");
                if (chosenMode == VIDEO_AUTO) getPreferences(MODE_PRIVATE).edit().putInt(modeKey, videoMode).apply();
                sendLog();
            }
        } else if (player.hasData()) {
            noPictureMs += 500;
        }
        lastPictures = pictures;
        if (noPictureMs >= NO_PICTURE_MS && NEXT_MODE[videoMode] >= 0) {
            log.add("stuck: " + player.describe());
            setVideoMode(NEXT_MODE[videoMode]);
        }
    }

    private void sendLog() {
        String text = log.toString();
        net.execute(() -> jf.sendLog(text));
    }

    private void setVideoMode(int mode) {
        double position = Math.max(positionMs() / 1000.0, started ? 0 : req.optDouble("startSeconds", 0));
        videoMode = mode;
        Toast.makeText(this, "Problème d'image, autre lecteur : " + VIDEO_LABELS[mode], Toast.LENGTH_LONG).show();
        player.release();
        startMedia(position);
    }

    /** Speed and sleep timer. */
    private void pickOption() {
        menu("Options", new String[]{"Vitesse : " + SPEED_LABELS[speedChoice], "Minuteur : " + SLEEP_LABELS[sleepChoice]}, -1,
                which -> {
                    if (which == 0) {
                        menu("Vitesse de lecture", SPEED_LABELS, speedChoice, v -> {
                            speedChoice = v;
                            if (player != null) player.setSpeed(SPEEDS[v]);
                        });
                    } else {
                        menu("Arrêter la lecture", SLEEP_LABELS, sleepChoice, v -> {
                            sleepChoice = v;
                            ui.removeCallbacks(sleep);
                            sleepDeadline = android.os.SystemClock.elapsedRealtime() + SLEEP_MINUTES[v] * 60_000L;
                            if (SLEEP_MINUTES[v] > 0) ui.postDelayed(sleep, SLEEP_MINUTES[v] * 60_000L);
                        });
                    }
                });
    }

    private void menu(String title, String[] labels, int checked, java.util.function.IntConsumer chosen) {
        ui.removeCallbacks(hideOverlay);
        AlertDialog.Builder b = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(title)
                .setOnDismissListener(d -> showOverlay());
        android.content.DialogInterface.OnClickListener click = (d, which) -> {
            d.dismiss();
            chosen.accept(which);
        };
        if (checked < 0) b.setItems(labels, click);
        else b.setSingleChoiceItems(labels, checked, click);
        b.show();
    }

    private Engine.Listener events() {
        return new Engine.Listener() {
            @Override
            public void onPlaying() {
                playPause.setText("Pause");
                if (choosing) { // it was still loading when the bar moved
                    resumeOnCancel = true;
                    ui.post(() -> {
                        if (choosing) player.pause();
                    });
                }
                if (!started) {
                    started = true;
                    if (previews != null) previews.prepare(positionMs());
                    report("/Sessions/Playing");
                    ui.postDelayed(progress, PROGRESS_EVERY_MS);
                } else {
                    report("/Sessions/Playing/Progress");
                }
            }

            @Override
            public void onPaused() {
                playPause.setText("Lecture");
                report("/Sessions/Playing/Progress");
            }

            @Override
            public void onTracks() {
                applyTracks();
            }

            @Override
            public void onStatus(String text) {
                status.setText(text);
            }

            @Override
            public void onEnded() {
                ended = true;
                // Timer « at the end »: do not chain with the next episode.
                finishWith(SLEEP_MINUTES[sleepChoice] != SLEEP_AT_END);
            }

            @Override
            public void onFailed(String reason) {
                log.add("failed in mode " + videoMode + ": " + reason);
                // Not from inside the player's own callback.
                ui.post(() -> {
                    if (stopped) return;
                    if (NEXT_MODE[videoMode] >= 0) setVideoMode(NEXT_MODE[videoMode]);
                    else status.setText("Lecture impossible (" + reason + ")");
                });
            }
        };
    }

    /** Selects the audio / subtitle tracks chosen by the page (VF / VO rules). */
    private void applyTracks() {
        if (tracksApplied || player == null) return;
        if (player instanceof VlcEngine && !((VlcEngine) player).hasAudioTracks()) return;
        tracksApplied = true;
        if (audioIndex != null && !player.selectAudio(audioIndex)) {
            // The box cannot play the chosen language: show and report the one really heard.
            Integer wanted = audioIndex;
            audioIndex = player.playingAudio();
            log.add("audio " + wanted + " not playable, playing " + audioIndex);
            JSONObject heard = audioOption(audioIndex);
            String label = heard == null ? null : heard.optString("label");
            Toast.makeText(this, "Langue choisie non lisible sur la box"
                    + (label != null ? ", lecture en : " + label : ""), Toast.LENGTH_LONG).show();
            subtitleIndex = subtitleAfterAudio();
        }
        player.selectSubtitle(subtitleIndex);
    }

    /** What the page says of the audio {@code index} (its name, the subtitles that go with it), or null. */
    private JSONObject audioOption(Integer index) {
        JSONArray opts = req.optJSONArray("audio");
        for (int i = 0; index != null && opts != null && i < opts.length(); i++) {
            JSONObject o = opts.optJSONObject(i);
            if (o != null && !o.isNull("index") && o.optInt("index") == index) return o;
        }
        return null;
    }

    private static Integer index(JSONObject o, String key) {
        return o.isNull(key) ? null : (Integer) o.optInt(key);
    }

    /** The subtitles that go with the audio now playing; those chosen in the menu stay. */
    private Integer subtitleAfterAudio() {
        JSONObject audio = audioOption(audioIndex);
        return audio == null || pickedSubtitle ? subtitleIndex : index(audio, "subtitleIndex");
    }

    private long positionMs() {
        return player == null ? 0 : player.positionMs();
    }

    private void report(String path) {
        if (playSessionId == null || stopped && !path.endsWith("Stopped")) return;
        // The end of the film: Jellyfin marks it as watched, as the PC app does.
        long position = watched && player != null ? player.durationMs() : positionMs();
        JSONObject body = Jellyfin.body(itemId, mediaSourceId, playSessionId,
                position * (Jellyfin.TICKS_PER_SECOND / 1000), player != null && player.isPaused(),
                audioIndex, subtitleIndex);
        net.execute(() -> jf.report(path, body));
    }

    // -- moving along the film ------------------------------------------------------------------

    private static long now() {
        return android.os.SystemClock.uptimeMillis();
    }

    /** Position of the film, or where it was just sent while the player has not followed yet. */
    private long currentMs() {
        long pos = positionMs();
        boolean settling = now() - lastJumpAtMs < JUMP_SETTLES_MS && Math.abs(pos - lastJumpToMs) > JUMP_SETTLES_MS;
        return settling ? lastJumpToMs : pos;
    }

    /** On the bar the film waits: OK plays from the place chosen, Back returns to the film. */
    private void choose() {
        if (player == null || !started) return;
        scrub.begin(currentMs(), player.durationMs());
        ui.removeCallbacks(jump);
        if (choosing) return;
        choosing = true;
        resumeOnCancel = !player.isPaused();
        if (resumeOnCancel) player.pause();
        updateSkip();
        showOverlay();
        buttons.setVisibility(View.INVISIBLE);
        hint.setVisibility(View.VISIBLE);
    }

    /** Buttons −10 s / +30 s: presses add up, then the film jumps by itself. */
    private void press(boolean forward) {
        if (player == null || !started) return;
        scrub.begin(currentMs(), player.durationMs());
        scrub.press(forward);
        showOverlay();
        showTarget();
        ui.removeCallbacks(jump);
        if (!choosing) ui.postDelayed(jump, JUMP_AFTER_PRESS_MS);
    }

    /** ←/→ on the bar, pressed or held. */
    private void moveBar(boolean forward, KeyEvent ev) {
        choose();
        if (!choosing) return;
        if (ev.getRepeatCount() == 0) scrub.press(forward);
        else scrub.hold(forward, ev.getEventTime() - ev.getDownTime(), now() - lastMoveMs);
        lastMoveMs = now();
        showTarget();
    }

    /** The bar, the bubble and the picture show where the film will go. */
    private void showTarget() {
        updateTime();
        title.setVisibility(View.INVISIBLE);
        bubble.setText(fmt(scrub.targetMs()) + "   " + Scrub.signed(scrub.deltaMs()));
        bubble.setVisibility(View.VISIBLE);
        bubble.measure(0, 0);
        aboveBar(bubble, bubble.getMeasuredWidth());
        if (previews == null) return;
        preview.setImageBitmap(previews.at(scrub.targetMs()));
        preview.setVisibility(View.VISIBLE);
        aboveBar(preview, preview.getLayoutParams().width);
    }

    /** Centred on the knob of the bar, without leaving the screen. */
    private void aboveBar(View view, int width) {
        float length = seek.getWidth() - seek.getPaddingLeft() - seek.getPaddingRight();
        float x = seek.getPaddingLeft() + length * seek.getProgress() / Math.max(1, seek.getMax()) - width / 2f;
        view.setTranslationX(Math.max(0, Math.min(x, seek.getWidth() - width)));
    }

    /** The pictures made by the server for this film, if any. */
    private void preparePreviews() {
        PreviewGrid grid = PreviewGrid.from(req.optJSONObject("previews"));
        log.add("preview pictures: " + (grid == null ? "none" : grid.sheets() + " sheets"));
        if (grid == null) return;
        ViewGroup.LayoutParams size = preview.getLayoutParams();
        size.width = Math.round(PREVIEW_WIDTH_DP * getResources().getDisplayMetrics().density);
        size.height = size.width * grid.height / grid.width;
        preview.setClipToOutline(true);
        previews = new Previews(grid, sheet -> jf.previewSheet(itemId, mediaSourceId, grid.size, sheet), () -> {
            if (scrub.active()) showTarget();
        });
    }

    private void jumpToTarget(boolean play) {
        if (!scrub.active()) return;
        long target = scrub.targetMs();
        boolean moved = scrub.deltaMs() != 0;
        endMove();
        if (player == null) return;
        if (moved) {
            lastJumpAtMs = now();
            lastJumpToMs = target;
            player.seekTo(target);
        }
        if (play) player.play();
        updateTime();
        report("/Sessions/Playing/Progress");
        showOverlay();
    }

    /** Back to the film as it was. */
    private void cancelMove() {
        endMove();
        if (resumeOnCancel && player != null) player.play();
        updateTime();
        showOverlay();
    }

    private void endMove() {
        scrub.stop();
        choosing = false;
        ui.removeCallbacks(jump);
        bubble.setVisibility(View.GONE);
        preview.setVisibility(View.GONE);
        title.setVisibility(View.VISIBLE);
        hint.setVisibility(View.GONE);
        buttons.setVisibility(View.VISIBLE);
    }

    /** Keys of the bar: ←/→ when nothing else is selected, OK, Back. True when used. */
    private boolean barKey(KeyEvent ev) {
        int key = ev.getKeyCode();
        boolean first = ev.getRepeatCount() == 0;
        boolean bar = overlay.getVisibility() != View.VISIBLE || seek.hasFocus();
        boolean media = key == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD || key == KeyEvent.KEYCODE_MEDIA_REWIND;
        boolean forward = key == KeyEvent.KEYCODE_DPAD_RIGHT || key == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD;
        if (media || bar && (forward || key == KeyEvent.KEYCODE_DPAD_LEFT)) {
            showOverlay();
            seek.requestFocus(); // the next presses are for the bar too
            moveBar(forward, ev);
            return true;
        }
        boolean ok = key == KeyEvent.KEYCODE_DPAD_CENTER || key == KeyEvent.KEYCODE_ENTER;
        if (choosing) {
            switch (key) {
                case KeyEvent.KEYCODE_DPAD_CENTER:
                case KeyEvent.KEYCODE_ENTER:
                case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE:
                case KeyEvent.KEYCODE_MEDIA_PLAY:
                    if (first) jumpToTarget(true);
                    return true;
                case KeyEvent.KEYCODE_BACK:
                    if (first) cancelMove();
                    return true;
                case KeyEvent.KEYCODE_DPAD_UP:
                case KeyEvent.KEYCODE_DPAD_DOWN:
                case KeyEvent.KEYCODE_MEDIA_PAUSE:
                    return true; // OK or Back first
                default:
                    return false;
            }
        }
        if (ok && seek.hasFocus()) {
            if (first) togglePause();
            return true;
        }
        return false;
    }

    private void togglePause() {
        if (player == null) return;
        if (player.isPaused()) player.play();
        else player.pause();
        showOverlay();
    }

    /** Audio / subtitle menu with the French names computed by the page. */
    private void pickTrack(boolean audio) {
        JSONArray opts = req.optJSONArray(audio ? "audio" : "subtitles");
        if (player == null || opts == null || opts.length() == 0) return;
        String[] labels = new String[opts.length()];
        Integer[] values = new Integer[opts.length()];
        int checked = -1;
        Integer current = audio ? audioIndex : subtitleIndex;
        for (int i = 0; i < opts.length(); i++) {
            JSONObject o = opts.optJSONObject(i);
            labels[i] = o.optString("label");
            values[i] = index(o, "index");
            if ((values[i] == null && current == null) || (values[i] != null && values[i].equals(current))) checked = i;
        }
        if (!audio && current == null) checked = 0; // nothing shown: « Aucun »
        ui.removeCallbacks(hideOverlay);
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(audio ? "Audio" : "Sous-titres")
                .setSingleChoiceItems(labels, checked, (d, which) -> {
                    d.dismiss();
                    Integer v = values[which];
                    if (audio) {
                        if (v != null && player.selectAudio(v)) {
                            audioIndex = pickedAudio = v;
                            Integer next = subtitleAfterAudio();
                            subtitleIndex = player.selectSubtitle(next) ? next : null;
                        } else Toast.makeText(this, "Piste non lisible avec ce lecteur", Toast.LENGTH_LONG).show();
                    } else {
                        boolean shown = player.selectSubtitle(v);
                        subtitleIndex = shown ? v : null;
                        if (shown || which == 0) pickedSubtitle = true; // 0: « Aucun »
                    }
                    report("/Sessions/Playing/Progress");
                    showOverlay();
                })
                .setOnDismissListener(d -> showOverlay())
                .show();
    }

    // -- « Passer le générique », « Épisode suivant » (Intro Skipper segments, sent by the page) --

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
        JSONObject seg = choosing ? null : currentSegment();
        if (seg != null && started && seg.optBoolean("auto")) {
            seg.remove("auto"); // once: going back into the opening stays possible
            skipSegment();
            return;
        }
        if (seg == null) {
            if (skip.getVisibility() == View.VISIBLE) {
                boolean hadFocus = skip.hasFocus();
                skip.setVisibility(View.GONE);
                if (hadFocus && overlay.getVisibility() == View.VISIBLE) seek.requestFocus();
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
        if (seg.optBoolean("next")) {
            watched = true;
            finishWith(true);
            return;
        }
        player.seekTo((long) (seg.optDouble("end") * 1000));
        report("/Sessions/Playing/Progress");
    }

    // -- overlay and remote --------------------------------------------------------------------

    private void showOverlay() {
        boolean wasHidden = overlay.getVisibility() != View.VISIBLE;
        overlay.setVisibility(View.VISIBLE);
        // The bar first, as on Netflix: ←/→ move along the film, OK pauses, ↓ goes to the buttons.
        if ((wasHidden || firstOverlay || !overlay.hasFocus()) && !skip.hasFocus()) seek.requestFocus();
        firstOverlay = false;
        hideLater();
    }

    private void hideLater() {
        ui.removeCallbacks(hideOverlay);
        if (!choosing) ui.postDelayed(hideOverlay, OVERLAY_MS);
    }

    private void updateTime() {
        if (player == null) return;
        long pos = scrub.active() ? scrub.targetMs() : currentMs();
        long len = player.durationMs();
        time.setText(fmt(pos) + " / " + fmt(len));
        seek.setMax((int) Math.max(1, len / 1000));
        seek.setProgress(len > 0 ? (int) (pos / 1000) : 0);
    }

    static String fmt(long ms) {
        long s = ms / 1000;
        return String.format(Locale.FRANCE, "%d:%02d:%02d", s / 3600, s % 3600 / 60, s % 60);
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent ev) {
        if (ev.getAction() == KeyEvent.ACTION_DOWN) {
            if (overlay.getVisibility() == View.VISIBLE) hideLater();
            if (barKey(ev)) {
                swallowedKey = ev.getKeyCode();
                return true;
            }
        } else if (ev.getAction() == KeyEvent.ACTION_UP && ev.getKeyCode() == swallowedKey) {
            swallowedKey = 0;
            return true;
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
        if (player != null) {
            report("/Sessions/Playing/Stopped");
            log.add("closed: " + player.describe());
            sendLog();
        }
        stopped = true;
        Intent data = new Intent();
        data.putExtra(EXTRA_ENDED, reachedEnd);
        data.putExtra(EXTRA_NEXT, watched);
        data.putExtra(EXTRA_ITEM_ID, itemId);
        if (pickedAudio != null) data.putExtra(EXTRA_AUDIO, pickedAudio.intValue());
        if (pickedSubtitle) data.putExtra(EXTRA_SUBTITLE, subtitleIndex == null ? NO_SUBTITLE : subtitleIndex);
        setResult(RESULT_OK, data);
        finish();
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (player != null && !player.isPaused()) player.pause();
    }

    @Override
    protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        if (!stopped && player != null) {
            report("/Sessions/Playing/Stopped");
            stopped = true;
        }
        if (player != null) player.release();
        if (previews != null) previews.release();
        net.shutdown(); // queued reports still go out
        super.onDestroy();
    }
}
