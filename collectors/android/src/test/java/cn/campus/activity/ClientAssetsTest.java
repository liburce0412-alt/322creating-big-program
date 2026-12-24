package cn.campus.activity;

import android.app.AlertDialog;
import android.app.Notification;
import android.app.NotificationManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.DialogInterface;
import android.graphics.Insets;
import android.graphics.drawable.AdaptiveIconDrawable;
import android.net.Uri;
import android.os.Looper;
import android.view.WindowInsets;
import android.webkit.JsResult;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.widget.FrameLayout;
import android.window.OnBackInvokedCallback;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowJsResult;
import org.robolectric.util.ReflectionHelpers;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.Map;

import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35)
public class ClientAssetsTest {
    @Test public void launcherServiceAndRecordingNoticeUseCampusAI() throws Exception {
        var app = RuntimeEnvironment.getApplication();
        var packages = app.getPackageManager();
        assertEquals("cn.campus.activity", app.getPackageName());
        assertEquals("CampusAI", packages.getApplicationLabel(app.getApplicationInfo()).toString());
        var service = packages.getServiceInfo(new ComponentName(app, TitleService.class), 0);
        assertEquals("CampusAI · 应用标题", service.loadLabel(packages).toString());
        assertEquals(R.mipmap.ic_campus, app.getApplicationInfo().icon);
        var icon = (AdaptiveIconDrawable) app.getDrawable(app.getApplicationInfo().icon);
        assertNotNull(icon.getBackground());
        assertNotNull(icon.getForeground());
        assertNotNull(icon.getMonochrome());

        shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS);
        var manager = app.getSystemService(NotificationManager.class);
        RecordingNotice.show(app);
        try {
            assertEquals(1, manager.getActiveNotifications().length);
            var notice = manager.getActiveNotifications()[0].getNotification();
            assertEquals(R.drawable.ic_status, notice.getSmallIcon().getResId());
            assertTrue(notice.extras.getCharSequence(Notification.EXTRA_TITLE).toString().contains("CampusAI"));
        } finally {
            RecordingNotice.hide(app);
        }
    }

    @Test public void packagedClientServesOnlyItsOriginAndInjectsTheMainFramePort() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        ClientAssets assets = new ClientAssets(context.getAssets(), Store.get(context));
        WebResourceResponse html = assets.open(request(ClientAssets.ENTRY, true));
        assertEquals(200, html.getStatusCode());
        assertEquals("text/html", html.getMimeType());
        assertTrue(html.getResponseHeaders().get("Content-Security-Policy").contains("connect-src 'self'; frame-src 'none'"));
        try (InputStream stream = html.getData()) {
            String contents = new String(stream.readAllBytes(), StandardCharsets.UTF_8);
            assertTrue(contents.contains("src=\"/_android-port.js\" data-scope="));
        }
        WebResourceResponse javascript = assets.open(request(ClientAssets.ORIGIN + "/_android-port.js", false));
        assertEquals("application/javascript", javascript.getMimeType());
        assertEquals("text/css", assets.open(request(ClientAssets.ORIGIN + "/activity/weekly.css", false)).getMimeType());
        assertEquals("text/css", assets.open(request(ClientAssets.ORIGIN + "/activity/projects.css", false)).getMimeType());
        assertEquals(200, assets.open(request(ClientAssets.ORIGIN + "/activity/THIRD-PARTY-NOTICES.txt", false)).getStatusCode());
        assertEquals("text/plain", assets.open(request(ClientAssets.ORIGIN + "/assets/caesar-orb.frag", false)).getMimeType());
        assertEquals("image/webp", assets.open(request(ClientAssets.ORIGIN + "/assets/pearl-scene.webp", false)).getMimeType());
        assertEquals(404, assets.open(request(ClientAssets.ENTRY, false)).getStatusCode());
        assertEquals(404, assets.open(request("https://elsewhere.invalid/client.html", true)).getStatusCode());
        assertEquals(404, assets.open(request(ClientAssets.ORIGIN + "/api/activity/day", false)).getStatusCode());
        assertNull(ClientAssets.relativeFile(Uri.parse(ClientAssets.ORIGIN + "/assets/../client.html")));
        assertNull(ClientAssets.relativeFile(Uri.parse(ClientAssets.ORIGIN + "/assets/%2e%2e/client.html")));
        assertNull(ClientAssets.relativeFile(Uri.parse(ClientAssets.ORIGIN + "/node_modules/package.json")));
        assertNotEquals(ClientAssets.scope("https://a.invalid|2"), ClientAssets.scope("https://b.invalid|2"));
        assertNotEquals(ClientAssets.scope("https://a.invalid|2"), ClientAssets.scope("https://a.invalid|3"));
    }

    @Test public void recordsPageSharesTheTimelineBundleWithoutTheRetiredScript() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        ClientAssets assets = new ClientAssets(context.getAssets(), Store.get(context));
        WebResourceResponse page = assets.open(request(ClientAssets.ORIGIN + "/records.html", true));
        assertEquals(200, page.getStatusCode());
        try (InputStream stream = page.getData()) {
            String contents = new String(stream.readAllBytes(), StandardCharsets.UTF_8);
            assertTrue(contents.contains("activity/timeline.bundle.js"));
            assertFalse(contents.contains("records.js"));
        }
        assertEquals(200, assets.open(request(ClientAssets.ORIGIN + "/activity/timeline.bundle.js", false)).getStatusCode());
        assertNull(ClientAssets.relativeFile(Uri.parse(ClientAssets.ORIGIN + "/records.js")));
        assertEquals(404, assets.open(request(ClientAssets.ORIGIN + "/records.js", false)).getStatusCode());
        assertFalse(java.util.Arrays.asList(context.getAssets().list("web")).contains("records.js"));
    }

    @Test public void launcherStartsAtThePackagedClient() {
        try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
            FrameLayout content = activity.get().findViewById(android.R.id.content);
            FrameLayout client = (FrameLayout) content.getChildAt(0);
            WebView web = (WebView) client.getChildAt(0);
            assertEquals(ClientAssets.ENTRY, shadowOf(web).getLastLoadedUrl());
            assertFalse(web.getSettings().getAllowFileAccess());
            assertFalse(web.getSettings().getAllowContentAccess());
            assertTrue(web.getSettings().getJavaScriptEnabled());
            assertNotNull(web.getWebChromeClient());
        }
    }

    @Test public void gestureBackHidesKeyboardThenLetsThePageCloseItsEditorBeforeNavigating() {
        try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
            FrameLayout content = activity.get().findViewById(android.R.id.content);
            FrameLayout client = (FrameLayout) content.getChildAt(0);
            WebView web = (WebView) client.getChildAt(0);
            web.loadUrl(ClientAssets.ORIGIN + "/activity.html");
            web.getWebViewClient().onPageFinished(web, web.getUrl());
            shadowOf(web).setCanGoBack(true);
            OnBackInvokedCallback gesture = ReflectionHelpers.getField(activity.get(), "platformBackCallback");
            WindowInsets insets = new WindowInsets.Builder()
                    .setInsets(WindowInsets.Type.statusBars(), Insets.of(0, 24, 0, 0))
                    .setInsets(WindowInsets.Type.navigationBars(), Insets.of(0, 0, 0, 16))
                    .setInsets(WindowInsets.Type.ime(), Insets.of(0, 0, 0, 216))
                    .setVisible(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars() | WindowInsets.Type.ime(), true)
                    .build();
            assertTrue(client.dispatchApplyWindowInsets(insets).isConsumed());
            assertEquals(24, client.getPaddingTop());
            assertEquals(216, client.getPaddingBottom());
            gesture.onBackInvoked();
            assertNull(shadowOf(web).getLastEvaluatedJavascript());
            assertEquals(0, shadowOf(web).getGoBackInvocations());

            WindowInsets closed = new WindowInsets.Builder(insets)
                    .setInsets(WindowInsets.Type.ime(), Insets.NONE)
                    .setVisible(WindowInsets.Type.ime(), false).build();
            client.dispatchApplyWindowInsets(closed);
            assertEquals(16, client.getPaddingBottom());
            gesture.onBackInvoked();
            assertTrue(shadowOf(web).getLastEvaluatedJavascript().contains("'campus-back',{cancelable:true}"));
            shadowOf(web).getLastEvaluatedJavascriptCallback().onReceiveValue("false");
            assertEquals(0, shadowOf(web).getGoBackInvocations());
            assertFalse(activity.get().isFinishing());
            gesture.onBackInvoked();
            shadowOf(web).getLastEvaluatedJavascriptCallback().onReceiveValue("true");
            assertEquals(1, shadowOf(web).getGoBackInvocations());
        }
    }

    @Test public void deletionRequiresExplicitConfirmationFromThePackagedPage() throws Exception {
        try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
            FrameLayout content = activity.get().findViewById(android.R.id.content);
            WebView web = (WebView) ((FrameLayout) content.getChildAt(0)).getChildAt(0);
            String page = ClientAssets.ORIGIN + "/activity.html";
            web.loadUrl(page);
            WebChromeClient chrome = web.getWebChromeClient();
            String message = "确定删除所选记录？";
            JsResult rejected = Shadow.newInstanceOf(JsResult.class);
            assertTrue(chrome.onJsConfirm(web, "https://elsewhere.invalid", message, rejected));
            assertTrue(((ShadowJsResult) Shadow.extract(rejected)).wasCancelled());

            JsResult canceled = Shadow.newInstanceOf(JsResult.class);
            assertTrue(chrome.onJsConfirm(web, page, message, canceled));
            AlertDialog dialog = ShadowAlertDialog.getLatestAlertDialog();
            assertEquals(message, shadowOf(dialog).getMessage());
            assertEquals("删除", dialog.getButton(DialogInterface.BUTTON_POSITIVE).getText());
            dialog.cancel();
            shadowOf(Looper.getMainLooper()).idle();
            assertTrue(((ShadowJsResult) Shadow.extract(canceled)).wasCancelled());

            JsResult accepted = Shadow.newInstanceOf(JsResult.class);
            ReflectionHelpers.setField(accepted, "mReceiver",
                    ReflectionHelpers.createNullProxy(Class.forName("android.webkit.JsResult$ResultReceiver")));
            assertTrue(chrome.onJsConfirm(web, page, message, accepted));
            ShadowAlertDialog.getLatestAlertDialog().getButton(DialogInterface.BUTTON_POSITIVE).performClick();
            shadowOf(Looper.getMainLooper()).idle();
            assertEquals(Boolean.TRUE, ReflectionHelpers.getField(accepted, "mResult"));
        }
    }

    private static WebResourceRequest request(String address, boolean main) {
        return new WebResourceRequest() {
            @Override public Uri getUrl() { return Uri.parse(address); }
            @Override public boolean isForMainFrame() { return main; }
            @Override public boolean isRedirect() { return false; }
            @Override public boolean hasGesture() { return false; }
            @Override public String getMethod() { return "GET"; }
            @Override public Map<String, String> getRequestHeaders() { return Collections.emptyMap(); }
        };
    }
}
