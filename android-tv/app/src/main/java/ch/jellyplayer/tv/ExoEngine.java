package ch.jellyplayer.tv;

import android.content.Context;
import android.graphics.Color;
import android.net.Uri;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import androidx.annotation.OptIn;
import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.Format;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.TrackSelectionOverride;
import androidx.media3.common.Tracks.Group;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.DefaultHttpDataSource;
import androidx.media3.exoplayer.DecoderCounters;
import androidx.media3.exoplayer.DecoderReuseEvaluation;
import androidx.media3.exoplayer.DefaultLoadControl;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.analytics.AnalyticsListener;
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.ui.CaptionStyleCompat;
import androidx.media3.ui.PlayerView;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Android's own player: the box decodes and shows the picture directly, which works on boxes
 * where VLC freezes. FFmpeg (Jellyfin's build) decodes the sounds Android does not know
 * (DTS, TrueHD). Still the original file: Direct Play.
 */
@OptIn(markerClass = UnstableApi.class)
final class ExoEngine implements Engine {
    private static final int BUFFER_BYTES = 96 * 1024 * 1024;

    private final ViewGroup container;
    private final PlayerView view;
    private final ExoPlayer player;
    private final List<Tracks.Stream> streams;
    private final MediaItem.Builder item;

    /** How the box decoder is driven: some freeze in one mode and not in another. */
    enum Codec { SYNC, TUNNEL, ASYNC }

    /** @param subtitleUrls external subtitles as {url, codec}, in Jellyfin's order */
    ExoEngine(Context context, ViewGroup container, String url, String authHeader, List<Tracks.Stream> streams,
              List<String[]> subtitleUrls, Codec codec, HevcHeaders.Mode headers, PlayLog log, Listener listener) {
        this.container = container;
        this.streams = streams;
        DefaultHttpDataSource.Factory http = new DefaultHttpDataSource.Factory()
                .setConnectTimeoutMs(8000)
                .setReadTimeoutMs(20000)
                .setDefaultRequestProperties(Collections.singletonMap("Authorization", authHeader));
        DefaultRenderersFactory renderers = new FixingRenderersFactory(context, headers, log)
                .setExtensionRendererMode(DefaultRenderersFactory.EXTENSION_RENDERER_MODE_ON)
                .setEnableDecoderFallback(true);
        if (codec == Codec.ASYNC) renderers.forceEnableMediaCodecAsynchronousQueueing();
        else renderers.forceDisableMediaCodecAsynchronousQueueing();
        DefaultTrackSelector selector = new DefaultTrackSelector(context);
        selector.setParameters(selector.buildUponParameters().setTunnelingEnabled(codec == Codec.TUNNEL));
        player = new ExoPlayer.Builder(context)
                .setRenderersFactory(renderers)
                .setTrackSelector(selector)
                .setMediaSourceFactory(new DefaultMediaSourceFactory(http))
                .setLoadControl(new DefaultLoadControl.Builder()
                        .setBufferDurationsMs(20_000, 60_000, 1_500, 4_000)
                        .setTargetBufferBytes(BUFFER_BYTES)
                        .build())
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
                .build();
        // No subtitle until the page's choice is applied.
        player.setTrackSelectionParameters(player.getTrackSelectionParameters().buildUpon()
                .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true).build());

        view = new PlayerView(context);
        view.setUseController(false);
        view.setFocusable(false);
        view.setDescendantFocusability(ViewGroup.FOCUS_BLOCK_DESCENDANTS);
        view.setPlayer(player);
        if (view.getSubtitleView() != null) // white text with a black edge, no box
            view.getSubtitleView().setStyle(new CaptionStyleCompat(Color.WHITE, Color.TRANSPARENT, Color.TRANSPARENT,
                    CaptionStyleCompat.EDGE_TYPE_OUTLINE, Color.BLACK, null));
        container.addView(view, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        List<MediaItem.SubtitleConfiguration> subs = new ArrayList<>();
        for (int i = 0; i < subtitleUrls.size(); i++) {
            String[] s = subtitleUrls.get(i);
            subs.add(new MediaItem.SubtitleConfiguration.Builder(Uri.parse(s[0]))
                    .setMimeType(mime(s[1])).setId(String.valueOf(i)).build());
        }
        item = new MediaItem.Builder().setUri(url).setSubtitleConfigurations(subs);

        player.addAnalyticsListener(new AnalyticsListener() {
            @Override
            public void onVideoDecoderInitialized(EventTime t, String name, long at, long took) {
                log.add("video decoder " + name + " (" + took + " ms)");
            }

            @Override
            public void onAudioDecoderInitialized(EventTime t, String name, long at, long took) {
                log.add("audio decoder " + name);
            }

            @Override
            public void onVideoInputFormatChanged(EventTime t, Format f, DecoderReuseEvaluation e) {
                log.add("video " + f.sampleMimeType + " " + f.codecs + " " + f.width + "x" + f.height + " " + f.colorInfo);
            }

            @Override
            public void onAudioInputFormatChanged(EventTime t, Format f, DecoderReuseEvaluation e) {
                log.add("audio " + f.sampleMimeType + " " + f.channelCount + "ch " + f.sampleRate);
            }

            @Override
            public void onRenderedFirstFrame(EventTime t, Object output, long at) {
                log.add("first picture shown");
            }

            @Override
            public void onDroppedVideoFrames(EventTime t, int count, long ms) {
                log.add("dropped " + count + " pictures in " + ms + " ms");
            }

            @Override
            public void onVideoCodecError(EventTime t, Exception e) {
                log.add("video codec error " + e);
            }

            @Override
            public void onAudioSinkError(EventTime t, Exception e) {
                log.add("audio output error " + e);
            }
        });
        player.addListener(new Player.Listener() {
            @Override
            public void onIsPlayingChanged(boolean playing) {
                if (playing) listener.onPlaying();
            }

            @Override
            public void onPlayWhenReadyChanged(boolean playWhenReady, int reason) {
                if (!playWhenReady) listener.onPaused();
            }

            @Override
            public void onTracksChanged(androidx.media3.common.Tracks tracks) {
                if (!tracks.isEmpty()) listener.onTracks();
            }

            @Override
            public void onPlaybackStateChanged(int state) {
                listener.onStatus(state == Player.STATE_BUFFERING ? "Chargement…" : "");
                if (state == Player.STATE_ENDED) listener.onEnded();
            }

            @Override
            public void onPlayerError(PlaybackException error) {
                Throwable cause = error.getCause();
                listener.onFailed(error.getErrorCodeName()
                        + (cause == null ? "" : " " + cause.getClass().getSimpleName()));
            }
        });
    }

    private static String mime(String codec) {
        switch (codec == null ? "" : codec.toLowerCase()) {
            case "ass":
            case "ssa":
                return MimeTypes.TEXT_SSA;
            case "webvtt":
            case "vtt":
                return MimeTypes.TEXT_VTT;
            case "pgssub":
            case "sup":
                return MimeTypes.APPLICATION_PGS;
            default:
                return MimeTypes.APPLICATION_SUBRIP;
        }
    }

    @Override
    public void open(double startSeconds) {
        player.setMediaItem(item.build(), (long) (startSeconds * 1000));
        player.prepare();
        player.play();
    }

    @Override
    public void play() {
        player.play();
    }

    @Override
    public void pause() {
        player.pause();
    }

    @Override
    public boolean isPaused() {
        return !player.getPlayWhenReady();
    }

    @Override
    public boolean isPlaying() {
        return player.isPlaying();
    }

    @Override
    public long positionMs() {
        return Math.max(0, player.getCurrentPosition());
    }

    @Override
    public long durationMs() {
        long d = player.getDuration();
        return d == C.TIME_UNSET ? 0 : d;
    }

    @Override
    public void seekTo(long ms) {
        player.seekTo(ms);
    }

    @Override
    public void setSpeed(float speed) {
        player.setPlaybackSpeed(speed);
    }

    private Group find(int type, String jellyfinType, int index) {
        List<Group> groups = new ArrayList<>();
        List<String> ids = new ArrayList<>();
        for (Group g : player.getCurrentTracks().getGroups()) {
            if (g.getType() != type) continue;
            groups.add(g);
            ids.add(g.getTrackFormat(0).id);
        }
        int pos = Tracks.exoPosition(streams, jellyfinType, ids, index);
        return pos < 0 ? null : groups.get(pos);
    }

    @Override
    public boolean selectAudio(int index) {
        Group g = find(C.TRACK_TYPE_AUDIO, "Audio", index);
        if (g == null || !g.isTrackSupported(0)) return false;
        player.setTrackSelectionParameters(player.getTrackSelectionParameters().buildUpon()
                .setOverrideForType(new TrackSelectionOverride(g.getMediaTrackGroup(), 0)).build());
        return true;
    }

    @Override
    public Integer playingAudio() {
        List<String> ids = new ArrayList<>();
        int playing = -1;
        for (Group g : player.getCurrentTracks().getGroups()) {
            if (g.getType() != C.TRACK_TYPE_AUDIO) continue;
            if (g.isSelected()) playing = ids.size();
            ids.add(g.getTrackFormat(0).id);
        }
        return Tracks.fromExoPosition(streams, "Audio", ids, playing);
    }

    @Override
    public boolean selectSubtitle(Integer index) {
        Group g = index == null ? null : find(C.TRACK_TYPE_TEXT, "Subtitle", index);
        boolean found = g != null && g.isTrackSupported(0);
        androidx.media3.common.TrackSelectionParameters.Builder b = player.getTrackSelectionParameters().buildUpon()
                .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, !found);
        if (found) b.setOverrideForType(new TrackSelectionOverride(g.getMediaTrackGroup(), 0));
        player.setTrackSelectionParameters(b.build());
        return found || index == null;
    }

    @Override
    public boolean hasData() {
        return player.getTotalBufferedDuration() > 3000;
    }

    @Override
    public String describe() {
        DecoderCounters c = player.getVideoDecoderCounters();
        String counters = "no video decoder";
        if (c != null) {
            c.ensureUpdated();
            counters = "in=" + c.queuedInputBufferCount + " out=" + c.renderedOutputBufferCount
                    + " skipped=" + c.skippedOutputBufferCount + " dropped=" + c.droppedBufferCount;
        }
        return "exo state=" + player.getPlaybackState() + " playing=" + player.isPlaying() + " pos=" + positionMs()
                + " buffered=" + player.getTotalBufferedDuration() + " " + counters;
    }

    @Override
    public int picturesShown() {
        DecoderCounters c = player.getVideoDecoderCounters();
        if (c == null) return -1;
        c.ensureUpdated();
        return c.renderedOutputBufferCount;
    }

    @Override
    public void release() {
        view.setPlayer(null);
        player.release();
        container.removeView(view);
    }
}
