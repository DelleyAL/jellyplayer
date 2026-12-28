package ch.jellyplayer.tv;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.Arrays;

/**
 * Corrects HEVC headers (VPS / SPS) that some box decoders cannot live with.
 *
 * Anime encoded with 16 B-frames announce max_latency_increase_plus1 = 17. The decoder of the
 * Swisscom IP2000 then swallows the film without giving a single picture. The value only
 * limits how late a picture may come out; 0 means "no limit", and the order of the pictures
 * comes from max_num_reorder_pics, which is kept. The pictures themselves are not touched.
 */
final class HevcHeaders {
    enum Mode {
        OFF,
        /** Remove an unusually high output latency. */
        LATENCY,
        /** Same for any value, announce a larger picture buffer, and drop the SEI messages. */
        STRONG
    }

    /** Ordinary encodes announce up to 9 here, and play. */
    private static final int USUAL_LATENCY = 9;
    private static final int DPB_MINUS1 = 5; // 6 pictures: the most level 4 allows in 1080p

    private static final int VPS = 32;
    private static final int SPS = 33;
    private static final int SEI_PREFIX = 39;

    private HevcHeaders() {}

    static int type(byte[] nal) {
        return nal[0] >> 1 & 0x3f;
    }

    /** The NAL unit (without start code) corrected, or the same array when nothing changes. */
    static byte[] fixNal(byte[] nal, Mode mode) {
        int type = nal.length > 2 ? type(nal) : -1;
        if (mode == Mode.OFF || (type != VPS && type != SPS)) return nal;
        try {
            byte[] rbsp = unescape(nal);
            Bits in = new Bits(rbsp);
            in.skip(16); // NAL header
            int subLayers; // minus 1
            if (type == VPS) {
                in.skip(4 + 2 + 6);
                subLayers = in.read(3);
                in.skip(1 + 16);
            } else {
                in.skip(4);
                subLayers = in.read(3);
                in.skip(1);
            }
            in.skip(2 + 1 + 5 + 32 + 48 + 8); // general profile, tier, level
            boolean[] profile = new boolean[subLayers];
            boolean[] level = new boolean[subLayers];
            for (int i = 0; i < subLayers; i++) {
                profile[i] = in.read(1) == 1;
                level[i] = in.read(1) == 1;
            }
            if (subLayers > 0) in.skip(2 * (8 - subLayers));
            for (int i = 0; i < subLayers; i++) in.skip((profile[i] ? 88 : 0) + (level[i] ? 8 : 0));
            if (type == SPS) {
                in.readUe(); // sps id
                if (in.readUe() == 3) in.skip(1); // chroma format
                in.readUe();
                in.readUe();
                if (in.read(1) == 1) for (int i = 0; i < 4; i++) in.readUe(); // cropping
                in.readUe();
                in.readUe(); // bit depths
                in.readUe(); // POC length
            }
            boolean all = in.read(1) == 1;
            Out out = new Out();
            out.copy(rbsp, 0, in.pos);
            boolean changed = false;
            for (int i = all ? 0 : subLayers; i <= subLayers; i++) {
                int dpb = in.readUe();
                int reorder = in.readUe();
                int latency = in.readUe();
                int newDpb = mode == Mode.STRONG ? Math.max(dpb, DPB_MINUS1) : dpb;
                int newLatency = mode == Mode.STRONG || latency > USUAL_LATENCY ? 0 : latency;
                changed |= newDpb != dpb || newLatency != latency;
                out.writeUe(newDpb);
                out.writeUe(reorder);
                out.writeUe(newLatency);
            }
            if (!changed) return nal;
            int end = rbsp.length * 8; // position after the closing 1 bit
            while (end > in.pos && bit(rbsp, end - 1) == 0) end--;
            out.copy(rbsp, in.pos, end);
            return escape(out.bytes());
        } catch (IndexOutOfBoundsException e) {
            return nal; // not what we expect: leave it alone
        }
    }

