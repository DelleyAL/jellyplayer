package ch.jellyplayer.tv;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * The small picture shown above the bar. Sheets are fetched once per film and kept as files in
 * memory (about 1 MB each); only the last two are kept open, for a box with little memory.
 */
final class Previews {
    private static final int FILES = 16;
    private static final int OPEN = 2;

    interface Source {
        byte[] sheet(int number) throws Exception;
    }

    private final PreviewGrid grid;
    private final Source source;
    private final Runnable changed;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Map<Integer, byte[]> files = latest(FILES); // worker only
    private final Map<Integer, Bitmap> open = latest(OPEN); // screen thread only
    private volatile int wanted = -1;

    /** `changed` runs on the screen's thread when a picture asked before is there. */
    Previews(PreviewGrid grid, Source source, Runnable changed) {
        this.grid = grid;
        this.source = source;
        this.changed = changed;
    }

    /** The last `max` used. */
    static <V> Map<Integer, V> latest(int max) {
        return new LinkedHashMap<Integer, V>(max * 2, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<Integer, V> eldest) {
                return size() > max;
            }
        };
    }

    /** Fetches the pictures around this moment before they are needed. */
    void prepare(long ms) {
        int sheet = grid.sheet(grid.picture(ms));
        worker.execute(() -> file(sheet));
    }

    /** The picture of this moment; null while it is on its way. */
    Bitmap at(long ms) {
        int picture = grid.picture(ms);
        int sheet = grid.sheet(picture);
        Bitmap all = open.get(sheet);
        if (all == null) {
            want(sheet);
            return null;
        }
        int x = grid.left(picture);
        int y = grid.top(picture);
        if (x + grid.width > all.getWidth() || y + grid.height > all.getHeight()) return null;
        return Bitmap.createBitmap(all, x, y, grid.width, grid.height);
    }

    private void want(int sheet) {
        if (wanted == sheet) return;
        wanted = sheet;
        worker.execute(() -> {
            if (wanted != sheet) return; // the bar is already further
            Bitmap all = decode(file(sheet));
            ui.post(() -> {
                if (wanted == sheet) wanted = -1;
                if (all == null) return; // asked again at the next move
                open.put(sheet, all);
                changed.run();
            });
            if (wanted == sheet && sheet + 1 < grid.sheets()) file(sheet + 1);
        });
    }

    private byte[] file(int sheet) {
        byte[] data = files.get(sheet);
        if (data != null) return data;
        try {
            data = source.sheet(sheet);
            files.put(sheet, data);
        } catch (Exception e) {
            Log.w("JellyPlayer", "Aperçu non chargé (" + e.getClass().getSimpleName() + ")");
        }
        return data;
    }

    private static Bitmap decode(byte[] data) {
        if (data == null) return null;
        BitmapFactory.Options o = new BitmapFactory.Options();
        o.inPreferredConfig = Bitmap.Config.RGB_565; // half the memory
        try {
            return BitmapFactory.decodeByteArray(data, 0, data.length, o);
        } catch (OutOfMemoryError e) {
            return null;
        }
    }

    void release() {
        worker.shutdownNow();
        ui.removeCallbacksAndMessages(null);
        open.clear();
    }
}
