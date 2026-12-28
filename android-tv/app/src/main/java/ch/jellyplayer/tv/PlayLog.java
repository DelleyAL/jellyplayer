package ch.jellyplayer.tv;

import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.os.Build;
import android.os.SystemClock;
import android.util.Log;

import java.util.Locale;

/** Log of one playback, sent to the user's own Jellyfin server. Never holds a url or the token. */
final class PlayLog {
    private static final int MAX_CHARS = 60_000;

    private final StringBuilder text = new StringBuilder();
    private final long start = SystemClock.elapsedRealtime();

    synchronized void add(String line) {
        Log.i("JellyPlayer", line);
        if (text.length() > MAX_CHARS) return;
        text.append(String.format(Locale.ROOT, "%7.2f  ", (SystemClock.elapsedRealtime() - start) / 1000.0))
                .append(line).append('\n');
    }

    void addDevice() {
        add("JellyPlayer TV " + BuildConfig.VERSION_NAME + " | " + Build.MANUFACTURER + " " + Build.MODEL
                + " | Android " + Build.VERSION.RELEASE + " (" + Build.VERSION.SDK_INT + ") | " + Build.HARDWARE);
        for (MediaCodecInfo c : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (c.isEncoder()) continue;
            for (String type : c.getSupportedTypes()) {
                if (!type.equals("video/hevc") && !type.equals("video/avc") && !type.equals("video/av01")) continue;
                MediaCodecInfo.CodecCapabilities caps = c.getCapabilitiesForType(type);
                StringBuilder profiles = new StringBuilder();
                for (MediaCodecInfo.CodecProfileLevel p : caps.profileLevels)
                    profiles.append(' ').append(p.profile).append('/').append(p.level);
                add("decoder " + type + " " + c.getName() + " tunnel="
                        + caps.isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_TunneledPlayback)
                        + " profiles" + profiles);
            }
        }
    }

    @Override
    public synchronized String toString() {
        return text.toString();
    }
}
