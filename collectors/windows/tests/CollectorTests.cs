using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace CampusActivity
{
    internal static class CollectorTests
    {
        // Exercise Win32 against a window owned by this test, never the current user's foreground app.
        [STAThread]
        public static int Main(string[] args)
        {
            string folder = Path.Combine(Path.GetTempPath(), "campus-tray-test-" + Guid.NewGuid().ToString("N"));
            try
            {
                using (var window = new Form { Text = "采集器受控测试窗口" })
                {
                    var info = ForegroundWindow.FromWindow(window.Handle, false);
                    if (info == null || info.Title != window.Text || ForegroundWindow.FromWindow(window.Handle, true) != null)
                        throw new Exception("Win32 window title / self-exclusion");
                }
                var store = new LocalStore(folder);
                using (var settings = new Tray(store))
                using (var view = new Bitmap(settings.Width, settings.Height))
                {
                    var product = System.Diagnostics.FileVersionInfo.GetVersionInfo(Application.ExecutablePath);
                    if (product.ProductName != "CampusAI" || product.FileDescription != "CampusAI" ||
                        settings.Text != "CampusAI · 记录设置" || settings.Icon == null || settings.Icon == SystemIcons.Application)
                        throw new Exception("Missing CampusAI identity or icon");
                    settings.DrawToBitmap(view, new Rectangle(Point.Empty, settings.Size));
                    var controls = (TableLayoutPanel)settings.Controls[0];
                    var buttons = (FlowLayoutPanel)controls.GetControlFromPosition(0, 5);
                    var startButton = buttons.Controls.OfType<Button>().Single(b => b.Text == "开始记录");
                    if (settings.BackgroundImage == null || settings.BackgroundImage.Width < 500 ||
                        startButton.Enabled || startButton.BackColor != Color.FromArgb(184, 82, 70) ||
                        buttons.Bottom > controls.Height) throw new Exception("Collector settings layout or disconnected state");
                }
                var user = new Account { Server = "http://127.0.0.1:5000", UserId = 12, Username = "fixture" };
                user.SetToken("test-only-token");
                store.Save(user);
                if (store.Load().Token() != "test-only-token") throw new Exception("Account restore");
                var entries = new List<Activity>();
                var segmenter = new Segmenter(store.DeviceId, e => { entries.Add(e); store.Enqueue(user, e); });
                var editor = new WindowInfo("Code", "solver.py - 数据结构课设 - Visual Studio Code");
                var reader = new WindowInfo("msedge", "章节");
                long start = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() - 180000;
                for (int i = 0; i <= 60; i += 4) segmenter.Sample(start + i * 1000, editor);
                segmenter.Sample(start + 64000, reader);
                segmenter.Sample(start + 68000, null);
                segmenter.Sample(start + 72000, reader);
                segmenter.Sample(start + 120000, reader);
                segmenter.Sample(start + 124000, null);
                if (entries.Count != 4 || entries.Sum(e => e.end_ms - e.start_ms) != 72000 ||
                    entries[0].project != "数据结构课设" || entries[2].project != "" ||
                    entries.Select(e => e.id).Distinct().Count() != 4) throw new Exception("Activity duration or attribution");
                var restored = new LocalStore(folder);
                var other = new Account { Server = user.Server, UserId = 13 };
                if (restored.DeviceId != store.DeviceId || restored.Batch(user).Count != 4 || restored.Batch(other).Count != 0)
                    throw new Exception("Offline queue or account isolation");
                restored.ClearAccount();
                if (restored.Load() != null || restored.Batch(user).Count != 4 || restored.Batch(other).Count != 0)
                    throw new Exception("Signing out changed the offline queue");
                VerifySessions(new LocalStore(Path.Combine(folder, "sessions")));
                if (args.Length != 0) VerifyUpload(store, entries, args[0]).GetAwaiter().GetResult();
                Console.WriteLine("PASS controlled Win32 and editor attribution, idle/sleep segmentation, offline queue and account isolation");
                return 0;
            }
            catch (Exception error) { Console.Error.WriteLine(error); return 1; }
            finally
            {
                var resolved = new DirectoryInfo(folder);
                if (resolved.Exists && resolved.Parent.FullName.Equals(new DirectoryInfo(Path.GetTempPath()).FullName.TrimEnd(Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase)
                    && resolved.Name.StartsWith("campus-tray-test-", StringComparison.Ordinal))
                    resolved.Delete(true);
            }
        }

        // The test owns the entire transport. No request is sent to a user-configured service.
        private sealed class TestService : HttpMessageHandler
        {
            internal readonly Queue<TaskCompletionSource<HttpResponseMessage>> Pending =
                new Queue<TaskCompletionSource<HttpResponseMessage>>();
            internal readonly List<string> Revoked = new List<string>();
            internal bool Offline, RejectUpload;
            internal string Acknowledgement = "{\"accepted\":2,\"duplicates\":-1}";

            protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request,
                System.Threading.CancellationToken cancellation)
            {
                string path = request.RequestUri.AbsolutePath;
                if (!path.StartsWith("/pearl/api/", StringComparison.Ordinal)) throw new Exception("Lost API mount prefix");
                path = path.Substring("/pearl".Length);
                if (path == "/api/register" || path == "/api/login")
                {
                    var data = LocalStore.Json.Deserialize<Dictionary<string, object>>(await request.Content.ReadAsStringAsync());
                    if (request.Method != HttpMethod.Post || !true.Equals(data["client_session"]))
                        throw new Exception("Native session flag missing");
                    string name = (string)data["username"];
                    var user = new { username = name, id = name == "first" ? 1 : 2 };
                    return new HttpResponseMessage(HttpStatusCode.OK) {
                        Content = new StringContent(LocalStore.Json.Serialize(new { user = user, token = "test-" + name }))
                    };
                }
                if (request.Headers.Authorization == null || request.Headers.Authorization.Scheme != "Bearer")
                    throw new Exception("Expected native bearer");
                if (path == "/api/logout")
                {
                    if (request.Method != HttpMethod.Post || request.Content != null) throw new Exception("Invalid logout");
                    if (Offline) throw new HttpRequestException("offline");
                    Revoked.Add(request.Headers.Authorization.Parameter);
                    return new HttpResponseMessage(HttpStatusCode.OK);
                }
                if (path == "/api/activity/events")
                    return new HttpResponseMessage(RejectUpload ? HttpStatusCode.Unauthorized : HttpStatusCode.OK)
                        { Content = new StringContent(Acknowledgement) };
                if (path == "/api/time-records" || path == "/api/time-records/17" || path == "/api/activity/corrections" ||
                    path == "/api/activity/rules" || path == "/api/activity/rules/17")
                {
                    string payload = request.Content == null ? null : await request.Content.ReadAsStringAsync();
                    return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(LocalStore.Json.Serialize(
                        new { path = path, method = request.Method.Method, payload = payload })) };
                }
                if (path == "/api/user/profile") return new HttpResponseMessage(HttpStatusCode.Unauthorized);
                if (path != "/api/activity/day" && path != "/api/activity/week")
                    throw new Exception("Unexpected test route " + path);
                var pending = new TaskCompletionSource<HttpResponseMessage>();
                Pending.Enqueue(pending);
                return await pending.Task;
            }
        }

        private static async Task VerifyEditRoutes(Tray tray)
        {
            const long start = 1797037200000L;
            object body = new { category = "学习", description = "小组讨论", start_ms = start, end_ms = start + 1800000L };
            object correction = new { device_id = "notebook-01", event_ids = new[] { "test-01" },
                title = "答辩演练", project = "项目答辩" };
            object rule = new { platform = "android", app = "学习通", scope = "app", project = "数据结构" };
            foreach (var edit in new[] {
                new { method = "GET", path = "/activity/rules" },
                new { method = "POST", path = "/activity/rules" },
                new { method = "DELETE", path = "/activity/rules/17" },
                new { method = "POST", path = "/activity/corrections" },
                new { method = "POST", path = "/time-records" },
                new { method = "PUT", path = "/time-records/17" },
                new { method = "DELETE", path = "/time-records/17" } })
            {
                var data = edit.method == "DELETE" || edit.method == "GET" ? null :
                    edit.path == "/activity/rules" ? rule : edit.path == "/activity/corrections" ? correction : body;
                var echo = (Dictionary<string, object>)await tray.Request(edit.method, edit.path, data);
                if ((string)echo["path"] != "/api" + edit.path || (string)echo["method"] != edit.method ||
                    (string)echo["payload"] != (data == null ? null : LocalStore.Json.Serialize(data)))
                    throw new Exception("Changed edit route, method or timestamp in native transport");
            }
            Console.WriteLine("PASS project rule GET/POST/DELETE, activity corrections and manual entries preserving timestamps");
        }

        private static async Task ExpectStatus(Task<object> request, int status)
        {
            try { await request; }
            catch (ApiError error) { if (error.Status == status) return; throw; }
            throw new Exception("Expected error " + status);
        }

        private static void VerifySessions(LocalStore store)
        {
            Exception failure = null;
            using (var context = new ApplicationContext())
            using (var timer = new Timer { Interval = 5 })
            {
                timer.Tick += async (sender, args) => {
                    timer.Stop();
                    try { await ExerciseSessions(store); }
                    catch (Exception error) { failure = error; }
                    finally { context.ExitThread(); }
                };
                timer.Start();
                Application.Run(context);
            }
            if (failure != null) throw new Exception("Native session tests", failure);
        }

        private static async Task ExerciseSessions(LocalStore store)
        {
            const string server = "https://unit.invalid/pearl";
            if (store.LastServer != "") throw new Exception("Fresh Windows profile should use the shared login default");
            if (Service.ServerAddress("http：//192。168。1。100：5000/api/") != "http://192.168.1.100:5000")
                throw new Exception("Local server normalization");
            foreach (string suffix in new[] { "", "/", "/api", "/api/" })
                if (Service.ServerAddress(server + suffix) != server ||
                    Service.ServerAddress("https://unit.invalid" + suffix) != "https://unit.invalid")
                    throw new Exception("Service address normalization");
            foreach (string invalid in new[] {
                "http://unit.invalid", "https://unit.invalid/other", "https://unit.invalid/other/../pearl",
                "https://unit.invalid/%70earl", "https://unit.invalid/PEARL", "https://user@unit.invalid/pearl",
                server + "/other", server + "//", server + "/api/api", server + "?v=1", server + "#section" })
            {
                try { Service.ServerAddress(invalid); throw new Exception("Invalid service address accepted"); }
                catch (ApiError error) { if (error.Status != 400) throw; }
            }

            Func<string[], WindowInfo> fixture = apps => new WindowInfo("Code", "fixture.cs - test - Visual Studio Code");
            var service = new TestService();
            Account first;
            using (var tray = new Tray(store, fixture, service))
            {
                await tray.Connect(server + "/api/", "first", "fixture", true);
                first = store.Load();
                await VerifyEditRoutes(tray);
                tray.SetClientRecording(true);
                await Task.Delay(30);
                var delayedData = tray.Request("GET", "/activity/day", null);
                var delayedExpiry = tray.Request("GET", "/activity/week", null);
                await tray.Connect(server, "second", "fixture", false);
                var second = store.Load();
                if (second.ResumeRecording || store.Batch(first).Count != 1 || store.Batch(second).Count != 0 ||
                    service.Revoked.Single() != "test-first") throw new Exception("Recording crossed account boundary");
                service.Pending.Dequeue().SetResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent("{}") });
                service.Pending.Dequeue().SetResult(new HttpResponseMessage(HttpStatusCode.Unauthorized));
                await ExpectStatus(delayedData, 409);
                await ExpectStatus(delayedExpiry, 409);
                if (store.Load().Token() != "test-second") throw new Exception("Late response changed current session");
                await ExpectStatus(tray.Request("GET", "/user/profile", null), 401);
                if (store.Load().HasSession) throw new Exception("Rejected token persisted");
            }
            var offline = new TestService { Offline = true };
            using (var tray = new Tray(store, fixture, offline))
            using (var http = new HttpClient(offline, false))
            {
                await ExpectStatus(tray.Request("GET", "/activity/day", null), 401);
                await tray.Connect(server, "first", "fixture", false);
                try { await Service.Upload(http, store, store.Load()); throw new Exception("Bad acknowledgement accepted"); }
                catch (InvalidDataException) { }
                tray.SetClientRecording(true);
                offline.RejectUpload = true;
                await tray.SampleAndSync();
                if (!store.Load().ResumeRecording || store.Load().HasSession || store.Batch(first).Count != 1)
                    throw new Exception("Background expiry lost the recording owner, token or queue");
                await tray.Connect(server, "first", "fixture", false);
                offline.RejectUpload = false;
                offline.Acknowledgement = "{\"accepted\":1,\"duplicates\":0}";
                await tray.SampleAndSync();
                if (store.Batch(first).Count != 0 || !store.Load().ResumeRecording)
                    throw new Exception("Re-login did not resume the original queue");
                await Task.Delay(30);
                await tray.Logout();
                if (store.Load() != null || store.LastServer != server || store.Batch(first).Count != 1)
                    throw new Exception("Offline sign-out lost queue or saved address");
            }
            Console.WriteLine("PASS account switch during controlled recording, stale responses, expiry, bad ACK and offline logout");
        }

        private static async Task VerifyUpload(LocalStore store, List<Activity> entries, string address)
        {
            var uri = new Uri(address);
            if (!uri.IsLoopback) throw new ArgumentException("Use an isolated loopback test server.");
            var owner = new Account { Server = Service.ServerAddress(address), Username = "tray_test_" + Guid.NewGuid().ToString("N").Substring(0, 12) };
            using (var http = new HttpClient(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false }))
            {
                using (var result = await Service.Post(http, owner.Server + "/api/register", null,
                    new { username = owner.Username, password = "offline-test-account", client_session = true }).ConfigureAwait(false))
                {
                    result.EnsureSuccessStatusCode();
                    var data = LocalStore.Json.Deserialize<Dictionary<string, object>>(await result.Content.ReadAsStringAsync().ConfigureAwait(false));
                    owner.UserId = Convert.ToInt32(((Dictionary<string, object>)data["user"])["id"]);
                    owner.SetToken((string)data["token"]);
                }
                foreach (var entry in entries) store.Enqueue(owner, entry);
                int sent = await Service.Upload(http, store, owner).ConfigureAwait(false);
                if (sent != entries.Count || store.Batch(owner).Count != 0) throw new Exception("Upload or acknowledgement");
                foreach (var entry in entries) store.Enqueue(owner, entry);
                if (await Service.Upload(http, store, owner).ConfigureAwait(false) != sent) throw new Exception("Replay acknowledgement");
                http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", owner.Token());
                var day = DateTimeOffset.FromUnixTimeMilliseconds(entries[0].start_ms).ToOffset(TimeSpan.FromHours(8)).ToString("yyyy-MM-dd");
                string payload = await http.GetStringAsync(owner.Server + "/api/activity/day?date=" + day).ConfigureAwait(false);
                var summary = LocalStore.Json.Deserialize<Dictionary<string, object>>(payload);
                long dayStart = DateTimeOffset.ParseExact(day+" +08:00", "yyyy-MM-dd zzz", System.Globalization.CultureInfo.InvariantCulture).ToUnixTimeMilliseconds();
                long expected = entries.Sum(entry => Math.Max(0L, Math.Min(entry.end_ms, dayStart+86400000) - Math.Max(entry.start_ms, dayStart)));
                if (Convert.ToInt64(summary["total_ms"]) != expected) throw new Exception("Cross-device API duration");
                Console.WriteLine("PASS real Flask /api/activity/events, retry acknowledgement and daily totals");
            }
        }
    }
}
