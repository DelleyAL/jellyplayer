package ch.jellyplayer.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Menus of the player, automatic change of video mode, addresses sent to the server. */
public class PlayerChoicesTest {
    private static final Jellyfin JF = new Jellyfin("http://srv:8096//", "se cret", "u", "d");

    @Test
    public void everyVideoModeEndsOnTheLastResort() {
        for (int mode = 0; mode < PlayerActivity.NEXT_MODE.length; mode++) {
            int steps = 0;
            int m = mode;
            while (PlayerActivity.NEXT_MODE[m] >= 0) {
                m = PlayerActivity.NEXT_MODE[m];
                assertTrue("endless loop from mode " + mode, ++steps < PlayerActivity.NEXT_MODE.length);
            }
            assertEquals(PlayerActivity.VIDEO_SOFTWARE, m);
        }
    }

    @Test
    public void unreliableModesAreNeverChosenAutomatically() {
        for (int next : PlayerActivity.NEXT_MODE) {
            assertNotEquals(PlayerActivity.VIDEO_EXO_TUNNEL, next);
            assertNotEquals(PlayerActivity.VIDEO_VLC, next);
        }
    }

    @Test
    public void videoModeOfTheSettingsOrTheOneThatWorked() {
        int auto = PlayerActivity.VIDEO_AUTO;
        assertEquals(0, PlayerActivity.startMode(auto, 0));
        assertEquals(2, PlayerActivity.startMode(auto, 2));
        assertEquals(PlayerActivity.VIDEO_VLC, PlayerActivity.startMode(PlayerActivity.VIDEO_VLC, 2));
        assertEquals("a mode of another version", 0, PlayerActivity.startMode(99, 99));
    }

    @Test
    public void everyChoiceHasItsLabel() {
        assertEquals(PlayerActivity.NEXT_MODE.length, PlayerActivity.VIDEO_LABELS.length);
        assertEquals(PlayerActivity.SPEEDS.length, PlayerActivity.SPEED_LABELS.length);
        assertEquals(PlayerActivity.SLEEP_MINUTES.length, PlayerActivity.SLEEP_LABELS.length);
    }

    @Test
    public void speedAndTimerStartOnTheirNeutralValue() {
        assertEquals(1f, PlayerActivity.SPEEDS[1], 0);
        assertEquals("Normale", PlayerActivity.SPEED_LABELS[1]);
        assertEquals(0, PlayerActivity.SLEEP_MINUTES[0]);
        assertEquals("Désactivé", PlayerActivity.SLEEP_LABELS[0]);
        assertEquals(PlayerActivity.SLEEP_AT_END, PlayerActivity.SLEEP_MINUTES[1]);
        assertEquals("1 h 30", PlayerActivity.SLEEP_LABELS[6]);
        assertEquals(90, PlayerActivity.SLEEP_MINUTES[6]);
    }

    @Test
    public void timesOfShortAndLongFilms() {
        assertEquals("0:00:00", PlayerActivity.fmt(999));
        assertEquals("0:59:59", PlayerActivity.fmt(3_599_999));
        assertEquals("10:00:00", PlayerActivity.fmt(36_000_000));
    }

    @Test
    public void streamIsTheOriginalFileWithoutTheToken() {
        String url = JF.streamUrl("it", "ms&1");
        assertEquals("http://srv:8096/Videos/it/stream?static=true&mediaSourceId=ms%261", url);
        assertFalse(url.contains("ApiKey"));
    }

    @Test
    public void previewSheetsWithoutTheToken() {
        assertEquals("/Videos/it/Trickplay/320/3.jpg?mediaSourceId=ms%261", Jellyfin.previewPath("it", "ms&1", 320, 3));
    }

    @Test
    public void keyInTheAddressOnlyForVlc() {
        assertEquals("http://x/a?b=1&ApiKey=se+cret", JF.withKey("http://x/a?b=1"));
        assertEquals("http://x/a?ApiKey=se+cret", JF.withKey("http://x/a"));
    }

    @Test
    public void subtitleFormats() {
        String base = "http://srv:8096/Videos/it/ms/Subtitles/3/Stream.";
        assertEquals(base + "srt", JF.subtitleUrl("it", "ms", 3, "SubRip"));
        assertEquals(base + "vtt", JF.subtitleUrl("it", "ms", 3, "webvtt"));
        assertEquals(base + "ass", JF.subtitleUrl("it", "ms", 3, "ass"));
        assertEquals(base + "srt", JF.subtitleUrl("it", "ms", 3, null));
    }

    @Test
    public void filmWithoutAnyTrack() {
        List<Tracks.Stream> none = Collections.emptyList();
        assertNull(Tracks.toVlc(none, "Audio", null, 1));
        assertNull(Tracks.toJellyfin(none, "Audio", new int[]{-1, 4}, 4));
        assertEquals(-1, Tracks.exoPosition(none, "Audio", Collections.emptyList(), 1));
    }

    @Test
    public void vlcAndJellyfinNumbersGoBothWays() {
        List<Tracks.Stream> streams = Arrays.asList(new Tracks.Stream(0, "Subtitle", true),
                new Tracks.Stream(1, "Subtitle", true), new Tracks.Stream(2, "Video", false),
                new Tracks.Stream(3, "Audio", false), new Tracks.Stream(4, "Subtitle", false));
        int[] subs = {-1, 7, 8, 9};
        for (int index : new int[]{0, 1, 4}) {
            Integer vlc = Tracks.toVlc(streams, "Subtitle", subs, index);
            assertEquals(Integer.valueOf(index), Tracks.toJellyfin(streams, "Subtitle", subs, vlc));
        }
    }

    @Test
    public void exoIdsThatAreNotNumbers() {
        List<Tracks.Stream> streams = Arrays.asList(new Tracks.Stream(0, "Video", false),
                new Tracks.Stream(1, "Audio", false), new Tracks.Stream(2, "Audio", false));
        // One unreadable id: no crash, and never a position outside the list.
        int pos = Tracks.exoPosition(streams, "Audio", Arrays.asList(null, "x:y", "3"), 2);
        assertEquals(2, pos);
    }
}
