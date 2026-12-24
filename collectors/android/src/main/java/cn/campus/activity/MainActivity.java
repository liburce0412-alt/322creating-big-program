package cn.campus.activity;

import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.ResolveInfo;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.text.style.RelativeSizeSpan;
import android.view.View;
import android.view.Gravity;
import android.view.accessibility.AccessibilityManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.text.Collator;
import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

public final class MainActivity extends Activity {
    private static final int INK = 0xff38332f, MUTED = 0xff665a52, ACCENT = 0xff994a39;
    private Store store;
    private TextView state, details;
    private Button toggle, account, permission, titles, sync;
    private boolean busy;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable tick = new Runnable() {
        @Override public void run() { render(); handler.postDelayed(this, 15_000); }
    };

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        store = Store.get(this);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        FrameLayout scene = new FrameLayout(this);
        scene.setBackgroundColor(0xfff9f6f1);
        ImageView background = new ImageView(this);
        background.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        background.setScaleType(ImageView.ScaleType.CENTER_CROP);
        background.setImageResource(R.drawable.pearl_scene);
        background.setAlpha(.28f);
        scene.addView(background, new FrameLayout.LayoutParams(-1, -1));
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setVerticalScrollBarEnabled(false);
        scene.addView(scroll);
        LinearLayout page = column();
        page.setPadding(dp(22), dp(24), dp(22), dp(24));
        int width = Math.min(dp(620), getResources().getDisplayMetrics().widthPixels);
        scroll.addView(page, new FrameLayout.LayoutParams(width, -2, Gravity.CENTER_HORIZONTAL));
        page.setOnApplyWindowInsetsListener((v, insets) -> {
            page.setPadding(dp(22) + insets.getSystemWindowInsetLeft(), dp(24) + insets.getSystemWindowInsetTop(),
                    dp(22) + insets.getSystemWindowInsetRight(), dp(24) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        TextView brand = text(getString(R.string.app_name), 15, ACCENT);
        brand.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        page.addView(brand);
        TextView heading = text("记录设置", 32, INK);
        heading.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        page.addView(heading, spaced(8));
        page.addView(button("返回客户端", false, v -> finish()), spaced(12));

        LinearLayout card = column();
        card.setPadding(dp(20), dp(20), dp(20), dp(20));
        card.setBackground(glass(24));
        page.addView(card, spaced(26));
        state = text("", 24, INK);
        state.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        details = text("", 14, MUTED);
        details.setLineSpacing(dp(2), 1f);
        card.addView(state);
        card.addView(details, spaced(8));
        toggle = button("", true, v -> toggleRecording());
        card.addView(toggle, spaced(18));

        LinearLayout settings = column();
        settings.setPadding(dp(8), dp(4), dp(8), dp(4));
        settings.setBackground(glass(20));
        page.addView(settings, spaced(16));
        account = row(settings, v -> connect());
        divider(settings);
        permission = row(settings, v -> startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)));
        divider(settings);
        titles = row(settings, v -> titleApps());
        sync = button("立即采集并同步", false, v -> {
            if (!Backend.connection(store).authenticated()) {
                connect();
                return;
            }
            submit(() -> {
                Recorder.collect(this, store);
                if (CollectorJob.sync(store)) CollectorJob.scheduleSync(this, store);
            });
        });
        page.addView(sync, spaced(16));
        setContentView(scene);
    }

    @Override protected void onResume() {
        super.onResume();
        render();
        if (store.enabled(store.owner())) CollectorJob.scheduleCapture(this);
        CollectorJob.scheduleSync(this, store);
        handler.postDelayed(tick, 15_000);
    }

    @Override protected void onPause() { handler.removeCallbacks(tick); super.onPause(); }

