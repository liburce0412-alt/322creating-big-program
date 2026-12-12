package cn.campus.activity;

import java.util.Objects;

/** Converts ordered device observations to non-overlapping unlocked screen intervals. */
final class Timeline {
    enum Kind { RESUME, PAUSE, SCREEN_ON, SCREEN_OFF, UNLOCK, LOCK, SHUTDOWN, BOOT, TITLE }

    interface Sink {
        void add(String app, String title, long start, long end);
    }

    final Sink sink;
    long cursor;
    boolean interactive;
    boolean unlocked;
    String app;
    String activity;
    String title;

    Timeline(Sink sink, long cursor, boolean interactive, boolean unlocked,
             String app, String activity, String title) {
        this.sink = sink;
        this.cursor = cursor;
        this.interactive = interactive;
        this.unlocked = unlocked;
        this.app = app;
        this.activity = activity;
        this.title = title;
    }

    void accept(long time, Kind kind, String pkg, String value) {
        if (time < cursor) return;
        switch (kind) {
            case RESUME:
                if (pkg.isEmpty() || (pkg.equals(app) && activity.equals(value))) return;
                flush(time);
                app = pkg;
                activity = value;
                title = "";
                break;
            case PAUSE:
                if (!pkg.equals(app) || (!value.isEmpty() && !activity.isEmpty() && !activity.equals(value))) return;
                flush(time);
                clearApp();
                break;
            case SCREEN_ON:
            case SCREEN_OFF:
                boolean screen = kind == Kind.SCREEN_ON;
                if (interactive == screen) return;
                flush(time);
                interactive = screen;
                break;
            case UNLOCK:
            case LOCK:
                boolean available = kind == Kind.UNLOCK;
                if (unlocked == available) return;
                flush(time);
                unlocked = available;
                break;
            case SHUTDOWN:
            case BOOT:
                // An unclean reboot has no reliable end timestamp for the last activity.
                if (kind == Kind.SHUTDOWN) flush(time); else cursor = time;
                interactive = false;
                unlocked = false;
                clearApp();
                break;
            case TITLE:
                if (!interactive || !unlocked || !pkg.equals(app) || Objects.equals(value, title)) return;
                flush(time);
                title = value;
                break;
        }
    }

    void flush(long end) {
        if (end <= cursor) return;
        if (interactive && unlocked) {
            String content = title.isEmpty() ? activity : title;
            if (app.isEmpty()) content = "亮屏 · 前台应用未识别";
            sink.add(app, content, cursor, end);
        }
        cursor = end;
    }

    private void clearApp() {
        app = "";
        activity = "";
        title = "";
    }
}