    /** A run of NAL units with start codes. Only the headers before the first picture are read. */
    static byte[] fixStream(byte[] data, Mode mode) {
        if (mode == Mode.OFF) return data;
        ByteArrayOutputStream out = new ByteArrayOutputStream(data.length + 16);
        int start = nextStartCode(data, 0);
        if (start != 0 && !(start == 1 && data[0] == 0)) return data;
        boolean changed = false;
        while (start < data.length) {
            int nalStart = start + 3;
            if (nalStart >= data.length) return data;
            if ((data[nalStart] >> 1 & 0x3f) < VPS) { // a picture: the rest stays as it is
                out.write(0);
                out.write(data, start, data.length - start);
                break;
            }
            int next = nextStartCode(data, nalStart);
            int nalEnd = next;
            while (nalEnd > nalStart && data[nalEnd - 1] == 0) nalEnd--; // 4-byte start codes, padding
            byte[] nal = Arrays.copyOfRange(data, nalStart, nalEnd);
            start = next;
            if (nal.length == 0) continue;
            if (mode == Mode.STRONG && type(nal) == SEI_PREFIX) {
                changed = true;
                continue;
            }
            byte[] fixed = fixNal(nal, mode);
            changed |= fixed != nal;
            out.write(0);
            out.write(0);
            out.write(0);
            out.write(1);
            out.write(fixed, 0, fixed.length);
        }
        return changed ? out.toByteArray() : data;
    }

    /** Same, in place, for a buffer ready to be read; true when it changed. */
    static boolean fixBuffer(ByteBuffer buffer, Mode mode) {
        int start = buffer.position();
        int size = buffer.remaining();
        if (mode == Mode.OFF || size < 6) return false;
        int code = buffer.get(start + 2) == 1 ? 3 : 4; // 00 00 01 or 00 00 00 01
        if (buffer.get(start) != 0 || buffer.get(start + 1) != 0 || buffer.get(start + code - 1) != 1) return false;
        if ((buffer.get(start + code) >> 1 & 0x3f) < VPS) return false; // most pictures: no header
        byte[] data = new byte[size];
        buffer.duplicate().get(data);
        byte[] fixed = fixStream(data, mode);
        if (fixed == data || start + fixed.length > buffer.capacity()) return false;
        buffer.limit(start + fixed.length);
        buffer.put(fixed);
        buffer.position(start);
        return true;
    }

    private static int nextStartCode(byte[] d, int from) {
        for (int i = from; i + 2 < d.length; i++) if (d[i] == 0 && d[i + 1] == 0 && d[i + 2] == 1) return i;
        return d.length;
    }

    private static int bit(byte[] d, int pos) {
        return d[pos >> 3] >> (7 - (pos & 7)) & 1;
    }

    private static byte[] unescape(byte[] d) {
        ByteArrayOutputStream out = new ByteArrayOutputStream(d.length);
        int zeros = 0;
        for (byte b : d) {
            if (zeros >= 2 && b == 3) {
                zeros = 0;
                continue;
            }
            zeros = b == 0 ? zeros + 1 : 0;
            out.write(b);
        }
        return out.toByteArray();
    }

    private static byte[] escape(byte[] d) {
        ByteArrayOutputStream out = new ByteArrayOutputStream(d.length + 8);
        int zeros = 0;
        for (byte b : d) {
            if (zeros >= 2 && (b & 0xff) <= 3) {
                out.write(3);
                zeros = 0;
            }
            zeros = b == 0 ? zeros + 1 : 0;
            out.write(b);
        }
        return out.toByteArray();
    }

    private static final class Bits {
        final byte[] data;
        int pos;

        Bits(byte[] data) {
            this.data = data;
        }

        void skip(int n) {
            pos += n;
        }

        int read(int n) {
            int v = 0;
            while (n-- > 0) v = v << 1 | bit(data, pos++);
            return v;
        }

        int readUe() {
            int zeros = 0;
            while (read(1) == 0) if (++zeros > 31) throw new IndexOutOfBoundsException();
            return (1 << zeros) - 1 + read(zeros);
        }
    }

    private static final class Out {
        private final ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        private int current;
        private int count;

        void write(int bit) {
            current = current << 1 | bit;
            if (++count == 8) {
                bytes.write(current);
                current = 0;
                count = 0;
            }
        }

        void copy(byte[] d, int from, int to) {
            for (int i = from; i < to; i++) write(bit(d, i));
        }

        void writeUe(int v) {
            int length = 32 - Integer.numberOfLeadingZeros(v + 1);
            for (int i = 1; i < length; i++) write(0);
            for (int i = length - 1; i >= 0; i--) write((v + 1) >> i & 1);
        }

        byte[] bytes() {
            while (count != 0) write(0);
            return bytes.toByteArray();
        }
    }
}
