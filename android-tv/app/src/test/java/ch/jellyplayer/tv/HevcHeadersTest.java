package ch.jellyplayer.tv;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotSame;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

import java.nio.ByteBuffer;

/** Real headers: an anime encoded with 16 B-frames (latency 17) and a film (latency 8). */
public class HevcHeadersTest {
    private static final byte[] ANIME_VPS = hex("40010c01ffff02200000030090000003000003007895848090");
    private static final byte[] ANIME_SPS =
            hex("420101022000000300900000030000030078a003c08010e4d965612924482b016a020203c2000007d20000bb8010");
    private static final byte[] FILM_SPS =
            hex("420101022000000300900000030000030078a003c080329f6d965626ef0b80400000fa4000177002");

    private static byte[] hex(String s) {
        byte[] out = new byte[s.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(s.substring(2 * i, 2 * i + 2), 16);
        return out;
    }

    private static byte[] stream(byte[]... nals) {
        ByteBuffer b = ByteBuffer.allocate(4096);
        for (byte[] n : nals) b.put(new byte[]{0, 0, 0, 1}).put(n);
        byte[] out = new byte[b.position()];
        b.flip();
        b.get(out);
        return out;
    }

    @Test
    public void correctsTheLatencyOfAnime() {
        for (byte[] nal : new byte[][]{ANIME_VPS, ANIME_SPS}) {
            byte[] fixed = HevcHeaders.fixNal(nal, HevcHeaders.Mode.LATENCY);
            assertNotSame(nal, fixed);
            assertEquals(HevcHeaders.type(nal), HevcHeaders.type(fixed));
            assertSame(fixed, HevcHeaders.fixNal(fixed, HevcHeaders.Mode.LATENCY)); // already good
        }
    }

    @Test
    public void leavesOrdinaryFilmsAlone() {
        assertSame(FILM_SPS, HevcHeaders.fixNal(FILM_SPS, HevcHeaders.Mode.LATENCY));
        byte[] csd = stream(FILM_SPS);
        assertSame(csd, HevcHeaders.fixStream(csd, HevcHeaders.Mode.LATENCY));
        assertSame(ANIME_SPS, HevcHeaders.fixNal(ANIME_SPS, HevcHeaders.Mode.OFF));
    }

    @Test
    public void strongModeAlsoDropsSei() {
        byte[] sei = hex("4e0105ff80");
        byte[] picture = hex("2801af00000301");
        byte[] fixed = HevcHeaders.fixStream(stream(ANIME_SPS, sei, picture), HevcHeaders.Mode.STRONG);
        assertArrayEquals(stream(HevcHeaders.fixNal(ANIME_SPS, HevcHeaders.Mode.STRONG), picture), fixed);
    }

    @Test
    public void buffersAreCorrectedInPlaceAndPicturesUntouched() {
        byte[] picture = hex("2801af00000301");
        byte[] data = stream(ANIME_VPS, ANIME_SPS, picture);
        ByteBuffer b = ByteBuffer.allocateDirect(data.length + 8);
        b.put(data).flip();
        assertTrue(HevcHeaders.fixBuffer(b, HevcHeaders.Mode.LATENCY));
        assertEquals(0, b.position());
        byte[] got = new byte[b.remaining()];
        b.get(got);
        assertArrayEquals(HevcHeaders.fixStream(data, HevcHeaders.Mode.LATENCY), got);

        ByteBuffer plain = ByteBuffer.wrap(stream(picture));
        assertFalse(HevcHeaders.fixBuffer(plain, HevcHeaders.Mode.STRONG));
    }

    @Test
    public void brokenHeadersAreLeftAlone() {
        byte[] cut = hex("4201010220000003009000");
        assertSame(cut, HevcHeaders.fixNal(cut, HevcHeaders.Mode.STRONG));
    }
}
