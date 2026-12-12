package cn.campus.activity;

import android.content.Context;
import android.graphics.Insets;
import android.net.Uri;
import android.view.WindowInsets;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.widget.FrameLayout;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.Map;

import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35)
public class ClientAssetsTest {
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

    @Test public void launcherStartsAtThePackagedClient() {
        try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
            FrameLayout content = activity.get().findViewById(android.R.id.content);
            FrameLayout client = (FrameLayout) content.getChildAt(0);
            WebView web = (WebView) client.getChildAt(0);
            assertEquals(ClientAssets.ENTRY, shadowOf(web).getLastLoadedUrl());
            assertFalse(web.getSettings().getAllowFileAccess());
            assertFalse(web.getSettings().getAllowContentAccess());
            WindowInsets insets = new WindowInsets.Builder()
                    .setInsets(WindowInsets.Type.statusBars(), Insets.of(0, 24, 0, 0))
                    .setInsets(WindowInsets.Type.navigationBars(), Insets.of(0, 0, 0, 16))
                    .setInsets(WindowInsets.Type.ime(), Insets.of(0, 0, 0, 216))
                    .setVisible(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars() | WindowInsets.Type.ime(), true)
                    .build();
            assertTrue(client.dispatchApplyWindowInsets(insets).isConsumed());
            assertEquals(24, client.getPaddingTop());
            assertEquals(216, client.getPaddingBottom());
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
