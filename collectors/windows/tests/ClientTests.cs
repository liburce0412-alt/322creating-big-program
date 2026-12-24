using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace CampusActivity
{
    internal static partial class ClientTests
    {
        private sealed class TestTransport : DelegatingHandler
        {
            private readonly string api;
            internal TestTransport(string server)
                : base(new HttpClientHandler { UseCookies = false, UseProxy = false, AllowAutoRedirect = false })
            {
                api = server + "/api/";
            }

            protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellation)
            {
                if (!request.RequestUri.IsLoopback || !request.RequestUri.AbsoluteUri.StartsWith(api, StringComparison.Ordinal))
                    throw new InvalidOperationException("Test client must stay on the selected local API");
                return base.SendAsync(request, cancellation);
            }
        }

        [STAThread]
        public static int Main(string[] args)
        {
            if (args.Length < 1 || !new Uri(args[0]).IsLoopback) throw new ArgumentException("Use an isolated loopback service.");
            string server = Service.ServerAddress(args[0]);
            // Queue filenames include a full account hash and event id. Avoid the checkout path length limit.
            string root = Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar);
            string profile = Path.Combine(root, "client-test-" + Guid.NewGuid().ToString("N"));
            string captures = args.Contains("--capture") ? Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "validation") : null;
            int result = 1;
            try
            {
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                var store = new LocalStore(profile);
                using (var context = new ApplicationContext())
                using (var tray = new Tray(store, apps => new WindowInfo("Code", "线性表.cpp - 数据结构课设 - Visual Studio Code"),
                    new TestTransport(server)))
                using (var timer = new System.Windows.Forms.Timer { Interval = 20 })
                {
                    timer.Tick += async (sender, e) => {
                        timer.Stop();
                        try { await Run(tray, store, server, captures); result = 0; }
                        catch (Exception error) { Console.Error.WriteLine(error); }
                        try { await CloseClient(tray); }
                        catch (Exception error) { Console.Error.WriteLine(error); result = 1; }
                        context.ExitThread();
                    };
                    tray.StartClient();
                    timer.Start();
                    Application.Run(context);
                }
            }
            finally
            {
                var directory = new DirectoryInfo(profile);
                if (directory.Exists && directory.Parent.FullName.Equals(root, StringComparison.OrdinalIgnoreCase)
                    && directory.Name.StartsWith("client-test-", StringComparison.Ordinal)
                    && (directory.Attributes & FileAttributes.ReparsePoint) == 0)
                {
                    for (int n = 0; directory.Exists && n < 12; n++)
                    {
                        try
                        {
                            foreach (var item in directory.EnumerateFiles("*", SearchOption.AllDirectories))
                                if ((item.Attributes & FileAttributes.ReadOnly) != 0)
                                    item.Attributes &= ~FileAttributes.ReadOnly;
                            directory.Delete(true);
                        }
                        catch (IOException) { Thread.Sleep(250); }
                        catch (UnauthorizedAccessException) { Thread.Sleep(250); }
                        directory.Refresh();
                    }
                    if (directory.Exists) { Console.Error.WriteLine("Test WebView profile still in use: " + profile); result = 1; }
                }
            }
            return result;
        }

        private static async Task CloseClient(Tray tray)
        {
            var view = Application.OpenForms.OfType<ClientWindow>().SelectMany(window => window.Controls.OfType<WebView2>()).FirstOrDefault();
            var core = view == null ? null : view.CoreWebView2;
            var exited = new TaskCompletionSource<bool>();
            if (core != null) core.Environment.BrowserProcessExited += (sender, args) => exited.TrySetResult(true);
            tray.Dispose();
            if (core != null) await Task.WhenAny(exited.Task, Task.Delay(8000));
        }

        private static async Task Run(Tray tray, LocalStore store, string server, string captures)
        {
            var window = Application.OpenForms.OfType<ClientWindow>().Single();
            Check(window.Text == "CampusAI" && window.Icon == tray.Icon, "CampusAI window title and tray icon");
            var view = window.Controls.OfType<WebView2>().Single();
            if (captures != null) window.ClientSize = new System.Drawing.Size(1440, 1100);
            await Wait(async () => {
                var failure = window.Controls.OfType<Label>().FirstOrDefault();
                if (failure != null) throw new Exception(failure.Text);
                return view.CoreWebView2 != null && view.Source != null &&
                    ClientWindow.IsProductUri(view.Source.AbsoluteUri) && await view.ExecuteScriptAsync("document.readyState") == "\"complete\"";
            }, "embedded startup");
            await Page(view, "/login.html");
            var session = Data(await Bridge(view, "session", null));
            Check(session["user"] == null && (string)session["platform"] == "windows" && !(bool)session["recording"], "public Windows session");
            Check((string)session["server"] == "" && await view.ExecuteScriptAsync(
                "campusClient.defaultServer.startsWith('https://') && document.querySelector('#server').value === campusClient.defaultServer")
                == "true", "shared initial service address");
            CheckStatus(await Bridge(view, "request", new { method = "GET", path = "/activity/day" }), 401);
            CheckStatus(await Bridge(view, "setRecording", new { enabled = "true" }), 400);
            Check(!(bool)Data(await Bridge(view, "setRecording", new { enabled = true }))["recording"] && tray.Visible,
                "account required before recording");
            tray.Hide();

            string name = "native_test_" + Guid.NewGuid().ToString("N").Substring(0, 10);
            string secret = Guid.NewGuid().ToString("N");
            var connected = Data(await Bridge(view, "connect", new { server = server, username = name, password = secret, register = true }));
            Check(((Dictionary<string, object>)connected["user"])["username"].Equals(name) &&
                !connected.ContainsKey("token") && !LocalStore.Json.Serialize(connected).Contains("ProtectedToken"), "register / bearer isolation");
            var registered = store.Load();
            Check(registered.Username == name && registered.Token().Length > 30, "shared DPAPI account");
            await view.ExecuteScriptAsync("campusClient.save(" + LocalStore.Json.Serialize(connected) + ")");

            string day = DateTimeOffset.UtcNow.ToOffset(TimeSpan.FromHours(8)).ToString("yyyy-MM-dd");
            Data(await Bridge(view, "request", new { method = "GET", path = "/activity/day?date=" + day }));
            Data(await Bridge(view, "request", new { method = "GET", path = "/user/achievements/all" }));
            Data(await Bridge(view, "request", new { method = "GET", path = "/ai/models" }));
            foreach (string path in new[] { "//example.invalid/api", "https://example.invalid/api", "/activity/../login",
                "/activity/%2e%2e/login", "/activity//day", "/login", "/register" })
                CheckStatus(await Bridge(view, "request", new { method = "GET", path = path }), 400);
            CheckStatus(await Bridge(view, "request", new { method = "PATCH", path = "/activity/day" }), 405);
            Data(await Bridge(view, "settings", null));
            Check(tray.Visible, "native recording settings");
            ((TextBox)((TableLayoutPanel)tray.Controls[0]).GetControlFromPosition(1, 4)).Text = "Code";
            tray.ValidateChildren();
            Check(store.Load().DetailedApps == "Code", "native recording preferences");
            tray.Hide();
            string activityDate = await AddTestActivities(tray);
            var signedOut = Data(await Bridge(view, "logout", null));
            Check(signedOut["user"] == null && (string)signedOut["server"] == server && store.Load() == null, "shared logout");
            await VerifyRevocation(registered);
            await view.ExecuteScriptAsync("campusClient.save(" + LocalStore.Json.Serialize(signedOut) + ")");

            if (view.Source == null || view.Source.AbsolutePath != "/login.html") window.ShowSession();
            await Page(view, "/login.html");
            await Wait(async () => await view.ExecuteScriptAsync("Boolean(document.querySelector('#login-form input#server'))") == "true", "login form rendered");
            await view.ExecuteScriptAsync(@"(() => {
                  const server = document.querySelector('#server, #server-address, input[name=server], input[type=url]');
                  const form = document.querySelector('#login-form');
                  if (!server || !form) throw new Error('login form unavailable');
                  server.value = " + LocalStore.Json.Serialize(server) + @";
                  form.querySelector('#username').value = " + LocalStore.Json.Serialize(name) + @";
                  form.querySelector('#password').value = " + LocalStore.Json.Serialize(secret) + @";
                  form.requestSubmit();
                })()");
            await Wait(async () => {
                string alert = await view.ExecuteScriptAsync("document.querySelector('#error-msg')?.textContent || ''");
                if (alert != "\"\"" && alert != "null") throw new Exception("Embedded login failed: " + alert);
                var saved = store.Load();
                return saved != null && saved.Username == name;
            }, "embedded login form");
            foreach (string path in new[] { "/activity.html", "/achievements.html", "/ai-report.html" })
            {
                if (path != "/activity.html" || activityDate != day)
                    view.CoreWebView2.Navigate("https://" + ClientWindow.Host + path +
                        (path == "/activity.html" ? "?date=" + activityDate : ""));
                await Page(view, path);
                Check(await view.ExecuteScriptAsync("document.body.innerText.length > 10") == "true", "embedded " + path);
                Data(await Bridge(view, "session", null));
                if (path == "/activity.html")
                {
                    await VerifyViews(view, captures);
                    await VerifyMixedRecords(view, activityDate, captures);
                    await VerifyProjectRules(view, activityDate, captures);
                }
                if (path == "/achievements.html")
                    await Wait(async () => await view.ExecuteScriptAsync(
                        "Boolean(document.querySelector('.day-cell[data-date]') && document.querySelector('#milestone-grid > *'))")
                        == "true", "achievement cards and heatmap");
            }
            await view.ExecuteScriptAsync("fetch('/assets/caesar-orb.frag').then(async response => window._shaderReady = response.ok && (await response.text()).length > 100)");
            await Wait(async () => await view.ExecuteScriptAsync("Boolean(window._shaderReady)") == "true", "embedded shader");
            if (captures != null) await Capture(view, captures, "windows-ai.png");

            string productPage = view.CoreWebView2.Source;
            var cancelled = new TaskCompletionSource<bool>();
            view.CoreWebView2.NavigationStarting += (sender, args) => {
                if (args.Uri == "https://example.invalid/blocked") cancelled.TrySetResult(args.Cancel);
            };
            view.CoreWebView2.Navigate("https://example.invalid/blocked");
            await Wait(() => Task.FromResult(cancelled.Task.IsCompleted), "blocked off-origin navigation");
            Check(await cancelled.Task, "external navigation blocked");
            await Wait(() => Task.FromResult(view.CoreWebView2.Source == productPage), "product view after canceled navigation");
            Check((bool)Data(await Bridge(view, "setRecording", new { enabled = true }))["recording"] &&
                store.Load().ResumeRecording, "start with controlled input");
            Check(!(bool)Data(await Bridge(view, "setRecording", new { enabled = false }))["recording"] &&
                !store.Load().ResumeRecording, "pause recording");
            var authenticated = store.Load();
            Data(await Bridge(view, "logout", null));
            await VerifyRevocation(authenticated);
            window.Close();
            Check(!window.Visible && !window.IsDisposed, "close to tray");
            tray.StartClient();
            Check(window.Visible, "tray restores the same window");
            Console.WriteLine("PASS WebView2 registration and login, timeline, achievements, AI page, controlled start/pause, settings, token revocation and tray");
        }

        // Minutes per preceding day, in reverse chronological order.
        private static readonly int[] PreviousCodingMinutes = { 85, 132, 43, 116, 78, 51 };
        private const int DailyReadingMinutes = 35;

        private static async Task<string> AddTestActivities(Tray tray)
        {
            // Stable clock times let the same form inputs exercise overlaps on every run.
            var clock = DateTimeOffset.UtcNow.ToOffset(TimeSpan.FromHours(8));
            var local = new DateTimeOffset(clock.Date.AddHours(11).AddMinutes(10), clock.Offset);
            if (local > clock) local = local.AddDays(-1);
            long now = local.ToUnixTimeMilliseconds();
            Func<int, int, string, string, string, bool, Activity> item = (from, to, app, title, project, mobile) =>
                new Activity {
                    id = Guid.NewGuid().ToString("N"), device_id = mobile ? "phone-01" : "notebook-01",
                    platform = mobile ? "android" : "windows", app = app, title = title, project = project,
                    start_ms = now - from * 60000L, end_ms = now - to * 60000L
                };
            var events = new List<Activity> {
                item(178, 126, "Visual Studio Code", "排序算法.cpp", "数据结构课设", false),
                item(143, 134, "学习通", "第四章 · 时间复杂度", "数据结构课设", true),
                item(115, 85, "Microsoft Edge", "校园调研 · 访谈记录", "软件工程", false),
                item(74, 57, "微信读书", "设计中的设计", "课外阅读", true),
                item(48, 13, "PowerPoint", "期末答辩.pptx", "软件工程", false),
                item(10, 0, "备忘录", "整理本周学习笔记", "课程复习", true)
            };
            for (int i = 0; i < PreviousCodingMinutes.Length; i++)
            {
                int start = (int)local.TimeOfDay.TotalMinutes + 1440 * (i + 1) - 540;
                events.Add(item(start, start - PreviousCodingMinutes[i], "Visual Studio Code", "每日算法练习", "数据结构课设", false));
                events.Add(item(start - 240, start - 240 - DailyReadingMinutes, "微信读书", "设计中的设计", "课外阅读", true));
            }
            // Keep the rule fixture outside this week's totals and the editing scenario.
            const int priorWeek = 7 * 1440;
            events.Add(item(priorWeek + 41, priorWeek + 40, "系统桌面", "com.miui.home.launcher.Launcher", "", true));
            events.Add(item(priorWeek + 40, priorWeek + 20, "学习通", "算法复杂度", "", true));
            events.Add(item(priorWeek + 20, priorWeek + 17, "Android 系统屏幕", "亮屏 · 前台应用未识别", "", true));
            events.Add(item(priorWeek + 17, priorWeek, "学习通", "阅读课件", "", true));
            var receipt = (Dictionary<string, object>)await tray.Request("POST", "/activity/events", new { events = events });
            Check(Convert.ToInt32(receipt["accepted"]) == events.Count, "controlled activity ingestion");
            return local.ToString("yyyy-MM-dd");
        }

        private static Task Rendered(WebView2 view, string condition, string label)
        {
            return Wait(async () => await view.ExecuteScriptAsync("Boolean(" + condition + ")") == "true", label);
        }

        private static async Task PressKey(WebView2 view, string key, int virtualKey)
        {
            // Only the isolated test WebView receives these keys, regardless of desktop focus.
            foreach (string type in new[] { "rawKeyDown", "keyUp" })
                await view.CoreWebView2.CallDevToolsProtocolMethodAsync("Input.dispatchKeyEvent",
                    LocalStore.Json.Serialize(new { type = type, key = key, code = key, windowsVirtualKeyCode = virtualKey }));
        }

        private static async Task Choose(WebView2 view, string selector, string value)
        {
            var result = await view.ExecuteScriptAsync(@"(() => {
                const control = document.querySelector('" + selector + @"');
                control.value = " + LocalStore.Json.Serialize(value) + @";
                return control.dispatchEvent(new Event('change', { bubbles: true }));
            })()");
            Check(result == "true", "selection " + selector);
        }

        private static async Task VerifyViews(WebView2 view, string captures)
        {
            const string appFilter = ".journal-filter select[aria-label=按应用筛选]";
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 6 && " +
                "document.querySelectorAll('" + appFilter + " option').length === 7", "six activities and app selector");
            if (captures != null) await CaptureTimeline(view, captures, "windows-activity.png");
            await Choose(view, appFilter, "PowerPoint");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 1 && " +
                "document.querySelector('.journal-row').textContent.includes('期末答辩.pptx')", "app filter");
            await view.ExecuteScriptAsync("[...document.querySelectorAll('.view-switch button')].find(b => b.textContent.trim() === '设备').click()");
            await Rendered(view, "document.querySelectorAll('.break-row').length === 2 && " +
                "document.querySelectorAll('button.app-rank').length === 5", "two devices and five top apps");
            Check(await view.ExecuteScriptAsync("document.querySelector('.app-rank span').textContent === 'Visual Studio Code' && " +
                "document.querySelector('.app-rank b').textContent.includes('52')") == "true", "usage sorted by duration");
            await view.ExecuteScriptAsync("document.querySelector('.app-usage button[aria-expanded]').click()");
            await Rendered(view, "document.querySelectorAll('button.app-rank').length === 6", "expand app ranking");
            if (captures != null) await Capture(view, captures, "windows-devices.png");
            await view.ExecuteScriptAsync("document.querySelector('button.app-rank').click()");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 1 && " +
                "document.querySelector('" + appFilter + "').value === 'Visual Studio Code' && " +
                "document.querySelector('.journal-row').textContent.includes('排序算法.cpp')", "rank to matching activity");
            await Choose(view, appFilter, "");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 6", "clear app filter");
            await view.ExecuteScriptAsync("[...document.querySelectorAll('.view-switch button')].find(b => b.textContent.trim() === '周报').click()");
            await Rendered(view, "document.querySelector('.project-week-fill') && document.querySelector('.project-week-record') && " +
                "document.querySelectorAll('.app-rank').length === 5", "weekly chart, day details and ranking");
            if (captures != null) await Capture(view, captures, "windows-week.png");
            await Choose(view, ".project-week-picker select", "软件工程");
            await Rendered(view, "document.querySelectorAll('.project-week-record').length === 2 && " +
                "document.querySelector('.project-week-records').textContent.includes('期末答辩.pptx')", "filter week by project");
            await view.ExecuteScriptAsync("document.querySelector('.project-week-day-link').click()");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 6", "open daily timeline from week");
            Console.WriteLine("PASS app selection, device totals, ranked usage, drill-down and weekly project details");
        }

        private static async Task Capture(WebView2 view, string directory, string name)
        {
            Directory.CreateDirectory(directory);
            await Task.Delay(1200);
            string path = Path.Combine(directory, name);
            using (var output = File.Create(path))
                await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, output);
            Console.WriteLine("Captured embedded client with synthetic activity: " + path);
        }

        private static async Task VerifyRevocation(Account account)
        {
            using (var http = new HttpClient(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false }))
            using (var response = await Service.Send(http, HttpMethod.Get, account.Server + "/api/user/profile", account.Token(), null))
                Check(response.StatusCode == HttpStatusCode.Unauthorized, "server logout did not invalidate client session");
        }

        private static async Task<Dictionary<string, object>> Bridge(WebView2 view, string action, object args)
        {
            string id = Guid.NewGuid().ToString("N");
            string key = LocalStore.Json.Serialize("_campusTest_" + id);
            string message = LocalStore.Json.Serialize(LocalStore.Json.Serialize(new { id = id, action = action, args = args }));
            await view.ExecuteScriptAsync(@"(() => {
               const read = event => {
                 if (event.data.id !== " + LocalStore.Json.Serialize(id) + @") return;
                 chrome.webview.removeEventListener('message', read);
                 window[" + key + @"] = event.data;
               };
               chrome.webview.addEventListener('message', read);
               chrome.webview.postMessage(" + message + @");
            })()");
            string response = null;
            await Wait(async () => {
                response = await view.ExecuteScriptAsync("window[" + key + "] || null");
                return response != "null";
            }, "WebView reply to " + action);
            return LocalStore.Json.Deserialize<Dictionary<string, object>>(response);
        }

        private static Dictionary<string, object> Data(Dictionary<string, object> reply)
        {
            object error;
            Check((bool)reply["ok"], reply.TryGetValue("error", out error) ? (string)error : "bridge reply");
            return reply["data"] as Dictionary<string, object>;
        }

        private static void CheckStatus(Dictionary<string, object> result, int status)
        {
            Check(!(bool)result["ok"] && Convert.ToInt32(result["status"]) == status, "HTTP status " + status);
        }

        private static Task Page(WebView2 view, string path)
        {
            return Wait(async () => view.Source != null && view.Source.AbsolutePath == path &&
                await view.ExecuteScriptAsync("document.readyState") == "\"complete\"", "embedded page " + path);
        }

        private static async Task Wait(Func<Task<bool>> condition, string name)
        {
            var runtime = Stopwatch.StartNew();
            while (runtime.Elapsed < TimeSpan.FromSeconds(20))
            {
                if (await condition()) return;
                await Task.Delay(100);
            }
            throw new Exception("Timed out: " + name);
        }

        private static void Check(bool ok, string message)
        {
            if (!ok) throw new Exception(message);
        }
    }
}
