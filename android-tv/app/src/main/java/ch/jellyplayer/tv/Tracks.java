package ch.jellyplayer.tv;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * Mapping between libVLC track ids and Jellyfin stream indexes (same idea as
 * jellyplayer/tracks.py for mpv).
 *
 * libVLC lists the embedded tracks of a type in file order, then the external subtitles
 * added as "slaves" in the order they were added. Jellyfin numbers all streams globally,
 * external subtitles first. So the n-th embedded Jellyfin stream of a type is the n-th VLC
 * track of that type, and the k-th external subtitle follows the embedded ones.
 */
final class Tracks {
    private Tracks() {}

    /** One Jellyfin stream: index, type ("Audio" / "Subtitle"), external flag. */
    static final class Stream {
        final int index;
        final String type;
        final boolean external;

        Stream(int index, String type, boolean external) {
            this.index = index;
            this.type = type;
            this.external = external;
        }
    }

    static List<Integer> indexes(List<Stream> streams, String type, boolean external) {
        List<Integer> out = new ArrayList<>();
        for (Stream s : streams) if (s.type.equals(type) && s.external == external) out.add(s.index);
        Collections.sort(out);
        return out;
    }

    /** VLC ids of a type in VLC's order, without the "Disable" entry (id -1). */
    static List<Integer> realIds(int[] vlcIds) {
        List<Integer> out = new ArrayList<>();
        if (vlcIds != null) for (int id : vlcIds) if (id >= 0) out.add(id);
        return out;
    }

    /** VLC id of the Jellyfin stream {@code index}, or null. */
    static Integer toVlc(List<Stream> streams, String type, int[] vlcIds, int index) {
        List<Integer> ids = realIds(vlcIds);
        List<Integer> embedded = indexes(streams, type, false);
        List<Integer> external = indexes(streams, type, true);
        int pos = embedded.indexOf(index);
        if (pos < 0) {
            int k = external.indexOf(index);
            if (k < 0) return null;
            pos = embedded.size() + k;
        }
        return pos < ids.size() ? ids.get(pos) : null;
    }

    /** Jellyfin index of the VLC track {@code vlcId}, or null (none / unknown). */
    static Integer toJellyfin(List<Stream> streams, String type, int[] vlcIds, int vlcId) {
        List<Integer> ids = realIds(vlcIds);
        int pos = ids.indexOf(vlcId);
        if (pos < 0) return null;
        List<Integer> embedded = indexes(streams, type, false);
        if (pos < embedded.size()) return embedded.get(pos);
        List<Integer> external = indexes(streams, type, true);
        int k = pos - embedded.size();
        return k < external.size() ? external.get(k) : null;
    }
}