    private void render() {
        Backend.Connection connection = Backend.connection(store);
        String owner = connection.owner;
        int recordingState = store.recordingState(owner);
        boolean enabled = recordingState == 1;
        state.setText(enabled ? "正在自动记录" : recordingState == 0 ? "记录已暂停" : "尚未开始记录");
        long last = store.prefs.getLong("synced:" + owner, 0);
        String lastSync = last == 0 ? "尚未同步" : "上次同步 " + DateFormat.getDateTimeInstance(
                DateFormat.SHORT, DateFormat.SHORT).format(new Date(last));
        long pending = store.pendingCount(owner);
        details.setText("待同步 " + pending + " 条   ·   " + lastSync +
                (store.status().isEmpty() ? "" : "\n" + store.status()));
        boolean approved = Recorder.permitted(this);
        toggle.setText(busy ? "处理中…" : enabled ? "暂停自动记录" : owner.isEmpty() ? "连接账号"
                : approved ? "开始自动记录" : "开启使用权限");
        toggle.setEnabled(!busy);
        boolean expired = !owner.isEmpty() && !connection.authenticated();
        sync.setText(expired ? "重新登录后同步" : "立即采集并同步");
        sync.setEnabled(!busy && (expired || enabled || pending > 0));
        sync.setAlpha(sync.isEnabled() ? 1f : .65f);
        label(account, "记录账号", owner.isEmpty() ? "尚未连接" : connection.name + " · " + connection.base);
        int count = store.allowed(owner).size();
        label(permission, "应用使用权限", approved ? "已开启" : "在系统设置中允许 " + getString(R.string.app_name));
        label(titles, "应用页面标题", count == 0 ? "按应用选取" :
                "已选 " + count + " 个应用" + (titleServiceEnabled() ? "" : " · 待授权"));
    }

