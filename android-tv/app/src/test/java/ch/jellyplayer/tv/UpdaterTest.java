package ch.jellyplayer.tv;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

/** « Mettre à jour ». */
public class UpdaterTest {
    @Test
    public void checksumAsWrittenByTheServer() throws Exception {
        byte[] d = MessageDigest.getInstance("SHA-256").digest("abc".getBytes(StandardCharsets.UTF_8));
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", Updater.hex(d));
        assertEquals("000fff", Updater.hex(new byte[]{0, 15, -1}));
    }

    @Test
    public void percentNeverLeavesItsRange() {
        assertEquals(0, Updater.percent(0, 168_000_000));
        assertEquals(50, Updater.percent(84_000_000, 168_000_000));
        assertEquals(100, Updater.percent(168_000_000, 168_000_000));
        assertEquals(0, Updater.percent(5, -1)); // length not given by the server
        assertEquals(100, Updater.percent(200, 100));
        assertEquals(99, Updater.percent(3_999_999_999L, 4_000_000_000L));
    }
}
