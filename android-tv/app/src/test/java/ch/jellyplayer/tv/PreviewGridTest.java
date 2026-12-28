package ch.jellyplayer.tv;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.util.Map;

/** Which small picture is shown above the bar. */
public class PreviewGridTest {
    /** Breaking Bad S01E01 as the server gives it: 58 min, 349 pictures. */
    private static final PreviewGrid EPISODE = PreviewGrid.of(320, 320, 180, 10, 10, 349, 10_000);

    @Test
    public void theClosestPicture() {
        assertEquals(0, EPISODE.picture(0));
        assertEquals(0, EPISODE.picture(4_999));
        assertEquals(1, EPISODE.picture(5_000));
        assertEquals(3, EPISODE.picture(30_000));
    }

    @Test
    public void neverOutsideTheFilm() {
        assertEquals(348, EPISODE.picture(99_999_999));
        assertEquals(0, EPISODE.picture(-10_000));
    }

    @Test
    public void placeOnTheSheet() {
        assertEquals(4, EPISODE.sheets());
        int p = EPISODE.picture(1_230_000); // picture 123: second sheet, third line, fourth
        assertEquals(1, EPISODE.sheet(p));
        assertEquals(3 * 320, EPISODE.left(p));
        assertEquals(2 * 180, EPISODE.top(p));
    }

    @Test
    public void everyPictureHasItsOwnPlace() {
        java.util.Set<String> places = new java.util.HashSet<>();
        for (int p = 0; p < 349; p++) {
            assertTrue(EPISODE.left(p) <= 9 * 320 && EPISODE.top(p) <= 9 * 180);
            assertTrue(places.add(EPISODE.sheet(p) + ":" + EPISODE.left(p) + ":" + EPISODE.top(p)));
        }
    }

    @Test
    public void sheetsThatAreNotSquare() {
        PreviewGrid g = PreviewGrid.of(320, 320, 134, 5, 2, 12, 10_000);
        assertNotNull(g);
        assertEquals(2, g.sheets());
        assertEquals(134, g.top(7));
        assertEquals(2 * 320, g.left(7));
        assertEquals(0, g.top(11));
        assertEquals(320, g.left(11));
    }

    @Test
    public void noPictures() {
        assertNull(PreviewGrid.from(null));
        assertNull(PreviewGrid.of(320, 320, 180, 10, 10, 0, 10_000));
        assertNull(PreviewGrid.of(320, 320, 180, 10, 10, 349, 0));
        assertNull(PreviewGrid.of(320, 320, 180, 0, 10, 349, 10_000));
    }

    @Test
    public void onlyTheLastSheetsStayInMemory() {
        Map<Integer, String> open = Previews.latest(2);
        open.put(1, "a");
        open.put(2, "b");
        open.get(1); // used again: 2 is now the oldest
        open.put(3, "c");
        assertEquals(java.util.Arrays.asList(1, 3), new java.util.ArrayList<>(open.keySet()));
    }
}
