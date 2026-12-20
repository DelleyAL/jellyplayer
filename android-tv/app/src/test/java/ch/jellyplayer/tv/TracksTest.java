package ch.jellyplayer.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import java.util.Arrays;
import java.util.List;

import org.junit.Test;

public class TracksTest {
    // Jellyfin: #0 external subtitle, #1 video, #2 #3 audio, #4 #5 embedded subtitles
    private final List<Tracks.Stream> streams = Arrays.asList(
            new Tracks.Stream(0, "Subtitle", true),
            new Tracks.Stream(1, "Video", false),
            new Tracks.Stream(2, "Audio", false),
            new Tracks.Stream(3, "Audio", false),
            new Tracks.Stream(4, "Subtitle", false),
            new Tracks.Stream(5, "Subtitle", false));
    // VLC: "Disable" (-1) first, then its own ids
    private final int[] audio = {-1, 1, 2};
    private final int[] subs = {-1, 3, 4, 5};

    @Test
    public void audioByOrder() {
        assertEquals(Integer.valueOf(2), Tracks.toVlc(streams, "Audio", audio, 3));
        assertEquals(Integer.valueOf(2), Tracks.toJellyfin(streams, "Audio", audio, 1));
    }

    @Test
    public void externalSubtitleComesAfterEmbedded() {
        assertEquals(Integer.valueOf(3), Tracks.toVlc(streams, "Subtitle", subs, 4));
        assertEquals(Integer.valueOf(5), Tracks.toVlc(streams, "Subtitle", subs, 0));
        assertEquals(Integer.valueOf(0), Tracks.toJellyfin(streams, "Subtitle", subs, 5));
    }

    @Test
    public void unknown() {
        assertNull(Tracks.toVlc(streams, "Audio", audio, 9));
        assertNull(Tracks.toJellyfin(streams, "Subtitle", subs, -1));
        assertNull(Tracks.toVlc(streams, "Subtitle", new int[] {-1}, 4));
    }

    @Test
    public void timeFormat() {
        assertEquals("1:02:05", PlayerActivity.fmt(3725_000L));
    }
}
