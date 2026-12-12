package cn.campus.activity;

import android.app.AppOpsManager;
import android.app.KeyguardManager;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.content.Context;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Looper;
import android.os.PowerManager;
import android.os.Process;
import android.view.View;
import android.view.accessibility.AccessibilityNodeInfo;
import android.webkit.WebMessage;
import android.webkit.WebView;
import android.widget.FrameLayout;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.shadows.ShadowAlertDialog;
import org.robolectric.shadows.ShadowUsageStatsManager;
import org.robolectric.util.ReflectionHelpers;

import java.io.IOException;
import java.io.DataInputStream;
import java.io.FileOutputStream;
import java.lang.reflect.Method;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35)
public class RecorderIntegrationTest {
    private final Context context = RuntimeEnvironment.getApplication();

    @After public void releaseFixtureStore() throws Exception {
        // Robolectric can reuse the process singleton across separate application sandboxes.
        Store.worker.submit(() -> {
            Store.get(context).close();
            ReflectionHelpers.setStaticField(Store.class, "instance", null);
        }).get(5, TimeUnit.SECONDS);
    }

    @Test public void offlineIntervalsBelongToOneAccountAndKeepIdsUntilAcknowledged() throws Exception {
        shadowOf(context.getSystemService(AppOpsManager.class)).setMode(AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(), context.getPackageName(), AppOpsManager.MODE_ALLOWED);
        shadowOf(context.getSystemService(PowerManager.class)).setIsInteractive(true);
        shadowOf(context.getSystemService(KeyguardManager.class)).setKeyguardLocked(false);
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            List<String> uploads = server.uploads;
            String base = "http://127.0.0.1:" + server.socket.getLocalPort();
            Backend.login(store, base, "owner", "fixture");
            String owner = store.owner();
            Recorder.start(context, store);
            // UsageEvents are historical wall-clock observations. Seed a checkpoint in the past.
            store.getWritableDatabase().execSQL("UPDATE sessions SET watermark=watermark-20000 WHERE owner=?",
                    new Object[]{owner});
            long start;
            try (Cursor c = store.getReadableDatabase().rawQuery(
                    "SELECT watermark FROM sessions WHERE owner=?", new String[]{owner})) {
                assertTrue(c.moveToFirst());
                start = c.getLong(0);
            }
            String reader = "sample.reader";
            store.prefs.edit().putStringSet("titles:" + owner, Collections.singleton(reader)).commit();
            ShadowUsageStatsManager stats = shadowOf(context.getSystemService(UsageStatsManager.class));
            event(stats, start + 1000, UsageEvents.Event.ACTIVITY_RESUMED, reader, "ReaderActivity");
            store.addHint(owner, start + 2000, reader, "第一章");
            event(stats, start + 5000, UsageEvents.Event.KEYGUARD_SHOWN, "android", "");
            event(stats, start + 5100, UsageEvents.Event.SCREEN_NON_INTERACTIVE, "android", "");
            shadowOf(context.getSystemService(PowerManager.class)).setIsInteractive(false);
            shadowOf(context.getSystemService(KeyguardManager.class)).setKeyguardLocked(true);
            Recorder.pause(context, store);
            assertEquals(3, store.pendingCount(owner));
            assertThrows(Backend.HttpError.class, () -> Backend.upload(store));
            assertEquals(3, store.pendingCount(owner));

            Backend.login(store, base, "peer", "fixture");
            assertFalse(Backend.upload(store));
            assertEquals(1, uploads.size());
            Backend.login(store, base, "owner", "fixture");
            assertFalse(Backend.upload(store));
            assertEquals(0, store.pendingCount(owner));
            assertEquals(uploads.get(0), uploads.get(1));
            assertEquals("Bearer test-7", server.authorizations.get(1));
            JSONArray events = new JSONObject(uploads.get(1)).getJSONArray("events");
            assertEquals(start, events.getJSONObject(0).getLong("start_ms"));
            assertEquals(start + 1000, events.getJSONObject(0).getLong("end_ms"));
            JSONObject app = events.getJSONObject(1), title = events.getJSONObject(2);
            assertEquals(reader, app.getString("app"));
            assertEquals("ReaderActivity", app.getString("title"));
            assertEquals("android", title.getString("platform"));
            assertEquals("第一章", title.getString("title"));
            assertEquals(start + 2000, title.getLong("start_ms"));
            assertEquals(start + 5000, title.getLong("end_ms"));
        }
    }

    private static void event(ShadowUsageStatsManager stats, long time, int type, String pkg, String activity) {
        stats.addEvent(ShadowUsageStatsManager.EventBuilder.buildEvent().setTimeStamp(time)
                .setEventType(type).setPackage(pkg).setClass(activity).build());
    }

    @Test public void clientRegistrationAndLogoutPreserveTheRecordersQueue() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            String base = "http://127.0.0.1:" + server.socket.getLocalPort();
            JSONObject session = Backend.connect(store, base, "owner", "fixture", true);
            assertEquals(Boolean.TRUE, new JSONObject(server.sessionRequest).get("client_session"));
            assertEquals("android", session.getString("platform"));
            assertEquals(base, session.getString("server"));
            assertEquals(7, session.getJSONObject("user").getInt("id"));
            assertFalse(session.getBoolean("recording"));
            assertFalse(session.has("token"));
            String owner = store.owner();
            store.saveState(store.getWritableDatabase(), owner,
                    new Timeline(null, System.currentTimeMillis(), false, false, "", "", ""), true);
            store.enqueue(store.getWritableDatabase(), owner, "fixture.app", "Fixture", "", 10, 20);
            assertTrue(Backend.session(store).getBoolean("recording"));
            Backend.Connection credentials = Backend.connection(store);
            JSONObject day = (JSONObject) Backend.clientRequest(credentials, "GET", "/activity/day?date=2026-12-10", null);
            assertEquals("2026-12-10", day.getString("date"));
            assertEquals("Bearer test-7", server.authorizations.get(0));
            Backend.HttpError missing = assertThrows(Backend.HttpError.class,
                    () -> Backend.clientRequest(credentials, "DELETE", "/activity/rules/17", null));
            assertEquals(404, missing.status);
            assertEquals("规则不存在", missing.getMessage());
            assertEquals(403, assertThrows(Backend.HttpError.class,
                    () -> Backend.clientRequest(credentials, "GET", "/admin/users", null)).status);
            assertEquals(502, assertThrows(Backend.HttpError.class,
                    () -> Backend.clientRequest(credentials, "POST", "/ai/chat", new JSONObject())).status);
            assertEquals(502, assertThrows(Backend.HttpError.class,
                    () -> Backend.clientRequest(credentials, "GET", "/ai/models", null)).status);
            assertEquals(credentials.token, Backend.connection(store).token);

            JSONObject loggedOut = Backend.logout(context, store);
            assertTrue(loggedOut.isNull("user"));
            assertFalse(loggedOut.getBoolean("recording"));
            assertEquals("", store.owner());
            assertEquals("", Backend.connection(store).token);
            assertFalse(store.enabled(owner));
            assertEquals(1L, store.pendingCount(owner));
            assertTrue(server.loggedOut.await(5, TimeUnit.SECONDS));
            assertEquals("POST", server.logoutMethod);
            assertEquals("Bearer test-7", server.logoutAuthorization);
            assertEquals("", server.logoutBody);
        }
    }

    @Test public void offlineLogoutKeepsQueueAndTitlePermissions() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            Backend.login(store, "http://127.0.0.1:" + server.socket.getLocalPort(), "owner", "fixture");
            assertEquals(Boolean.TRUE, new JSONObject(server.sessionRequest).get("client_session"));
        }
        String owner = store.owner();
        store.prefs.edit().putStringSet("titles:" + owner, Collections.singleton("fixture.app")).commit();
        store.enqueue(store.getWritableDatabase(), owner, "fixture.app", "Fixture", "", 10, 20);
        assertTrue(Backend.logout(context, store).isNull("user"));
        assertEquals("", Backend.connection(store).token);
        assertEquals(1L, store.pendingCount(owner));
        assertTrue(store.allowed(owner).contains("fixture.app"));
    }

    @Test public void pearlPrefixStaysOnEveryRequestAndPreservesTheQueueOwner() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            String base = "http://127.0.0.1:" + server.socket.getLocalPort() + "/pearl";
            assertEquals(base, Backend.connect(store, base + "/api/", "owner", "fixture", true).getString("server"));
            String owner = store.owner();
            assertEquals(base + "|7", owner);
            store.enqueue(store.getWritableDatabase(), owner, "fixture.app", "Fixture", "", 10, 20);
            Backend.login(store, base + "/", "owner", "fixture");
            assertEquals(owner, store.owner());
            server.confirmUploads = true;
            assertFalse(Backend.upload(store));
            assertEquals(0, store.pendingCount(owner));
            Backend.clientRequest(Backend.connection(store), "GET", "/activity/day?date=2026-12-10", null);
            Backend.Connection invalid = new Backend.Connection(base + "/other", "fixture", owner, "owner", false);
            assertThrows(IllegalArgumentException.class,
                    () -> Backend.clientRequest(invalid, "GET", "/activity/day?date=2026-12-10", null));
            Backend.logout(context, store);
            assertTrue(server.loggedOut.await(5, TimeUnit.SECONDS));
            assertEquals(List.of("/pearl/api/register", "/pearl/api/login", "/pearl/api/activity/events",
                    "/pearl/api/activity/day?date=2026-12-10", "/pearl/api/logout"), server.paths);
            assertEquals(List.of("Bearer test-7", "Bearer test-7"), server.authorizations);
            assertEquals("Bearer test-7", server.logoutAuthorization);
        }
    }

    @Test public void correctionsResetAndManualEditsPreserveBodyAndBearer() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            Backend.login(store, "http://127.0.0.1:" + server.socket.getLocalPort() + "/pearl", "owner", "fixture");
            Backend.Connection account = Backend.connection(store);
            JSONArray ids = new JSONArray().put("episode-1").put("episode-2");
            JSONObject correction = new JSONObject().put("device_id", "android-device").put("event_ids", ids)
                    .put("title", "复习第一章 📚").put("project", "课程项目");
            JSONObject reset = new JSONObject().put("device_id", "android-device").put("event_ids", ids)
                    .put("reset", true);
            JSONObject manual = new JSONObject().put("category", "学习").put("description", "线下自习")
                    .put("start_ms", 1_797_003_000_123L).put("end_ms", 1_797_006_600_123L).put("project", "课程项目");
            JSONObject edited = new JSONObject(manual.toString()).put("end_ms", 1_797_006_900_456L).put("project", "");
            try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
                FrameLayout content = activity.get().findViewById(android.R.id.content);
                WebView web = (WebView) ((FrameLayout) content.getChildAt(0)).getChildAt(0);
                web.loadUrl(ClientAssets.ORIGIN + "/records.html");
                web.getWebViewClient().onPageFinished(web, web.getUrl());
                edit(web, 1, "POST", "/activity/corrections", correction);
                edit(web, 2, "POST", "/activity/corrections", reset);
                edit(web, 3, "POST", "/time-records", manual);
                edit(web, 4, "PUT", "/time-records/42", edited);
                edit(web, 5, "DELETE", "/time-records/42", JSONObject.NULL);
            }
            assertEquals(List.of(
                    new Mutation("POST", "/pearl/api/activity/corrections", "Bearer test-7", correction.toString()),
                    new Mutation("POST", "/pearl/api/activity/corrections", "Bearer test-7", reset.toString()),
                    new Mutation("POST", "/pearl/api/time-records", "Bearer test-7", manual.toString()),
                    new Mutation("PUT", "/pearl/api/time-records/42", "Bearer test-7", edited.toString()),
                    new Mutation("DELETE", "/pearl/api/time-records/42", "Bearer test-7", "")), server.edits);
            assertEquals(0, store.pendingCount(account.owner));
        }
    }

    private static void edit(WebView web, int id, String method, String path, Object body) throws Exception {
        JSONObject args = new JSONObject().put("method", method).put("path", path).put("body", body);
        String request = new JSONObject().put("action", "request").put("id", id).put("args", args).toString();
        shadowOf(web).getCreatedPorts().get(0)[1].postMessage(new WebMessage(request));
        String prefix = "window.campusNativeReceive(";
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
        while (System.nanoTime() < deadline) {
            shadowOf(Looper.getMainLooper()).idle();
            String script = shadowOf(web).getLastEvaluatedJavascript();
            if (script != null && script.startsWith(prefix)) {
                JSONObject reply = new JSONObject(script.substring(prefix.length(), script.length() - 2));
                if (reply.getInt("id") == id) {
                    assertTrue(reply.optString("error"), reply.getBoolean("ok"));
                    return;
                }
            }
            Thread.sleep(10);
        }
        fail("Missing native reply for " + method + " " + path);
    }

    @Test public void blockedSwitchRevokesOnlyTheNewSessionAndKeepsRecording() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            String base = "http://127.0.0.1:" + server.socket.getLocalPort();
            Backend.login(store, base, "owner", "fixture");
            String owner = store.owner();
            store.saveState(store.getWritableDatabase(), owner, new Timeline(null,
                    System.currentTimeMillis(), false, false, "", "", ""), true);
            assertThrows(IllegalStateException.class, () -> Backend.login(store, base, "peer", "fixture"));
            assertTrue(server.loggedOut.await(5, TimeUnit.SECONDS));
            assertEquals("Bearer test-8", server.logoutAuthorization);
            assertEquals("test-7", Backend.connection(store).token);
            assertEquals(owner, store.owner());
            assertTrue(store.enabled(owner));
        }
    }

    @Test public void returnToClientCapturesRecentUseBeforePeriodicJobRuns() throws Exception {
        Store store = Store.get(context);
        shadowOf(context.getSystemService(AppOpsManager.class)).setMode(AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(), context.getPackageName(), AppOpsManager.MODE_ALLOWED);
        try (LocalServer server = new LocalServer()) {
            Backend.login(store, "http://127.0.0.1:" + server.socket.getLocalPort(), "owner", "fixture");
            String owner = store.owner();
            store.saveState(store.getWritableDatabase(), owner, new Timeline(null,
                    System.currentTimeMillis() - 20_000, true, true, "fixture.reader", "Reader", ""), true);
            try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
                Store.worker.submit(() -> {}).get(5, TimeUnit.SECONDS);
                assertTrue(store.enabled(owner));
                assertEquals(1, store.pendingCount(owner));
                assertTrue(context.getSystemService(JobScheduler.class).getAllPendingJobs().stream()
                        .anyMatch(job -> !job.isPeriodic()));
            }
        }
    }

    @Test public void oneSyncJobDrainsSuccessfulBatchesAndRetriesOnlyOnFailure() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            Backend.login(store, "http://127.0.0.1:" + server.socket.getLocalPort(), "owner", "fixture");
            JobInfo job = queuedJob(store, 101);
            assertTrue(runJob(job));
            assertEquals(101, store.pendingCount(store.owner()));
            assertEquals(1, server.uploads.size());
            server.confirmUploads = true;
            assertFalse(runJob(job));
            assertEquals(0, store.pendingCount(store.owner()));
            assertEquals(4, server.uploads.size());
            assertEquals(server.uploads.get(0), server.uploads.get(1));
            assertEquals(50, new JSONObject(server.uploads.get(1)).getJSONArray("events").length());
            assertEquals(50, new JSONObject(server.uploads.get(2)).getJSONArray("events").length());
            assertEquals(1, new JSONObject(server.uploads.get(3)).getJSONArray("events").length());
        }
    }

    @Test public void stoppedJobLeavesFollowingBatchesQueued() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            Backend.login(store, "http://127.0.0.1:" + server.socket.getLocalPort(), "owner", "fixture");
            server.confirmUploads = true;
            JobParameters params = parameters(queuedJob(store, 51));
            var service = Robolectric.buildService(CollectorJob.class).create();
            try {
                assertTrue(service.get().onStartJob(params));
                Store.worker.submit(() -> {}).get(5, TimeUnit.SECONDS);
                assertTrue(service.get().onStopJob(params));
                shadowOf(Looper.getMainLooper()).idle();
                Store.worker.submit(() -> {}).get(5, TimeUnit.SECONDS);
                assertEquals(1, server.uploads.size());
                assertEquals(1, store.pendingCount(store.owner()));
                assertFalse(shadowOf(service.get()).getIsJobFinished());
            } finally {
                service.destroy();
            }
        }
    }

    private JobInfo queuedJob(Store store, int count) {
        for (int i = 0; i < count; i++) {
            store.enqueue(store.getWritableDatabase(), store.owner(), "fixture.app", "Fixture", "", i, i + 1);
        }
        CollectorJob.scheduleSync(context, store);
        return context.getSystemService(JobScheduler.class).getAllPendingJobs().stream()
                .filter(info -> !info.isPeriodic()).findFirst().orElseThrow();
    }

    private static JobParameters parameters(JobInfo job) {
        JobParameters params = Shadow.newInstanceOf(JobParameters.class);
        ReflectionHelpers.setField(params, "jobId", job.getId());
        return params;
    }

    private boolean runJob(JobInfo job) throws Exception {
        JobParameters params = parameters(job);
        var service = Robolectric.buildService(CollectorJob.class).create();
        try {
            CollectorJob sink = service.get();
            assertTrue(sink.onStartJob(params));
            for (int i = 0; i < 5 && !shadowOf(sink).getIsJobFinished(); i++) {
                Store.worker.submit(() -> {}).get(5, TimeUnit.SECONDS);
                shadowOf(Looper.getMainLooper()).idle();
            }
            assertTrue(shadowOf(sink).getIsJobFinished());
            return shadowOf(sink).getIsRescheduleNeeded();
        } finally {
            service.destroy();
        }
    }

    @Test public void bridge401PersistsExpiredSessionAndIgnoresDelayedOldCredentials() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            String base = "http://127.0.0.1:" + server.socket.getLocalPort();
            Backend.login(store, base, "owner", "fixture");
            Backend.Connection rejected = Backend.connection(store);
            server.rejectAuthorization = "Bearer " + rejected.token;
            try (var activity = Robolectric.buildActivity(ClientActivity.class).setup()) {
                Method request = ClientActivity.class.getDeclaredMethod("request", int.class, Object.class, JSONObject.class);
                request.setAccessible(true);
                request.invoke(activity.get(), 0, "field-401", new JSONObject()
                        .put("method", "GET").put("path", "/activity/day?date=2026-12-10"));
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
                while (!Backend.connection(store).token.isEmpty() && System.nanoTime() < deadline) Thread.sleep(15);
                assertEquals("", Backend.connection(store).token);
                assertTrue(Backend.session(store).isNull("user"));
                assertEquals(rejected.owner, store.owner());
                assertEquals(rejected.name, Backend.connection(store).name);
                assertEquals(Collections.singletonList(server.rejectAuthorization), server.authorizations);

                server.reconnectedToken = "new-token-for-same-account";
                Store.worker.submit(() -> Backend.connect(store, base, "owner", "fixture", false)).get(5, TimeUnit.SECONDS);
                Store.worker.submit(() -> Backend.expireToken(store, rejected)).get(5, TimeUnit.SECONDS);
                assertEquals(server.reconnectedToken, Backend.connection(store).token);
                assertEquals(7, Backend.session(store).getJSONObject("user").getInt("id"));
            }
        }
    }

    @Test public void upload401PreservesRecorderAndReplaysQueueWithTheNewToken() throws Exception {
        Store store = Store.get(context);
        try (LocalServer server = new LocalServer()) {
            String base = "http://127.0.0.1:" + server.socket.getLocalPort();
            Backend.login(store, base, "owner", "fixture");
            Backend.Connection rejected = Backend.connection(store);
            server.rejectAuthorization = "Bearer " + rejected.token;
            store.saveState(store.getWritableDatabase(), rejected.owner,
                    new Timeline(null, System.currentTimeMillis(), false, false, "", "", ""), true);
            store.enqueue(store.getWritableDatabase(), rejected.owner, "fixture.app", "Fixture", "", 10, 20);

            assertFalse(Store.worker.submit(() -> CollectorJob.sync(store)).get(5, TimeUnit.SECONDS));
            assertTrue(Backend.session(store).isNull("user"));
            assertTrue(Backend.session(store).getBoolean("recording"));
            assertEquals(rejected.owner, store.owner());
            assertEquals(rejected.name, Backend.connection(store).name);
            assertEquals(1L, store.pendingCount(rejected.owner));
            assertFalse(Store.worker.submit(() -> CollectorJob.sync(store)).get(5, TimeUnit.SECONDS));
            assertEquals(1, server.uploads.size());
            try (var activity = Robolectric.buildActivity(MainActivity.class).setup()) {
                View content = activity.get().findViewById(android.R.id.content);
                ArrayList<View> actions = new ArrayList<>();
                content.findViewsWithText(actions, "重新登录后同步", View.FIND_VIEWS_WITH_TEXT);
                assertEquals(1, actions.size());
                assertTrue(actions.get(0).performClick());
                assertTrue(ShadowAlertDialog.getLatestAlertDialog().isShowing());
            }

            server.reconnectedToken = "new-upload-token";
            server.confirmUploads = true;
            JSONObject session = Store.worker.submit(() -> Backend.connect(store, base, "owner", "fixture", false))
                    .get(5, TimeUnit.SECONDS);
            assertTrue(session.getBoolean("recording"));
            assertFalse(Store.worker.submit(() -> CollectorJob.sync(store)).get(5, TimeUnit.SECONDS));
            assertEquals(0L, store.pendingCount(rejected.owner));
            assertEquals(server.uploads.get(0), server.uploads.get(1));
            assertEquals("Bearer " + server.reconnectedToken, server.authorizations.get(1));
        }
    }

    private record Mutation(String method, String path, String authorization, String body) {}

    private static final class LocalServer implements AutoCloseable {
        final ServerSocket socket;
        final List<Mutation> edits = new CopyOnWriteArrayList<>();
        final List<String> paths = new CopyOnWriteArrayList<>();
        final List<String> uploads = new CopyOnWriteArrayList<>();
        final List<String> authorizations = new CopyOnWriteArrayList<>();
        final CountDownLatch loggedOut = new CountDownLatch(1);
        volatile String sessionRequest, logoutMethod, logoutAuthorization, logoutBody;
        volatile String rejectAuthorization;
        volatile String reconnectedToken;
        volatile boolean confirmUploads;

        LocalServer() throws IOException {
            socket = new ServerSocket(0, 5, InetAddress.getByName("127.0.0.1"));
            Thread handler = new Thread(() -> {
                while (!socket.isClosed()) {
                    try (Socket client = socket.accept()) {
                        handle(client);
                    } catch (IOException e) {
                        if (!socket.isClosed()) throw new AssertionError(e);
                    }
                }
            });
            handler.setDaemon(true);
            handler.start();
        }

        private void handle(Socket client) throws IOException {
            DataInputStream stream = new DataInputStream(client.getInputStream());
            String[] request = stream.readLine().split(" ");
            String path = request[1], line, authorization = "";
            paths.add(path);
            if (path.startsWith("/pearl/")) path = path.substring("/pearl".length());
            int length = 0;
            while ((line = stream.readLine()) != null && !line.isEmpty()) {
                String[] header = line.split(":", 2);
                if (header[0].equalsIgnoreCase("Content-Length")) length = Integer.parseInt(header[1].trim());
                if (header[0].equalsIgnoreCase("Authorization")) authorization = header[1].trim();
            }
            String body = new String(stream.readNBytes(length), StandardCharsets.UTF_8);
            String result, status = "200 OK";
            if (path.equals("/api/login") || path.equals("/api/register")) {
                sessionRequest = body;
                int id = body.contains("peer") ? 8 : 7;
                String token = reconnectedToken == null ? "test-" + id : reconnectedToken;
                result = "{\"token\":\"" + token + "\",\"user\":{\"id\":" + id + ",\"username\":\"local-test\"}}";
            } else if (path.equals("/api/logout")) {
                logoutMethod = request[0];
                logoutAuthorization = authorization;
                logoutBody = body;
                loggedOut.countDown();
                result = "{}";
            } else if (path.equals("/api/activity/corrections") || path.equals("/api/time-records")
                    || path.equals("/api/time-records/42")) {
                edits.add(new Mutation(request[0], request[1], authorization, body));
                result = "{\"ok\":true}";
            } else if (path.equals("/api/activity/day?date=2026-12-10")) {
                authorizations.add(authorization);
                if (authorization.equals(rejectAuthorization)) {
                    status = "401 Unauthorized";
                    result = "{\"error\":\"凭证已过期\"}";
                } else result = "{\"date\":\"2026-12-10\"}";
            } else if (path.equals("/api/activity/rules/17")) {
                status = "404 Not Found";
                result = "{\"error\":\"规则不存在\"}";
            } else if (path.equals("/api/admin/users")) {
                status = "403 Forbidden";
                result = "{\"error\":\"没有管理员权限\"}";
            } else if (path.equals("/api/ai/chat")) {
                status = "502 Bad Gateway";
                result = "{\"error\":\"模型供应商拒绝请求\"}";
            } else if (path.equals("/api/ai/models")) {
                result = "missing-json";
            } else if (path.equals("/api/activity/events")) {
                uploads.add(body);
                authorizations.add(authorization);
                if (authorization.equals(rejectAuthorization)) {
                    status = "401 Unauthorized";
                    result = "{\"error\":\"凭证已过期\"}";
                } else if (confirmUploads) {
                    try {
                        int count = new JSONObject(body).getJSONArray("events").length();
                        result = "{\"accepted\":" + count + ",\"duplicates\":0}";
                    } catch (JSONException e) { throw new IOException(e); }
                } else if (uploads.size() == 1) {
                    status = "503 Unavailable";
                    result = "{\"error\":\"test lost acknowledgement\"}";
                } else {
                    result = "{\"accepted\":0,\"duplicates\":3}";
                }
            } else {
                status = "404 Not Found";
                result = "{}";
            }
            byte[] bytes = result.getBytes(StandardCharsets.UTF_8);
            client.getOutputStream().write(("HTTP/1.1 " + status + "\r\nContent-Type: application/json\r\n" +
                    "Content-Length: " + bytes.length + "\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
            client.getOutputStream().write(bytes);
        }

        @Override public void close() throws IOException { socket.close(); }
    }

    @Test public void accessibleHeadingSkipsEditableAndPasswordFields() {
        AccessibilityNodeInfo node = AccessibilityNodeInfo.obtain();
        node.setVisibleToUser(true);
        node.setHeading(true);
        node.setText("页面标题");
        assertEquals("页面标题", TitleService.heading(node, new int[]{2}));
        node.setEditable(true);
        assertEquals("", TitleService.heading(node, new int[]{2}));
        node.setEditable(false);
        node.setPassword(true);
        assertEquals("", TitleService.heading(node, new int[]{2}));
        node.recycle();
    }

    @Test @Config(qualifiers = "zh-rCN-w390dp-h800dp-mdpi")
    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void homeOpensUnboundWithRecordingDisabled() throws IOException {
        shadowOf(context.getSystemService(AppOpsManager.class)).setMode(AppOpsManager.OPSTR_GET_USAGE_STATS,
                Process.myUid(), context.getPackageName(), AppOpsManager.MODE_IGNORED);
        try (var activity = Robolectric.buildActivity(MainActivity.class).setup()) {
            Store store = Store.get(activity.get());
            assertEquals("", store.owner());
            assertFalse(store.enabled(store.owner()));
            View content = activity.get().findViewById(android.R.id.content);
            content.measure(View.MeasureSpec.makeMeasureSpec(390, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(800, View.MeasureSpec.EXACTLY));
            content.layout(0, 0, 390, 800);
            String preview = System.getProperty("pearl.android.preview");
            if (preview != null) {
                Bitmap bitmap = Bitmap.createBitmap(390, 800, Bitmap.Config.ARGB_8888);
                content.draw(new Canvas(bitmap));
                try (FileOutputStream stream = new FileOutputStream(preview)) {
                    assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream));
                }
            }
            ArrayList<View> actions = new ArrayList<>();
            content.findViewsWithText(actions, "连接账号", View.FIND_VIEWS_WITH_TEXT);
            assertEquals(1, actions.size());
            actions.get(0).performClick();
            assertTrue(ShadowAlertDialog.getLatestAlertDialog().isShowing());
        }
    }
}
