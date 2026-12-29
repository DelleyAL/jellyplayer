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

    /**
     * Position in {@code ids} (ExoPlayer format ids, any order) of the Jellyfin stream, or -1.
     * An id is the track number in the file ("3"), or "source:number" when external subtitles
     * are merged in: source 0 is the file, 1, 2… the external subtitles in the order given.
     */
    static int exoPosition(List<Stream> streams, String type, List<String> ids, int index) {
        List<Integer> embedded = indexes(streams, type, false);
        List<Integer> external = indexes(streams, type, true);
        int wantedExternal = external.indexOf(index);
        List<int[]> inFile = new ArrayList<>(); // {track number, position in ids}
        for (int i = 0; i < ids.size(); i++) {
            String id = ids.get(i) == null ? "" : ids.get(i);
            int colon = id.indexOf(':');
            int source = colon < 0 ? 0 : number(id.substring(0, colon));
            if (source > 0) {
                if (source - 1 == wantedExternal) return i;
            } else {
                inFile.add(new int[]{number(id.substring(colon + 1)), i});
            }
        }
        int pos = embedded.indexOf(index);
        if (pos < 0) return -1;
        Collections.sort(inFile, (a, b) -> Integer.compare(a[0], b[0]));
        if (inFile.size() == embedded.size()) return inFile.get(pos)[1];
        // Some tracks are unknown to ExoPlayer: use the number in the file (from 1). Jellyfin
        // counts the external subtitles first.
        int externals = indexes(streams, "Subtitle", true).size() + indexes(streams, "Audio", true).size();
        for (int[] t : inFile) if (t[0] == index - externals + 1) return t[1];
        return -1;
    }

    /** Jellyfin index of the ExoPlayer group at {@code pos} in {@code ids}, or null. */
    static Integer fromExoPosition(List<Stream> streams, String type, List<String> ids, int pos) {
        if (pos < 0) return null;
        for (Stream s : streams)
            if (type.equals(s.type) && exoPosition(streams, type, ids, s.index) == pos) return s.index;
        return null;
    }

    private static int number(String s) {
        try {
            return Integer.parseInt(s);
        } catch (NumberFormatException e) {
            return 0;
        }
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
