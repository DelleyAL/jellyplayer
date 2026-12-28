package ch.jellyplayer.tv;

/**
 * Moving along the film with the remote, as Netflix does: each press adds a jump to the one
 * before (three presses on → = +90 s), a held key goes faster and faster. Nothing is asked from
 * the player until the end: the old server gets one seek, not ten. No Android class in here.
 */
final class Scrub {
    static final int BACK_S = 10;
    static final int FORWARD_S = 30;
    /** Never land on the very end by holding the key: it would close the film. */
    static final long END_MARGIN_MS = 10_000;

    // Held key: film milliseconds per real millisecond.
    private static final double SLOW = 40;
    private static final long FAST_AFTER_MS = 1_200;
    private static final long FASTEST_AFTER_MS = 3_500;
    private static final double FAST_CROSSES_IN_MS = 40_000; // the whole film
    private static final double FASTEST_CROSSES_IN_MS = 15_000;

    private boolean active;
    private long fromMs;
    private long targetMs;
    private long lengthMs;

    boolean active() {
        return active;
    }

    long targetMs() {
        return targetMs;
    }

    /** From where the film was to where it will go. */
    long deltaMs() {
        return targetMs - fromMs;
    }

    /** Starts from the position of the film; ignored when already moving. */
    void begin(long positionMs, long lengthMs) {
        if (active) return;
        active = true;
        fromMs = Math.max(0, positionMs);
        targetMs = fromMs;
        this.lengthMs = Math.max(0, lengthMs);
    }

    /** One press: −10 s or +30 s. */
    void press(boolean forward) {
        moveTo(targetMs + (forward ? FORWARD_S : -BACK_S) * 1000L);
    }

    /** Key held for `heldMs`, `sinceMs` after the last move. */
    void hold(boolean forward, long heldMs, long sinceMs) {
        long step = (long) (speed(heldMs) * Math.max(0, Math.min(sinceMs, 500)));
        moveTo(targetMs + (forward ? step : -step));
    }

    double speed(long heldMs) {
        if (heldMs < FAST_AFTER_MS) return SLOW;
        return Math.max(SLOW, lengthMs / (heldMs < FASTEST_AFTER_MS ? FAST_CROSSES_IN_MS : FASTEST_CROSSES_IN_MS));
    }

    void moveTo(long ms) {
        // Already in the last seconds: stay there rather than going back.
        long max = lengthMs > 0 ? Math.max(fromMs, lengthMs - END_MARGIN_MS) : Long.MAX_VALUE;
        targetMs = Math.max(0, Math.min(ms, max));
    }

    void stop() {
        active = false;
    }

    /** « +1:30 », « −0:10 ». */
    static String signed(long deltaMs) {
        long s = Math.round(Math.abs(deltaMs) / 1000.0);
        String sign = deltaMs < 0 ? "−" : "+";
        return s >= 3600 ? String.format(java.util.Locale.FRANCE, "%s%d:%02d:%02d", sign, s / 3600, s % 3600 / 60, s % 60)
                : String.format(java.util.Locale.FRANCE, "%s%d:%02d", sign, s / 60, s % 60);
    }
}
