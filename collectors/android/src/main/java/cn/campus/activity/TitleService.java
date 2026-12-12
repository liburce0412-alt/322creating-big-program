package cn.campus.activity;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.content.SharedPreferences;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.Set;

public final class TitleService extends AccessibilityService
        implements SharedPreferences.OnSharedPreferenceChangeListener {
    private Store store;
    private String lastPackage = "", lastTitle = "";
    private long lastSaved;

    @Override public void onServiceConnected() {
        store = Store.get(this);
        store.prefs.registerOnSharedPreferenceChangeListener(this);
        updateFilter();
    }

    @Override public void onSharedPreferenceChanged(SharedPreferences prefs, String key) {
        if ("owner".equals(key) || (key != null && key.startsWith("titles:"))) updateFilter();
    }

    private void updateFilter() {
        AccessibilityServiceInfo info = getServiceInfo();
        if (info == null) return;
        Set<String> selected = store.allowed(store.owner());
        // The framework treats a null or empty package list as every application.
        info.packageNames = selected.isEmpty() ? new String[]{getPackageName()} : selected.toArray(new String[0]);
        setServiceInfo(info);
        lastTitle = "";
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (store == null || event == null || event.getPackageName() == null || event.isPassword()) return;
        String pkg = event.getPackageName().toString(), owner = store.owner();
        if (!store.allowed(owner).contains(pkg) || !store.enabled(owner)
                || !Recorder.interactive(this) || !Recorder.unlocked(this)) return;
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) return;
        String title;
        try {
            if (!pkg.contentEquals(root.getPackageName() == null ? "" : root.getPackageName())) return;
            title = heading(root, new int[]{64});
        } finally {
            root.recycle();
        }
        if (title.isEmpty() && event.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return;
        long elapsed = SystemClock.elapsedRealtime();
        if (pkg.equals(lastPackage) && title.equals(lastTitle) && elapsed - lastSaved < 30_000) return;
        lastPackage = pkg;
        lastTitle = title;
        lastSaved = elapsed;
        store.addHint(owner, System.currentTimeMillis(), pkg, title);
    }

    static String heading(AccessibilityNodeInfo node, int[] budget) {
        if (--budget[0] < 0 || !node.isVisibleToUser() || node.isPassword() || node.isEditable()
                || "android.widget.EditText".contentEquals(node.getClassName() == null ? "" : node.getClassName())) return "";
        CharSequence text = node.getPaneTitle();
        if (text == null && node.isHeading()) {
            text = node.getText();
            if (text == null) text = node.getContentDescription();
        }
        if (text != null) {
            String title = Backend.limit(text.toString().trim(), 1024);
            if (!title.isEmpty()) return title;
        }
        for (int i = 0; i < node.getChildCount() && budget[0] > 0; i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child == null) continue;
            try {
                String result = heading(child, budget);
                if (!result.isEmpty()) return result;
            } finally {
                child.recycle();
            }
        }
        return "";
    }

    @Override public void onDestroy() {
        if (store != null) store.prefs.unregisterOnSharedPreferenceChangeListener(this);
        super.onDestroy();
    }

    @Override public void onInterrupt() { }
}
