package cn.campus.activity;

import android.app.AppOpsManager;
import android.app.Activity;
import android.app.KeyguardManager;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.PowerManager;
import android.os.Process;

import java.util.HashMap;
import java.util.Map;

final class Recorder {
    private static final long REPLAY_LIMIT = 48L * 3_600_000;

    static boolean permitted(Context context) {
        AppOpsManager ops = context.getSystemService(AppOpsManager.class);
        return ops.checkOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(),
                context.getPackageName()) == AppOpsManager.MODE_ALLOWED;
    }

    static boolean interactive(Context context) {
        return context.getSystemService(PowerManager.class).isInteractive();
    }

    static boolean unlocked(Context context) {
        return !context.getSystemService(KeyguardManager.class).isKeyguardLocked();
    }

    static void start(Context context, Store store) {
        if (store.owner().isEmpty()) throw new IllegalStateException("请先连接账号");
        if (!permitted(context)) throw new IllegalStateException("请先为 " + context.getString(R.string.app_name) + " 开启使用情况访问权限");
        String owner = store.owner();
        if (store.enabled(owner)) return;
        String activity = context instanceof Activity ? context.getClass().getName() : ClientActivity.class.getName();
        Timeline initial = new Timeline(null, System.currentTimeMillis(), interactive(context), unlocked(context),
                context.getPackageName(), activity, "");
        store.saveState(store.getWritableDatabase(), owner, initial, true);
        CollectorJob.scheduleCapture(context);
        RecordingNotice.show(context);
        store.status("等待系统使用记录");
    }

    static void pause(Context context, Store store) {
        String owner = store.owner();
        try {
            collect(context, store);
        } finally {
            store.getWritableDatabase().execSQL("UPDATE sessions SET enabled=0 WHERE owner=?", new Object[]{owner});
            CollectorJob.cancelCapture(context);
            RecordingNotice.hide(context);
            CollectorJob.scheduleSync(context, store);
        }
    }

    private static Timeline.Kind kind(int type) {
        switch (type) {
            case UsageEvents.Event.ACTIVITY_RESUMED: return Timeline.Kind.RESUME;
            case UsageEvents.Event.ACTIVITY_PAUSED:
            case UsageEvents.Event.ACTIVITY_STOPPED: return Timeline.Kind.PAUSE;
            case UsageEvents.Event.SCREEN_INTERACTIVE: return Timeline.Kind.SCREEN_ON;
            case UsageEvents.Event.SCREEN_NON_INTERACTIVE: return Timeline.Kind.SCREEN_OFF;
            case UsageEvents.Event.KEYGUARD_SHOWN: return Timeline.Kind.LOCK;
            case UsageEvents.Event.KEYGUARD_HIDDEN: return Timeline.Kind.UNLOCK;
            case UsageEvents.Event.DEVICE_SHUTDOWN: return Timeline.Kind.SHUTDOWN;
            case UsageEvents.Event.DEVICE_STARTUP: return Timeline.Kind.BOOT;
            default: return null;
        }
    }

    static void collect(Context context, Store store) {
        String owner = store.owner();
        if (!store.enabled(owner)) return;
        long now = System.currentTimeMillis();
        SQLiteDatabase db = store.getWritableDatabase();
        if (!permitted(context)) {
            db.execSQL("UPDATE sessions SET enabled=0 WHERE owner=?", new Object[]{owner});
            CollectorJob.cancelCapture(context);
            RecordingNotice.hide(context);
            store.status("使用情况权限已关闭，记录已暂停");
            return;
        }
        Map<String, String> labels = new HashMap<>();
        Timeline.Sink sink = (pkg, title, start, end) -> store.enqueue(db, owner, pkg,
                labels.computeIfAbsent(pkg, name -> appLabel(context, name)), title, start, end);
        db.beginTransaction();
        try {
            Timeline state;
            try (Cursor c = db.rawQuery("SELECT watermark,interactive,unlocked,app,activity,title " +
                    "FROM sessions WHERE owner=? AND enabled=1", new String[]{owner})) {
                if (!c.moveToFirst()) return;
                state = new Timeline(sink, c.getLong(0), c.getInt(1) == 1, c.getInt(2) == 1,
                        c.getString(3), c.getString(4), c.getString(5));
            }
            // The platform retains only a few days of usage events.
            if (now - state.cursor > REPLAY_LIMIT || now < state.cursor) {
                state = new Timeline(sink, Math.min(now, Math.max(state.cursor, now - REPLAY_LIMIT)),
                        false, false, "", "", "");
                store.status("采集中断期间仅恢复系统仍有证据的时段");
            }
            UsageEvents events = context.getSystemService(UsageStatsManager.class).queryEvents(state.cursor, now);
            if (events == null) return;  // Android can make events unavailable until first unlock after boot.
            try (Cursor hints = db.rawQuery("SELECT at_ms,app,title FROM hints WHERE owner=? " +
                    "AND at_ms>=? AND at_ms<? ORDER BY at_ms,rowid", new String[]{
                    owner, Long.toString(state.cursor), Long.toString(now)})) {
                boolean nextHint = hints.moveToFirst();
                UsageEvents.Event event = new UsageEvents.Event();
                while (events.getNextEvent(event)) {
                    if (event.getTimeStamp() >= now) break;
                    while (nextHint && hints.getLong(0) < event.getTimeStamp()) {
                        state.accept(hints.getLong(0), Timeline.Kind.TITLE, hints.getString(1), hints.getString(2));
                        nextHint = hints.moveToNext();
                    }
                    Timeline.Kind type = kind(event.getEventType());
                    if (type != null) state.accept(event.getTimeStamp(), type,
                            text(event.getPackageName()), text(event.getClassName()));
                }
                while (nextHint) {
                    state.accept(hints.getLong(0), Timeline.Kind.TITLE, hints.getString(1), hints.getString(2));
                    nextHint = hints.moveToNext();
                }
            }
            state.flush(now);
            // A current observation also seeds devices that omit a lock or screen event.
            state.interactive = interactive(context);
            state.unlocked = unlocked(context);
            store.saveState(db, owner, state, true);
            db.delete("hints", "owner=? AND at_ms<?", new String[]{owner, Long.toString(now)});
            db.setTransactionSuccessful();
        } finally {
            db.endTransaction();
        }
    }

    private static String text(String value) { return value == null ? "" : value; }

    private static String appLabel(Context context, String pkg) {
        if (pkg.isEmpty()) return "Android 系统屏幕";
        try {
            PackageManager pm = context.getPackageManager();
            return pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)).toString();
        } catch (PackageManager.NameNotFoundException e) {
            return pkg;
        }
    }
}
