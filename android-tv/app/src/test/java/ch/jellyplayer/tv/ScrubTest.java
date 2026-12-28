package ch.jellyplayer.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** Moving along the film with the remote. */
public class ScrubTest {
    private static final long MIN = 60_000;

    private static Scrub at(long position, long length) {
        Scrub s = new Scrub();
        s.begin(position, length);
        return s;
    }

    /** Holds → for `ms`, with a repeat every `every` ms; returns how far it went. */
    private static long held(long length, long ms, long every) {
        Scrub s = at(0, length);
        s.press(true);
        for (long t = 500; t <= ms; t += every) s.hold(true, t, t == 500 ? 0 : every);
        return s.deltaMs();
    }

    @Test
    public void pressesAddUp() {
        Scrub s = at(10 * MIN, 120 * MIN);
        s.press(true);
        s.press(true);
        s.press(true);
        assertEquals(90_000, s.deltaMs());
        s.press(false); // too far: back a little
        assertEquals(10 * MIN + 80_000, s.targetMs());
    }

    @Test
    public void theFilmGoingOnMeanwhileChangesNothing() {
        Scrub s = at(MIN, 120 * MIN);
        s.press(true);
        s.begin(MIN + 700, 120 * MIN); // second press, the film has moved
        s.press(true);
        assertEquals(2 * MIN, s.targetMs());
    }

    @Test
    public void staysInsideTheFilm() {
        Scrub s = at(4_000, 60 * MIN);
        s.press(false);
        assertEquals(0, s.targetMs());
        s.moveTo(999 * MIN);
        assertEquals(60 * MIN - Scrub.END_MARGIN_MS, s.targetMs());
    }

    @Test
    public void inTheLastSecondsForwardDoesNotGoBack() {
        Scrub s = at(60 * MIN - 3_000, 60 * MIN);
        s.press(true);
        assertEquals(60 * MIN - 3_000, s.targetMs());
        s.press(false);
        assertEquals(60 * MIN - 13_000, s.targetMs());
    }

    @Test
    public void unknownLengthStillJumps() {
        Scrub s = at(MIN, 0);
        s.press(true);
        assertEquals(MIN + 30_000, s.targetMs());
        assertEquals(40, s.speed(60_000), 0);
    }

    @Test
    public void heldKeyGoesFasterAndFaster() {
        Scrub film = at(0, 120 * MIN);
        assertTrue(film.speed(600) < film.speed(2_000));
        assertTrue(film.speed(2_000) < film.speed(5_000));
        Scrub episode = at(0, 22 * MIN);
        assertTrue("an episode must not fly past", episode.speed(5_000) < film.speed(5_000));
    }

    @Test
    public void anyFilmIsCrossedInAReasonableTime() {
        for (long length : new long[]{22 * MIN, 60 * MIN, 200 * MIN}) {
            assertTrue(held(length, 5_000, 50) < length / 2);
            assertEquals(length - Scrub.END_MARGIN_MS, held(length, 20_000, 50));
        }
    }

    @Test
    public void sameSpeedWhateverTheRemoteRepeatRate() {
        long quick = held(120 * MIN, 5_000, 50);
        long slow = held(120 * MIN, 5_000, 100);
        assertEquals(quick, slow, quick * 0.05);
    }

    @Test
    public void aBlockedScreenDoesNotJumpFar() {
        Scrub s = at(0, 120 * MIN);
        s.hold(true, 5_000, 30_000); // the box froze for 30 s
        assertTrue(s.deltaMs() <= 500 * s.speed(5_000));
    }

    @Test
    public void newMoveStartsFromTheNewPosition() {
        Scrub s = at(MIN, 120 * MIN);
        s.press(true);
        s.stop();
        assertFalse(s.active());
        s.begin(30 * MIN, 120 * MIN);
        assertEquals(0, s.deltaMs());
        assertEquals(30 * MIN, s.targetMs());
    }

    @Test
    public void labels() {
        assertEquals("+0:30", Scrub.signed(30_000));
        assertEquals("−0:10", Scrub.signed(-10_000));
        assertEquals("+1:30", Scrub.signed(90_000));
        assertEquals("−1:02:05", Scrub.signed(-3_725_000));
        assertEquals("+0:00", Scrub.signed(0));
    }
}
