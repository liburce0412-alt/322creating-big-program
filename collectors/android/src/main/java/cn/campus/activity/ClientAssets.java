package cn.campus.activity;

import android.content.res.AssetManager;
import android.net.Uri;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Pattern;

final class ClientAssets {
    static final String ORIGIN = "https://campus-client.invalid";
    static final String ENTRY = ORIGIN + "/client.html";
    static final String PORT_MARKER = "campus-android-port";
    private static final String PORT_SCRIPT = "_android-port.js";
    private static final Pattern RESOURCE =
            Pattern.compile("(?:assets|css|js|activity)/(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*");
    private static final String CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            + "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
            + "connect-src 'self'; frame-src 'none'; frame-ancestors 'none'; object-src 'none'; "
            + "base-uri 'none'; form-action 'none'";
    private static final String BOOTSTRAP = """
            (() => {
                let port;
                const pending = [];
                const bindScope = scope => {
                    const key = 'campus.android.scope';
                    if (localStorage.getItem(key) !== scope) {
                        localStorage.clear();
                        sessionStorage.clear();
                        localStorage.setItem(key, scope);
                    }
                };
                bindScope(document.currentScript.dataset.scope);
                Object.defineProperty(window, 'campusAndroidBindScope', { value: bindScope });
                Object.defineProperty(window, 'CampusAndroid', { value: Object.freeze({
                    postMessage(message) {
                        const text = String(message);
                        if (port) port.postMessage(text);
                        else pending.push(text);
                    }
                }) });
                function attach(event) {
                    if (event.data !== 'campus-android-port' || event.ports.length !== 1) return;
                    if (port) port.close();
                    port = event.ports[0];
                    for (const text of pending.splice(0)) port.postMessage(text);
                }
                window.addEventListener('message', attach);
            })();
            """;

    private final AssetManager assets;
    private final Store store;

    ClientAssets(AssetManager assets, Store store) {
        this.assets = assets;
        this.store = store;
    }

    static String relativeFile(Uri uri) {
        if (!"https".equals(uri.getScheme()) || !"campus-client.invalid".equals(uri.getEncodedAuthority())) return null;
        String path = uri.getEncodedPath();
        if (path == null || path.length() < 2 || path.charAt(0) != '/') return null;
        String file = path.substring(1);
        if (productPage(file) || file.equals(PORT_SCRIPT) || file.equals("records.js") || file.equals("stats.js")
                || RESOURCE.matcher(file).matches()) return file;
        return null;
    }

    static boolean productPage(Uri uri) {
        String file = relativeFile(uri);
        return file != null && productPage(file);
    }

    private static boolean productPage(String file) {
        return switch (file) {
            case "client.html", "login.html", "register.html", "activity.html", "achievements.html", "ai-report.html",
                    "dashboard.html", "records.html", "stats.html", "pomodoro.html", "admin.html" -> true;
            default -> false;
        };
    }

    static String mime(String file) {
        return switch (file.substring(file.lastIndexOf('.') + 1)) {
            case "html" -> "text/html";
            case "js" -> "application/javascript";
            case "css" -> "text/css";
            case "frag", "txt" -> "text/plain";
            case "webp" -> "image/webp";
            case "png" -> "image/png";
            case "jpg", "jpeg" -> "image/jpeg";
            case "woff" -> "font/woff";
            case "woff2" -> "font/woff2";
            case "svg" -> "image/svg+xml";
            default -> "application/octet-stream";
        };
    }

    static String scope(String owner) {
        return UUID.nameUUIDFromBytes(owner.getBytes(StandardCharsets.UTF_8)).toString();
    }

    WebResourceResponse open(WebResourceRequest request) {
        String file = relativeFile(request.getUrl());
        if (!"GET".equals(request.getMethod()) || file == null || request.isForMainFrame() != productPage(file)) {
            return blocked();
        }
        if (file.equals(PORT_SCRIPT)) return response(file, asStream(BOOTSTRAP));
        try {
            if (!productPage(file)) return response(file, assets.open("web/" + file));
            try (InputStream stream = assets.open("web/" + file)) {
                ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                byte[] buffer = new byte[4096];
                int length;
                while ((length = stream.read(buffer)) != -1) bytes.write(buffer, 0, length);
                String html = new String(bytes.toByteArray(), StandardCharsets.UTF_8);
                int head = html.indexOf("<head");
                int insertion = html.indexOf('>', head);
                if (head < 0 || insertion < 0) return blocked();
                String boot = "<script src=\"/" + PORT_SCRIPT + "\" data-scope=\"" + scope(store.owner()) + "\"></script>";
                return response(file, asStream(html.substring(0, insertion + 1) + boot + html.substring(insertion + 1)));
            }
        } catch (IOException error) {
            return blocked();
        }
    }

    private static WebResourceResponse response(String file, InputStream data) {
        String type = mime(file);
        String encoding = type.startsWith("text/") || type.equals("application/javascript") ? "UTF-8" : null;
        Map<String, String> headers = new HashMap<>();
        headers.put("Cache-Control", "no-store");
        headers.put("X-Content-Type-Options", "nosniff");
        if (productPage(file)) headers.put("Content-Security-Policy", CSP);
        return new WebResourceResponse(type, encoding, 200, "OK", headers, data);
    }

    private static WebResourceResponse blocked() {
        return new WebResourceResponse("text/plain", "UTF-8", 404, "Not Found",
                Collections.emptyMap(), asStream("未提供此客户端资源"));
    }

    private static InputStream asStream(String text) {
        return new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8));
    }
}
