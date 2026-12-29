package ch.jellyplayer.tv;

import android.content.Context;
import android.net.Uri;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import org.videolan.libvlc.LibVLC;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.interfaces.IMedia;
import org.videolan.libvlc.util.VLCVideoLayout;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** libVLC, kept as a fallback for what Android's player cannot read. */
final class VlcEngine implements Engine {
    private final ViewGroup container;
    private final VLCVideoLayout layout;
    private final LibVLC vlc;
    private final MediaPlayer player;
    private final String url;
    private final List<Tracks.Stream> streams;
    private final List<String> subtitleUrls;
    private final boolean software;

    /** @param url with the ApiKey: libVLC cannot send headers. Same for the external subtitles. */
    VlcEngine(Context context, ViewGroup container, String url, List<Tracks.Stream> streams,
              List<String> subtitleUrls, boolean software, Listener listener) {
        this.container = container;
        this.url = url;
        this.streams = streams;
        this.subtitleUrls = subtitleUrls;
        this.software = software;
        layout = new VLCVideoLayout(context);
        container.addView(layout, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        ArrayList<String> options = new ArrayList<>();
        options.add("--network-caching=3000"); // old server, Wi-Fi: a little more buffer
        options.add("--audio-time-stretch");
        vlc = new LibVLC(context, options);
        player = new MediaPlayer(vlc);
        player.attachViews(layout, null, true, false);
        player.setEventListener(ev -> {
            switch (ev.type) {
                case MediaPlayer.Event.Playing:
                    listener.onStatus("");
                    listener.onPlaying();
                    listener.onTracks();
                    break;
                case MediaPlayer.Event.ESAdded:
                    listener.onTracks();
                    break;
                case MediaPlayer.Event.Paused:
                    listener.onPaused();
                    break;
                case MediaPlayer.Event.Buffering:
                    listener.onStatus(ev.getBuffering() < 100f
                            ? String.format(Locale.FRANCE, "%.0f %%", ev.getBuffering()) : "");
                    break;
                case MediaPlayer.Event.EndReached:
                    listener.onEnded();
                    break;
                case MediaPlayer.Event.EncounteredError:
                    listener.onFailed("VLC");
                    break;
                default:
                    break;
            }
        });
    }

    @Override
    public void open(double startSeconds) {
        Media media = new Media(vlc, Uri.parse(url));
        media.setHWDecoderEnabled(!software, !software);
        if (!software) {
            media.addOption(":no-mediacodec-dr"); // VLC draws the pictures itself
            media.addOption(":no-omxil-dr");
        }
        if (startSeconds > 0) media.addOption(":start-time=" + startSeconds);
        // VLC appends the external subtitles after the embedded ones, in this order (see Tracks).
        for (String s : subtitleUrls) media.addSlave(new Media.Slave(Media.Slave.Type.Subtitle, 4, s));
        player.setMedia(media);
        media.release();
        player.play();
    }

    @Override
    public void play() {
        player.play();
    }

    @Override
    public void pause() {
        if (player.isPlaying()) player.pause();
    }

    @Override
    public boolean isPaused() {
        return !player.isPlaying();
    }

    @Override
    public boolean isPlaying() {
        return player.isPlaying();
    }

    @Override
    public long positionMs() {
        return Math.max(0, player.getTime());
    }

    @Override
    public long durationMs() {
        return Math.max(0, player.getLength());
    }

    @Override
    public void seekTo(long ms) {
        player.setTime(ms);
    }

    @Override
    public void setSpeed(float speed) {
        player.setRate(speed);
    }

    private static int[] ids(MediaPlayer.TrackDescription[] tracks) {
        if (tracks == null) return new int[0];
        int[] out = new int[tracks.length];
        for (int i = 0; i < tracks.length; i++) out[i] = tracks[i].id;
        return out;
    }

    @Override
    public boolean selectAudio(int index) {
        Integer id = Tracks.toVlc(streams, "Audio", ids(player.getAudioTracks()), index);
        return id != null && player.setAudioTrack(id);
    }

    @Override
    public Integer playingAudio() {
        return Tracks.toJellyfin(streams, "Audio", ids(player.getAudioTracks()), player.getAudioTrack());
    }

    @Override
    public boolean selectSubtitle(Integer index) {
        Integer id = index == null ? null : Tracks.toVlc(streams, "Subtitle", ids(player.getSpuTracks()), index);
        player.setSpuTrack(id != null ? id : -1);
        return id != null || index == null;
    }

    @Override
    public boolean hasData() {
        return player.isPlaying();
    }

    @Override
    public String describe() {
        return "vlc playing=" + player.isPlaying() + " pos=" + positionMs() + " pictures=" + picturesShown();
    }

    @Override
    public int picturesShown() {
        IMedia media = player.getMedia();
        if (media == null) return -1;
        try {
            IMedia.Stats stats = media.getStats();
            return stats == null ? -1 : stats.displayedPictures;
        } finally {
            media.release();
        }
    }

    boolean hasAudioTracks() {
        return Tracks.realIds(ids(player.getAudioTracks())).size() > 0;
    }

    @Override
    public void release() {
        player.setEventListener(null);
        player.stop();
        player.detachViews();
        player.release();
        vlc.release();
        container.removeView(layout);
    }
}
