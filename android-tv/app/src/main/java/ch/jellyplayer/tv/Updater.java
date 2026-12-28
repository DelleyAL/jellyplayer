package ch.jellyplayer.tv;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.os.Build;
import android.util.Log;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.Locale;

/**
 * Downloads a new version of the app and hands it to Android. The file must have the checksum
 * announced by the server, and Android itself refuses an APK not signed with this app's key.
 */
final class Updater {
    static final String DOWNLOAD = "download";
    static final String INSTALL = "install";
    static final String FAILED = "failed";

    interface Listener {
        void onStep(String state, int percent, String message);
    }

    private static volatile Listener listener; // the screen waiting for the result, if any

    private Updater() {
    }

    static String hex(byte[] digest) {
        StringBuilder s = new StringBuilder();
        for (byte b : digest) s.append(String.format(Locale.ROOT, "%02x", b));
        return s.toString();
    }

    static int percent(long done, long total) {
        return total <= 0 ? 0 : (int) Math.max(0, Math.min(100, done * 100 / total));
    }

    /** Runs on a background thread; the steps are told from that thread. */
    static void run(Context context, String address, String sha256, Listener steps) {
        listener = steps;
        PackageInstaller installer = context.getPackageManager().getPackageInstaller();
        int id = -1;
        try {
            for (PackageInstaller.SessionInfo old : installer.getMySessions()) installer.abandonSession(old.getSessionId());
            HttpURLConnection c = (HttpURLConnection) new URL(address).openConnection();
            c.setConnectTimeout(8000);
            c.setReadTimeout(20000);
            c.setUseCaches(false);
            try {
                if (c.getResponseCode() != 200) throw new IOException("code " + c.getResponseCode());
                long length = c.getContentLengthLong();
                PackageInstaller.SessionParams p =
                        new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
                p.setAppPackageName(context.getPackageName());
                if (length > 0) p.setSize(length);
                // Android 12+: an app may update itself without another question.
                if (Build.VERSION.SDK_INT >= 31)
                    p.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
                id = installer.createSession(p);
                try (PackageInstaller.Session session = installer.openSession(id)) {
                    String got = copy(c.getInputStream(), session, length, steps);
                    if (!got.equalsIgnoreCase(sha256)) throw new IOException("somme de contrôle");
                    steps.onStep(INSTALL, 100, "");
                    Intent done = new Intent(context, Result.class);
                    int flags = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
                    session.commit(PendingIntent.getBroadcast(context, id, done, flags).getIntentSender());
                }
            } finally {
                c.disconnect();
            }
        } catch (Exception e) {
            Log.w("JellyPlayer", "Mise à jour : " + e.getClass().getSimpleName() + " " + e.getMessage());
            if (id >= 0) {
                try {
                    installer.abandonSession(id);
                } catch (Exception ignored) {
                    // already closed
                }
            }
            steps.onStep(FAILED, 0, "Le téléchargement n'a pas marché. Réessaie dans un moment.");
        }
    }

    private static String copy(InputStream in, PackageInstaller.Session session, long length, Listener steps) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream from = in; OutputStream out = session.openWrite("base.apk", 0, length)) {
            byte[] chunk = new byte[256 * 1024];
            long done = 0;
            int shown = -1;
            int n;
            while ((n = from.read(chunk)) > 0) {
                out.write(chunk, 0, n);
                digest.update(chunk, 0, n);
                done += n;
                int percent = percent(done, length);
                if (percent != shown) steps.onStep(DOWNLOAD, shown = percent, "");
            }
            session.fsync(out);
        }
        return hex(digest.digest());
    }

    /** Android's answer. After a success the app has already been replaced and closed. */
    public static final class Result extends BroadcastReceiver {
        @Override
        public void onReceive(Context context, Intent intent) {
            int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            if (status == PackageInstaller.STATUS_SUCCESS) return;
            if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                @SuppressWarnings("deprecation") Intent ask = intent.getParcelableExtra(Intent.EXTRA_INTENT);
                if (ask != null) context.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return;
            }
            Log.w("JellyPlayer", "Mise à jour refusée : " + status + " "
                    + intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
            Listener l = listener;
            if (l != null) l.onStep(FAILED, 0, status == PackageInstaller.STATUS_FAILURE_ABORTED
                    ? "Mise à jour annulée." : "La box a refusé la mise à jour (" + status + ").");
        }
    }
}
