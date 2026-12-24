package cn.campus.activity;

import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class Backend {
    private static final Pattern SERVER_AUTHORITY = Pattern.compile("^(https?)[:：]//([^/?#]+)");
    private static final Pattern CLIENT_GET = Pattern.compile("/(?:health|activity/(?:day|week|heatmap|rules)|user/(?:profile|achievements(?:/all)?)|"
                    + "ai/(?:models|report|reports(?:/[0-9]+)?|chat-history|daily-settings)|admin/users|"
                    + "time-records(?:/stats)?|pomodoro/(?:history|stats)|search)");
    private static final Pattern CLIENT_POST = Pattern.compile("/(?:activity/(?:events|rules|corrections)|"
                    + "ai/(?:report|chat|daily-reports/[0-9]{4}-[0-9]{2}-[0-9]{2}/retry)|"
                    + "admin/users/[0-9]+/(?:promote|demote)|time-records|pomodoro/complete)");
    private static final Pattern CLIENT_PUT = Pattern.compile("/(?:ai/daily-settings|time-records/[0-9]+)");
    private static final Pattern CLIENT_DELETE = Pattern.compile("/(?:activity/rules|time-records|admin/users)/[0-9]+");

    static final class HttpError extends IOException {
        final int status;
        HttpError(int status, String message) {
            super(message);
            this.status = status;
        }
    }

    static final class Connection {
        final String base, token, owner, name;
        private final Boolean admin;

        Connection(String base, String token, String owner, String name, Boolean admin) {
            this.base = base;
            this.token = token;
            this.owner = owner;
            this.name = name;
            this.admin = admin;
        }

        boolean authenticated() { return !base.isEmpty() && !owner.isEmpty() && !token.isEmpty(); }

        JSONObject session() throws JSONException {
            JSONObject view = new JSONObject().put("platform", "android").put("server", base);
            if (!authenticated()) return view.put("user", JSONObject.NULL);
            long id = Long.parseLong(owner.substring(owner.lastIndexOf('|') + 1));
            JSONObject user = new JSONObject().put("id", id).put("username", name);
            if (admin != null) user.put("is_admin", admin);
            return view.put("user", user);
        }
    }

    static Connection connection(Store store) {
        Map<String, ?> saved = store.prefs.getAll();
        return new Connection(text(saved, "base"),
                text(saved, "token"), text(saved, "owner"), text(saved, "name"),
                (Boolean) saved.get("admin"));
    }

    static JSONObject session(Store store) throws JSONException {
        Connection account = connection(store);
        boolean recording = !account.owner.isEmpty() && store.enabled(account.owner);
        return account.session().put("recording", recording);
    }

    private static String text(Map<String, ?> saved, String key) {
        Object value = saved.get(key);
        return value instanceof String ? (String) value : "";
    }

    static String server(String raw) {
        String address = raw.trim();
        Matcher parts = SERVER_AUTHORITY.matcher(address);
        if (parts.find()) {
            // Chinese keyboards can insert full-width punctuation in an otherwise ASCII endpoint.
            String authority = parts.group(2).replace('：', ':').replace('。', '.').replace('．', '.');
            address = parts.group(1) + "://" + authority + address.substring(parts.end());
        }
        URI uri = URI.create(address);
        String host = uri.getHost();
        String scheme = uri.getScheme();
        if (host == null || !("https".equals(scheme) || "http".equals(scheme))
                || uri.getRawUserInfo() != null || uri.getRawQuery() != null || uri.getRawFragment() != null) {
            throw new IllegalArgumentException("请输入完整服务器地址，例如 http://192.168.1.10:5000");
        }
        if ("http".equals(scheme) && !isLocal(host)) {
            throw new IllegalArgumentException("公网服务器请使用 HTTPS");
        }
        String prefix = switch (uri.getRawPath()) {
            case "", "/", "/api", "/api/" -> "";
            case "/pearl", "/pearl/", "/pearl/api", "/pearl/api/" -> "/pearl";
            default -> throw new IllegalArgumentException("服务地址只支持根路径或 /pearl，可在末尾添加 /api");
        };
        return scheme + "://" + uri.getRawAuthority() + prefix;
    }

    private static boolean isLocal(String host) {
        if (host.equals("localhost") || host.equals("[::1]") || host.endsWith(".local")
                || host.matches("(?i)\\[(?:f[cd][0-9a-f]{2}|fe80):.+\\]")) return true;
        if (!host.matches("[0-9]+(\\.[0-9]+){3}")) return false;
        String[] parts = host.split("\\.");
        try {
            int a = Integer.parseInt(parts[0]), b = Integer.parseInt(parts[1]);
            return a == 10 || a == 127 || (a == 192 && b == 168) || (a == 172 && b >= 16 && b <= 31);
        } catch (NumberFormatException e) {
            return false;
        }
    }

    static void login(Store store, String raw, String username, String password) throws Exception {
        connect(store, raw, username, password, false);
    }

    static JSONObject connect(Store store, String raw, String username, String password, boolean register) throws Exception {
        String base = server(raw);
        Connection previous = connection(store);
        if (register && store.enabled(previous.owner)) {
            throw new IllegalStateException("请先暂停当前账号的记录，再切换账号");
        }
        JSONObject result = (JSONObject) request(base, register ? "/register" : "/login", "POST", "",
                new JSONObject().put("username", username.trim()).put("password", password)
                        .put("client_session", true), 12000);
        String token = result.getString("token");
        JSONObject user = result.getJSONObject("user");
        String owner = base + "|" + user.getLong("id");
        if (token.isEmpty()) throw new IOException("服务器缺少登录凭证");
        if (!previous.owner.equals(owner) && store.enabled(previous.owner)) {
            revoke(base, token);
            throw new IllegalStateException("请先暂停当前账号的记录，再切换账号");
        }
        boolean admin = user.optBoolean("is_admin") || user.optInt("is_admin", 0) == 1;
        if (!store.prefs.edit().putString("base", base).putString("token", token)
                .putString("owner", owner).putString("name", user.getString("username"))
                .putBoolean("admin", admin).putString("status", "已连接账号").commit()) {
            throw new IOException("无法保存登录状态");
        }
        if (previous.authenticated() && (!base.equals(previous.base) || !token.equals(previous.token))) {
            revoke(previous.base, previous.token);
        }
        return session(store);
    }

    static JSONObject logout(Context context, Store store) throws IOException, JSONException {
        Connection account = connection(store);
        if (!account.owner.isEmpty() && store.enabled(account.owner)) Recorder.pause(context, store);
        if (!store.prefs.edit().remove("owner").remove("token").remove("name").remove("admin")
                .putString("status", "已退出账号").commit()) throw new IOException("无法保存退出状态");
        if (account.authenticated()) revoke(account.base, account.token);
        return session(store);
    }

    private static void revoke(String base, String token) {
        // A slow or offline server must not hold up the recorder or the next login.
        CompletableFuture.runAsync(() -> {
            try { request(base, "/logout", "POST", token, null, 3000); }
            catch (IOException | JSONException ignored) { /* The unused session will expire on the server. */ }
        });
    }

    // Store.worker serializes token changes with login, logout and collection uploads.
    static void expireToken(Store store, Connection rejected) {
        Connection current = connection(store);
        if (!rejected.authenticated() || !rejected.owner.equals(current.owner) || !rejected.token.equals(current.token)) return;
        store.prefs.edit().remove("token")
                .putString("status", "登录已过期，请重新连接同一账号。待同步记录已保留。").commit();
    }

    static String clientPath(String method, String raw) throws HttpError {
        Pattern allowed = switch (method) {
            case "GET" -> CLIENT_GET;
            case "POST" -> CLIENT_POST;
            case "PUT" -> CLIENT_PUT;
            case "DELETE" -> CLIENT_DELETE;
            default -> throw new HttpError(405, "不支持的请求方式");
        };
        URI path;
        try { path = URI.create(raw); }
        catch (IllegalArgumentException error) { throw new HttpError(400, "请求路径格式无效"); }
        String route = path.getRawPath();
        if (raw.startsWith("//") || path.isAbsolute() || path.getRawAuthority() != null || path.getRawFragment() != null
                || (!"GET".equals(method) && path.getRawQuery() != null)
                || route == null || !allowed.matcher(route).matches()) {
            throw new HttpError(403, "该地址不属于 CampusAI 接口");
        }
        return path.toASCIIString();
    }

    static Object clientRequest(Connection account, String method, String rawPath, Object body) throws Exception {
        String path = clientPath(method, rawPath);
        if (!account.authenticated()) {
            throw new HttpError(401, "请先连接 CampusAI 账号");
        }
        if ("GET".equals(method) && body != null && body != JSONObject.NULL) {
            throw new HttpError(400, "GET 请求不能包含正文");
        }
        int timeout = path.startsWith("/ai/") ? 50_000 : 12_000;
        return request(account.base, path, method, account.token, body, timeout);
    }

    static boolean upload(Store store) throws Exception {
        Connection account = connection(store);
        if (!account.authenticated()) return false;
        String owner = account.owner;
        List<String> ids = new ArrayList<>();
        JSONArray events = new JSONArray();
        SQLiteDatabase db = store.getWritableDatabase();
        try (Cursor c = db.rawQuery("SELECT id,app,title,start_ms,end_ms FROM pending " +
                "WHERE owner=? ORDER BY start_ms,id LIMIT 50", new String[]{owner})) {
            while (c.moveToNext()) {
                ids.add(c.getString(0));
                events.put(new JSONObject().put("id", c.getString(0))
                        .put("platform", "android").put("device_id", store.prefs.getString("device", ""))
                        .put("app", limit(c.getString(1), 256)).put("title", limit(c.getString(2), 1024))
                        .put("start_ms", c.getLong(3)).put("end_ms", c.getLong(4)));
            }
        }
        if (ids.isEmpty()) return false;
        JSONObject ack;
        try {
            ack = (JSONObject) request(account.base, "/activity/events", "POST", account.token,
                    new JSONObject().put("events", events), 12000);
        } catch (HttpError error) {
            if (error.status == 401) expireToken(store, account);
            throw error;
        }
        int accepted = ack.getInt("accepted"), duplicates = ack.getInt("duplicates");
        if (accepted < 0 || duplicates < 0 || (long) accepted + duplicates != ids.size()) {
            throw new IOException("服务器尚未确认整批记录，已保留待同步数据");
        }
        db.beginTransaction();
        try {
            for (String id : ids) db.delete("pending", "owner=? AND id=?", new String[]{owner, id});
            db.setTransactionSuccessful();
        } finally {
            db.endTransaction();
        }
        store.prefs.edit().putLong("synced:" + owner, System.currentTimeMillis())
                .putString("status", "同步成功").apply();
        return store.pendingCount(owner) > 0;
    }

    static String limit(String value, int max) {
        int size = value.codePointCount(0, value.length());
        return size <= max ? value : value.substring(0, value.offsetByCodePoints(0, max));
    }

    private static Object request(String base, String path, String method, String token, Object body, int readTimeout) throws IOException, JSONException {
        // Check persisted addresses too. All native routes share the same service prefix.
        HttpURLConnection connection = (HttpURLConnection) new URL(server(base) + "/api" + path).openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setConnectTimeout(Math.min(8000, readTimeout));
            connection.setReadTimeout(readTimeout);
            connection.setRequestMethod(method);
            connection.setRequestProperty("Accept", "application/json");
            if (!token.isEmpty()) connection.setRequestProperty("Authorization", "Bearer " + token);
            if (body != null && body != JSONObject.NULL) {
                if (!(body instanceof JSONObject) && !(body instanceof JSONArray)) {
                    throw new HttpError(400, "请求正文必须是 JSON 对象或数组");
                }
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                try (OutputStream stream = connection.getOutputStream()) {
                    stream.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            int status = connection.getResponseCode();
            boolean ok = status >= 200 && status < 300;
            InputStream raw = ok ? connection.getInputStream() : connection.getErrorStream();
            StringBuilder text = new StringBuilder();
            if (raw != null) {
                try (BufferedReader reader = new BufferedReader(new InputStreamReader(raw, StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = reader.readLine()) != null) text.append(line);
                }
            }
            if (!ok) {
                String message = "服务器返回 HTTP " + status;
                try { message = new JSONObject(text.toString()).optString("error", message); }
                catch (JSONException ignored) { /* Non-JSON error response. */ }
                throw new HttpError(status, message);
            }
            if (text.length() == 0) {
                if (status == HttpURLConnection.HTTP_NO_CONTENT) return JSONObject.NULL;
                throw new HttpError(502, "服务器返回了空响应");
            }
            try {
                JSONTokener json = new JSONTokener(text.toString());
                Object result = json.nextValue();
                if ((result instanceof JSONObject || result instanceof JSONArray) && json.nextClean() == 0) return result;
            } catch (JSONException ignored) { /* Invalid success payload. */ }
            throw new HttpError(502, "服务器未返回有效的 JSON 数据");
        } finally {
            connection.disconnect();
        }
    }
}
