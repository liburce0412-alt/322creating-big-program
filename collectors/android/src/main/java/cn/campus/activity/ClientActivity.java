package cn.campus.activity;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowInsets;
import android.webkit.JsResult;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebMessage;
import android.webkit.WebMessagePort;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.window.OnBackInvokedCallback;
import android.window.OnBackInvokedDispatcher;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.net.SocketTimeoutException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class ClientActivity extends Activity {
    static final String SHOW_SETTINGS = "cn.campus.activity.SHOW_RECORDING_SETTINGS";
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService requests = Executors.newFixedThreadPool(3);
    private Store store;
    private WebView web;
    private WebMessagePort port;
    private int generation;
    private int backDocument = -1;
    private String observedOwner;
    private boolean resumed, changingAccount, clearHistory, keyboardVisible;
    private AlertDialog confirmation;
    private Object platformBackCallback;
    private final Runnable refreshView = () -> {
        if (resumed && !changingAccount && port != null && trustedPage()) {
            web.evaluateJavascript("window.dispatchEvent(new Event('campus-resume'));", null);
        }
    };
    private final SharedPreferences.OnSharedPreferenceChangeListener changed = (prefs, key) -> {
        if (!resumed || changingAccount) return;
        if ("owner".equals(key)) refreshAccount();
        else if (("synced:" + observedOwner).equals(key) || "token".equals(key)) {
            main.removeCallbacks(refreshView);
            main.postDelayed(refreshView, 500);
        }
    };

    @Override protected void onCreate(Bundle previous) {
        super.onCreate(previous);
        store = Store.get(this);
        observedOwner = store.owner();
        store.prefs.registerOnSharedPreferenceChangeListener(changed);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        FrameLayout frame = new FrameLayout(this);
        frame.setBackgroundColor(0xfff9f6f1);
        frame.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                keyboardVisible = insets.isVisible(WindowInsets.Type.ime());
                Insets system = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(system.left, system.top, system.right, system.bottom);
                return WindowInsets.CONSUMED;
            }
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                    insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets.consumeSystemWindowInsets().consumeStableInsets().consumeDisplayCutout();
        });
        web = new WebView(this);
        web.setBackgroundColor(0xfff9f6f1);
        configureWebView();
        frame.addView(web, new FrameLayout.LayoutParams(-1, -1));
        setContentView(frame);
        String initial = previous == null ? null : previous.getString("client_url");
        if (previous == null || !observedOwner.equals(previous.getString("client_owner"))
                || initial == null || !ClientAssets.productPage(Uri.parse(initial))) initial = ClientAssets.ENTRY;
        web.loadUrl(initial);
        if (Build.VERSION.SDK_INT >= 33) registerPlatformBack();
        openNotificationDestination(getIntent());
    }

    private void configureWebView() {
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setBlockNetworkLoads(true);
        ClientAssets assets = new ClientAssets(getAssets(), store);
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return assets.open(request);
            }

            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !request.isForMainFrame() || !ClientAssets.productPage(request.getUrl());
            }

            @Override public void onPageStarted(WebView view, String address, android.graphics.Bitmap icon) {
                generation++;
                if (confirmation != null) confirmation.cancel();
                closePort();
            }

            @Override public void onPageFinished(WebView view, String address) {
                if (view != web || port != null || !address.equals(web.getUrl()) || !trustedPage()) return;
                if (clearHistory) {
                    web.clearHistory();
                    clearHistory = false;
                }
                // The platform transfers this port to the main frame of the virtual origin only.
                WebMessagePort[] channel = web.createWebMessageChannel();
                port = channel[0];
                int document = generation;
                port.setWebMessageCallback(new WebMessagePort.WebMessageCallback() {
                    @Override public void onMessage(WebMessagePort source, WebMessage message) {
                        if (source == port && document == generation && trustedPage()) receive(message.getData(), document);
                    }
                }, main);
                web.postWebMessage(new WebMessage(ClientAssets.PORT_MARKER, new WebMessagePort[]{ channel[1] }),
                        Uri.parse(ClientAssets.ORIGIN));
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) { request.deny(); }

            @Override public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
                if (view != web || !resumed || !trustedPage() || isFinishing()
                        || !(ClientAssets.ORIGIN.equals(url) || (ClientAssets.ORIGIN + "/").equals(url)
                        || ClientAssets.productPage(Uri.parse(url)))) {
                    result.cancel();
                    return true;
                }
                int document = generation;
                boolean deleting = message.contains("删除");
                AlertDialog dialog = new AlertDialog.Builder(ClientActivity.this)
                        .setTitle(deleting ? "确认删除" : "请确认")
                        .setMessage(message)
                        .setNegativeButton("取消", (d, which) -> result.cancel())
                        .setPositiveButton(deleting ? "删除" : "确定", (d, which) -> {
                            if (document == generation && resumed && !isFinishing()) result.confirm();
                            else result.cancel();
                        })
                        .setOnCancelListener(d -> result.cancel()).create();
                dialog.setOnDismissListener(d -> { if (confirmation == dialog) confirmation = null; });
                confirmation = dialog;
                dialog.show();
                return true;
            }
        });
    }

    private boolean trustedPage() {
        String address = web == null ? null : web.getUrl();
        return address != null && ClientAssets.productPage(Uri.parse(address));
    }

    private void closePort() {
        if (port == null) return;
        port.close();
        port = null;
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        openNotificationDestination(intent);
    }

    private void openNotificationDestination(Intent intent) {
        if (intent != null && SHOW_SETTINGS.equals(intent.getAction())) {
            intent.setAction(null);
            showSettings();
        }
    }

    private void showSettings() {
        startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP));
    }

    @Override protected void onResume() {
        super.onResume();
        resumed = true;
        refreshAccount();
        CollectorJob.refresh(this, store);
        refreshView.run();
    }

    @Override protected void onPause() {
        resumed = false;
        main.removeCallbacks(refreshView);
        super.onPause();
    }

    private void refreshAccount() {
        String owner = store.owner();
        if (web == null || changingAccount || owner.equals(observedOwner)) return;
        observedOwner = owner;
        generation++;
        closePort();
        clearHistory = true;
        web.loadUrl(ClientAssets.ENTRY);
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (trustedPage()) state.putString("client_url", web.getUrl());
        state.putString("client_owner", observedOwner);
    }

    private void registerPlatformBack() {
        OnBackInvokedCallback callback = this::back;
        platformBackCallback = callback;
        getOnBackInvokedDispatcher().registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback);
    }

    private void back() {
        if (Build.VERSION.SDK_INT >= 30 && keyboardVisible && getWindow().getInsetsController() != null) {
            getWindow().getInsetsController().hide(WindowInsets.Type.ime());
            return;
        }
        if (backDocument == generation) return;
        if (port == null || !trustedPage()) { navigateBack(); return; }
        WebView page = web;
        int document = generation;
        backDocument = document;
        page.evaluateJavascript("window.dispatchEvent(new Event('campus-back',{cancelable:true}));", result -> {
            if (backDocument == document) backDocument = -1;
            if (page == web && document == generation && !isFinishing() && !"false".equals(result)) navigateBack();
        });
    }

    private void navigateBack() {
        if (web != null && web.canGoBack()) web.goBack();
        else finish();
    }

    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() { back(); }

    @Override protected void onDestroy() {
        store.prefs.unregisterOnSharedPreferenceChangeListener(changed);
        requests.shutdownNow();
        if (confirmation != null) confirmation.cancel();
        if (Build.VERSION.SDK_INT >= 33 && platformBackCallback != null) {
            getOnBackInvokedDispatcher().unregisterOnBackInvokedCallback((OnBackInvokedCallback) platformBackCallback);
        }
        closePort();
        if (web != null) {
            web.stopLoading();
            ((FrameLayout) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }

    private void receive(String text, int document) {
        JSONObject message;
        try { message = new JSONObject(text); }
        catch (JSONException error) { return; }
        Object id = message.opt("id");
        if (!(id instanceof String) && !(id instanceof Number)) return;
        if (!store.owner().equals(observedOwner)) {
            respond(document, id, null, new Backend.HttpError(409, "账号已切换"));
            if (resumed) refreshAccount();
            return;
        }
        try {
            String action = message.getString("action");
            JSONObject args = message.optJSONObject("args");
            switch (action) {
                case "session" -> respond(document, id, Backend.session(store), null);
                case "settings" -> {
                    respond(document, id, JSONObject.NULL, null);
                    showSettings();
                }
                case "connect", "logout" -> changeAccount(document, id, action, args);
                case "setRecording" -> setRecording(document, id, args);
                case "request" -> request(document, id, args);
                default -> respond(document, id, null, new Backend.HttpError(400, "不支持的客户端操作"));
            }
        } catch (Exception error) {
            respond(document, id, null, error);
        }
    }

    private void setRecording(int document, Object id, JSONObject args) throws JSONException {
        if (changingAccount) throw new IllegalStateException("账号操作正在进行");
        if (args == null || !(args.opt("enabled") instanceof Boolean)) throw new JSONException("缺少记录状态");
        boolean enabled = args.getBoolean("enabled");
        String owner = store.owner();
        boolean openSettings = enabled && (owner.isEmpty() || !Recorder.permitted(this));
        boolean ready = enabled && !openSettings;
        if (ready && !store.enabled(owner)) RecordingNotice.requestIfNeeded(this, store);
        Store.worker.execute(() -> {
            try {
                if (!owner.equals(store.owner())) throw new IllegalStateException("账号已切换");
                if (ready && !store.enabled(owner)) Recorder.start(this, store);
                if (!ready && store.enabled(owner)) Recorder.pause(this, store);
                JSONObject result = Backend.session(store);
                main.post(() -> {
                    completeRequest(document, id, owner, result, null);
                    if (openSettings && resumed && document == generation && owner.equals(store.owner())) showSettings();
                });
            } catch (Exception error) {
                main.post(() -> completeRequest(document, id, owner, null, error));
            }
        });
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == RecordingNotice.REQUEST_PERMISSION && store.enabled(store.owner())) RecordingNotice.show(this);
    }

    private void changeAccount(int document, Object id, String action, JSONObject args) throws JSONException {
        if (changingAccount) {
            respond(document, id, null, new Backend.HttpError(409, "账号操作正在进行"));
            return;
        }
        boolean signingIn = action.equals("connect");
        if (signingIn && args == null) throw new JSONException("缺少登录信息");
        String server = signingIn ? args.getString("server") : "";
        String username = signingIn ? args.getString("username") : "";
        String password = signingIn ? args.getString("password") : "";
        boolean register = signingIn && args.optBoolean("register", false);
        changingAccount = true;
        Store.worker.execute(() -> {
            try {
                JSONObject result = signingIn ? Backend.connect(store, server, username, password, register)
                        : Backend.logout(this, store);
                if (signingIn) CollectorJob.scheduleSync(this, store);
                main.post(() -> finishAccountChange(document, id, result, null));
            } catch (Exception error) {
                main.post(() -> finishAccountChange(document, id, null, error));
            }
        });
    }

    private void finishAccountChange(int document, Object id, JSONObject data, Exception error) {
        if (document != generation || !trustedPage()) {
            changingAccount = false;
            refreshAccount();
            return;
        }
        String owner = store.owner();
        if (owner.equals(observedOwner)) {
            changingAccount = false;
            respond(document, id, data, error);
            return;
        }
        web.clearHistory();
        clearHistory = true;
        String scope = JSONObject.quote(ClientAssets.scope(owner));
        web.evaluateJavascript("(function(){window.campusAndroidBindScope(" + scope + ");return true;})()", result -> {
            changingAccount = false;
            if (document == generation && owner.equals(store.owner()) && "true".equals(result)) {
                observedOwner = owner;
                respond(document, id, data, error);
            } else refreshAccount();
        });
    }

    private void request(int document, Object id, JSONObject args) throws JSONException {
        if (changingAccount) {
            respond(document, id, null, new Backend.HttpError(409, "账号操作正在进行"));
            return;
        }
        if (args == null) throw new JSONException("缺少请求信息");
        String method = args.getString("method"), path = args.getString("path");
        Object body = args.opt("body");
        Backend.Connection account = Backend.connection(store);
        requests.execute(() -> {
            try {
                Object data = Backend.clientRequest(account, method, path, body);
                main.post(() -> completeRequest(document, id, account.owner, data, null));
            } catch (Exception error) {
                if (error instanceof Backend.HttpError failure && failure.status == 401) {
                    if (account.authenticated()) Store.worker.execute(() -> {
                        Backend.expireToken(store, account);
                        main.post(() -> completeUnauthorized(document, id, account.owner, failure));
                    });
                    else main.post(() -> completeUnauthorized(document, id, account.owner, failure));
                } else main.post(() -> completeRequest(document, id, account.owner, null, error));
            }
        });
    }

    private void completeUnauthorized(int document, Object id, String owner, Backend.HttpError failure) {
        Backend.Connection current = Backend.connection(store);
        if (owner.equals(current.owner) && !current.authenticated() && !changingAccount) respond(document, id, null, failure);
        else respond(document, id, null, new Backend.HttpError(409, "登录状态已更新，请重试"));
    }

    private void completeRequest(int document, Object id, String owner, Object data, Exception error) {
        if (store.owner().equals(owner) && !changingAccount) respond(document, id, data, error);
        else respond(document, id, null, new Backend.HttpError(409, "账号已切换"));
    }

    private static int status(Exception error) {
        if (error instanceof Backend.HttpError) return ((Backend.HttpError) error).status;
        if (error instanceof SocketTimeoutException) return 504;
        if (error instanceof IOException) return 503;
        if (error instanceof IllegalStateException) return 409;
        if (error instanceof IllegalArgumentException || error instanceof JSONException) return 400;
        return 500;
    }

    private void respond(int document, Object id, Object data, Exception error) {
        if (document != generation || !trustedPage()) return;
        try {
            JSONObject result = new JSONObject().put("id", id).put("ok", error == null);
            if (error == null) result.put("data", data == null ? JSONObject.NULL : data);
            else result.put("status", status(error)).put("error", error.getMessage() == null ? "操作未完成" : error.getMessage());
            String json = result.toString().replace("\u2028", "\\u2028").replace("\u2029", "\\u2029");
            web.evaluateJavascript("window.campusNativeReceive(" + json + ");", null);
        } catch (JSONException ignored) { /* IDs and data only come from JSON. */ }
    }
}
