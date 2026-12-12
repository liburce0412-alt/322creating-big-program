package cn.campus.activity;

import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

final class Store extends SQLiteOpenHelper {
    static final ExecutorService worker = Executors.newSingleThreadExecutor();
    private static Store instance;
    final SharedPreferences prefs;

    static synchronized Store get(Context context) {
        if (instance == null) instance = new Store(context.getApplicationContext());
        return instance;
    }

    private Store(Context context) {
        super(context, "activity.db", null, 1);
        prefs = context.getSharedPreferences("recorder", Context.MODE_PRIVATE);
        if (!prefs.contains("device")) prefs.edit().putString("device", UUID.randomUUID().toString()).commit();
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE sessions(owner TEXT PRIMARY KEY, enabled INTEGER, watermark INTEGER, " +
                "interactive INTEGER, unlocked INTEGER, app TEXT, activity TEXT, title TEXT)");
        db.execSQL("CREATE TABLE pending(id TEXT PRIMARY KEY, owner TEXT NOT NULL, app TEXT, " +
                "title TEXT, start_ms INTEGER, end_ms INTEGER)");
        db.execSQL("CREATE INDEX pending_by_owner ON pending(owner, start_ms)");
        db.execSQL("CREATE TABLE hints(owner TEXT, at_ms INTEGER, app TEXT, title TEXT)");
        db.execSQL("CREATE INDEX hints_by_time ON hints(owner, at_ms)");
        db.execSQL("CREATE TABLE apps(owner TEXT, package TEXT, label TEXT, PRIMARY KEY(owner, package))");
    }

    @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        throw new IllegalStateException("Unsupported database version " + oldVersion);
    }

    String owner() { return prefs.getString("owner", ""); }
    String status() { return prefs.getString("status", ""); }
    void status(String text) { prefs.edit().putString("status", text).apply(); }
    Set<String> allowed(String owner) {
        return prefs.getStringSet("titles:" + owner, Collections.emptySet());
    }

    int recordingState(String owner) {
        try (Cursor c = getReadableDatabase().rawQuery(
                "SELECT enabled FROM sessions WHERE owner=?", new String[]{owner})) {
            return c.moveToFirst() ? c.getInt(0) : -1;
        }
    }

    boolean enabled(String owner) { return recordingState(owner) == 1; }

    long pendingCount(String owner) {
        try (Cursor c = getReadableDatabase().rawQuery(
                "SELECT COUNT(*) FROM pending WHERE owner=?", new String[]{owner})) {
            c.moveToFirst();
            return c.getLong(0);
        }
    }

    void saveState(SQLiteDatabase db, String owner, Timeline state, boolean enabled) {
        db.execSQL("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?,?,?,?,?)", new Object[]{
                owner, enabled ? 1 : 0, state.cursor, state.interactive ? 1 : 0,
                state.unlocked ? 1 : 0, state.app, state.activity, state.title
        });
    }

    void enqueue(SQLiteDatabase db, String owner, String pkg, String label, String title, long start, long end) {
        if (!pkg.isEmpty()) {
            db.execSQL("INSERT OR IGNORE INTO apps VALUES(?,?,?)", new Object[]{owner, pkg, label});
        }
        // Bound one observation even when the OS delays multiple periodic jobs.
        while (start < end) {
            long stop = Math.min(start + 3_600_000L, end);
            db.execSQL("INSERT INTO pending VALUES(?,?,?,?,?,?)", new Object[]{
                    UUID.randomUUID().toString(), owner, label, title, start, stop
            });
            start = stop;
        }
    }

    void addHint(String owner, long at, String pkg, String title) {
        if (!allowed(owner).contains(pkg)) return;
        getWritableDatabase().execSQL("INSERT INTO hints SELECT owner,?,?,? FROM sessions " +
                "WHERE owner=? AND enabled=1 AND watermark<=?", new Object[]{at, pkg, title, owner, at});
    }

    List<String[]> apps(String owner) {
        ArrayList<String[]> result = new ArrayList<>();
        try (Cursor c = getReadableDatabase().rawQuery(
                "SELECT package,label FROM apps WHERE owner=? ORDER BY label", new String[]{owner})) {
            while (c.moveToNext()) result.add(new String[]{c.getString(0), c.getString(1)});
        }
        return result;
    }
}