    private void toggleRecording() {
        if (busy) return;
        if (store.enabled(store.owner())) {
            submit(() -> Recorder.pause(this, store));
        } else if (store.owner().isEmpty()) {
            connect();
        } else if (!Recorder.permitted(this)) {
            startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS));
        } else {
            RecordingNotice.requestIfNeeded(this, store);
            submit(() -> Recorder.start(this, store));
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == RecordingNotice.REQUEST_PERMISSION && store.enabled(store.owner())) RecordingNotice.show(this);
    }

    private void connect() {
        LinearLayout form = column();
        form.setPadding(dp(22), 0, dp(22), 0);
        EditText server = input(form, "服务器地址，例如 http://192.168.1.10:5000",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        server.setText(store.prefs.getString("base", ""));
        EditText username = input(form, "用户名", InputType.TYPE_CLASS_TEXT);
        username.setText(store.prefs.getString("name", ""));
        EditText password = input(form, "密码", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        new AlertDialog.Builder(this).setTitle("连接记录账号").setView(form)
                .setNegativeButton("取消", null).setPositiveButton("连接", (dialog, which) -> {
                    String base = server.getText().toString(), name = username.getText().toString();
                    String pass = password.getText().toString();
                    submit(() -> {
                        Backend.login(store, base, name, pass);
                        CollectorJob.scheduleSync(this, store);
                    });
                }).show();
    }

    private boolean titleServiceEnabled() {
        AccessibilityManager am = getSystemService(AccessibilityManager.class);
        ComponentName service = new ComponentName(this, TitleService.class);
        for (AccessibilityServiceInfo info : am.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK)) {
            if (service.equals(ComponentName.unflattenFromString(info.getId()))) return true;
        }
        return false;
    }

    private void titleApps() {
        String owner = store.owner();
        if (owner.isEmpty()) { connect(); return; }
        Map<String,String> choices = new HashMap<>();
        for (String[] app : store.apps(owner)) choices.put(app[0], app[1]);
        Intent main = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        for (ResolveInfo app : getPackageManager().queryIntentActivities(main, 0)) {
            choices.put(app.activityInfo.packageName, app.loadLabel(getPackageManager()).toString());
        }
        Set<String> selected = new HashSet<>(store.allowed(owner));
        for (String pkg : selected) choices.putIfAbsent(pkg, pkg);
        choices.replace(getPackageName(), getString(R.string.app_name));
        List<String> packages = new ArrayList<>(choices.keySet());
        Collator collator = Collator.getInstance();
        packages.sort((a, b) -> collator.compare(choices.get(a), choices.get(b)));
        String[] names = new String[packages.size()];
        boolean[] checked = new boolean[packages.size()];
        for (int i = 0; i < packages.size(); i++) {
            String pkg = packages.get(i);
            names[i] = choices.get(pkg) + "\n" + pkg;
            checked[i] = selected.contains(pkg);
        }
        new AlertDialog.Builder(this).setTitle("选择读取页面标题的应用")
                .setMultiChoiceItems(names, checked, (d, index, on) -> {
                    if (on) selected.add(packages.get(index)); else selected.remove(packages.get(index));
                }).setNegativeButton("取消", null).setPositiveButton("保存", (d, which) -> {
                    submit(() -> {
                        Recorder.collect(this, store);
                        store.prefs.edit().putStringSet("titles:" + owner, selected).commit();
                        store.getWritableDatabase().execSQL("UPDATE sessions SET title='' WHERE owner=?", new Object[]{owner});
                        if (!selected.isEmpty() && !titleServiceEnabled()) runOnUiThread(() ->
                                new AlertDialog.Builder(this).setTitle("开启应用标题读取")
                                        .setMessage("在无障碍设置里开启「" + getString(R.string.title_service_label)
                                                + "」。仅对选中的应用读取可见标题。")
                                        .setNegativeButton("稍后", null).setPositiveButton("打开设置", (dialog, button) ->
                                                startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))).show());
                    });
                }).show();
    }

    private interface Action { void run() throws Exception; }

    private void submit(Action action) {
        if (busy) return;
        busy = true;
        render();
        Store.worker.execute(() -> {
            try { action.run(); }
            catch (Exception e) {
                store.status(e.getMessage() == null ? "操作未完成" : e.getMessage());
            }
            runOnUiThread(() -> { busy = false; if (!isDestroyed()) render(); });
        });
    }

    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    private EditText input(LinearLayout form, String hint, int type) {
        EditText field = new EditText(this);
        field.setSingleLine();
        field.setInputType(type);
        field.setHint(hint);
        form.addView(field);
        return field;
    }

    private TextView text(String value, int size, int color) {
        TextView v = new TextView(this);
        v.setText(value); v.setTextSize(size); v.setTextColor(color);
        return v;
    }

    private GradientDrawable glass(int radius) {
        GradientDrawable surface = new GradientDrawable(GradientDrawable.Orientation.TL_BR,
                new int[]{0xe6ffffff, 0xd6fbf6ef, 0xcbeedcd3});
        surface.setStroke(dp(1), 0x539c7768);
        surface.setCornerRadius(dp(radius));
        return surface;
    }

    private Button button(String title, boolean primary, View.OnClickListener listener) {
        Button b = new Button(this);
        GradientDrawable fill = new GradientDrawable();
        fill.setColor(primary ? ACCENT : 0xc7fffaf5);
        fill.setCornerRadius(dp(14));
        if (!primary) fill.setStroke(dp(1), 0x669c7768);
        b.setBackgroundTintList(null);
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(primary ? 0x33ffffff : 0x20994a39), fill, null));
        b.setStateListAnimator(null); b.setMinHeight(dp(48));
        b.setText(title); b.setAllCaps(false); b.setTextColor(primary ? 0xfff9f6f1 : ACCENT);
        b.setTextSize(15);
        b.setOnClickListener(listener);
        return b;
    }

    private Button row(LinearLayout parent, View.OnClickListener action) {
        Button b = new Button(this);
        b.setBackgroundTintList(null);
        GradientDrawable fill = new GradientDrawable();
        fill.setColor(0x00ffffff);
        fill.setCornerRadius(dp(12));
        b.setBackground(new RippleDrawable(ColorStateList.valueOf(0x20994a39), fill, null));
        b.setStateListAnimator(null);
        b.setMinHeight(dp(62)); b.setPadding(dp(12), dp(8), dp(10), dp(8));
        b.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        b.setAllCaps(false); b.setTextColor(INK); b.setTextSize(16);
        b.setCompoundDrawablePadding(dp(8));
        b.setCompoundDrawablesRelativeWithIntrinsicBounds(0, 0, R.drawable.ic_chevron, 0);
        b.setOnClickListener(action);
        parent.addView(b);
        return b;
    }

    private void label(Button row, String title, String detail) {
        SpannableString value = new SpannableString(title + "\n" + detail);
        int start = title.length() + 1;
        value.setSpan(new ForegroundColorSpan(MUTED), start, value.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        value.setSpan(new RelativeSizeSpan(13f / 16), start, value.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        row.setText(value);
    }

    private void divider(LinearLayout parent) {
        View line = new View(this);
        line.setBackgroundColor(0x30826557);
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, dp(1));
        params.setMargins(dp(11), 0, dp(11), 0);
        parent.addView(line, params);
    }

    private LinearLayout.LayoutParams spaced(int top) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(top);
        return params;
    }

    private int dp(int value) { return Math.round(getResources().getDisplayMetrics().density * value); }
}
