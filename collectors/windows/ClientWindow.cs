using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace CampusActivity
{
    internal sealed class ClientWindow : Form
    {
        internal const string Host = "campus-client.invalid";
        internal const string StartPage = "https://" + Host + "/client.html";
        private readonly Tray recorder;
        private readonly string profile;
        private readonly WebView2 view;
        private int navigation;

        internal ClientWindow(Tray recorder, string profile)
        {
            this.recorder = recorder;
            this.profile = profile;
            Text = "校园达人 · CampusAI";
            ClientSize = new Size(1220, 820);
            MinimumSize = new Size(510, 480);
            StartPosition = FormStartPosition.CenterScreen;
            Icon = SystemIcons.Application;
            view = new WebView2 {
                Dock = DockStyle.Fill, AllowExternalDrop = false,
                DefaultBackgroundColor = Color.FromArgb(247, 246, 245)
            };
            Controls.Add(view);
            Shown += async (sender, args) => await Initialize();
            Activated += (sender, args) => NotifyResumed();
            FormClosing += (sender, args) => {
                if (args.CloseReason == CloseReason.UserClosing) { args.Cancel = true; Hide(); }
            };
        }

        private async Task Initialize()
        {
            try
            {
                string ui = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "ui");
                if (!File.Exists(Path.Combine(ui, "client.html")))
                    throw new FileNotFoundException("请保留 CampusActivity.exe 旁的 ui 文件夹。");
                var environment = await CoreWebView2Environment.CreateAsync(null, profile);
                await view.EnsureCoreWebView2Async(environment);
                var core = view.CoreWebView2;
                core.Settings.AreDevToolsEnabled = false;
                core.Settings.AreDefaultContextMenusEnabled = false;
                core.Settings.AreHostObjectsAllowed = false;
                core.Settings.IsStatusBarEnabled = false;
                core.NavigationStarting += (sender, args) => {
                    args.Cancel = !IsProductUri(args.Uri);
                    if (!args.Cancel) navigation++;
                };
                core.FrameNavigationStarting += (sender, args) => args.Cancel = !IsProductUri(args.Uri);
                core.NewWindowRequested += (sender, args) => args.Handled = true;
                core.LaunchingExternalUriScheme += (sender, args) => args.Cancel = true;
                core.PermissionRequested += (sender, args) => args.State = CoreWebView2PermissionState.Deny;
                core.DownloadStarting += (sender, args) => { args.Cancel = true; args.Handled = true; };
                core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
                    CoreWebView2WebResourceRequestSourceKinds.All);
                core.WebResourceRequested += (sender, args) => {
                    if (!IsProductUri(args.Request.Uri) && !args.Request.Uri.StartsWith("data:", StringComparison.OrdinalIgnoreCase))
                        args.Response = environment.CreateWebResourceResponse(Stream.Null, 403, "Forbidden", "Content-Type: text/plain");
                };
                core.SetVirtualHostNameToFolderMapping(Host, ui, CoreWebView2HostResourceAccessKind.Deny);
                core.WebMessageReceived += ReadMessage;
                ShowSession();
            }
            catch (WebView2RuntimeNotFoundException)
            {
                ShowStartupError("请安装 Microsoft Edge WebView2 Runtime 后重新打开校园达人。");
            }
            catch (Exception error)
            {
                if (!IsDisposed) ShowStartupError("客户端启动失败。" + error.Message);
            }
        }

        private void ShowStartupError(string message)
        {
            view.Hide();
            Controls.Add(new Label { Text = message, TextAlign = ContentAlignment.MiddleCenter, Dock = DockStyle.Fill });
            var settings = new Button { Text = "记录设置", Dock = DockStyle.Bottom, Height = 44 };
            settings.Click += (sender, args) => recorder.OpenSettings();
            Controls.Add(settings);
            settings.BringToFront();
        }

        internal void ShowSession()
        {
            if (view.CoreWebView2 != null) view.CoreWebView2.Navigate(StartPage);
        }

        internal void NotifyResumed()
        {
            var core = view.CoreWebView2;
            if (core != null && IsProductUri(core.Source))
                core.ExecuteScriptAsync("window.dispatchEvent(new Event('campus-resume'))");
        }

        internal static bool IsProductUri(string address)
        {
            Uri uri;
            return Uri.TryCreate(address, UriKind.Absolute, out uri) && uri.Scheme == "https"
                && uri.Host == Host && uri.Port == 443 && uri.UserInfo.Length == 0;
        }

        private static object Value(Dictionary<string, object> data, string name)
        {
            object value;
            return data != null && data.TryGetValue(name, out value) ? value : null;
        }

        private async void ReadMessage(object sender, CoreWebView2WebMessageReceivedEventArgs message)
        {
            if (!IsProductUri(message.Source)) return;
            int generation = navigation;
            object id;
            Dictionary<string, object> envelope;
            try
            {
                string body = message.TryGetWebMessageAsString();
                if (body == null || body.Length > 1024 * 1024) return;
                envelope = LocalStore.Json.Deserialize<Dictionary<string, object>>(body);
                id = Value(envelope, "id");
                if (!(id is int) && !(id is long) && !(id is string && ((string)id).Length <= 160)) return;
            }
            catch (ArgumentException) { return; }
            catch (InvalidOperationException) { return; }
            catch (COMException) { return; }

            object answer;
            try
            {
                var args = Value(envelope, "args") as Dictionary<string, object>;
                object data;
                switch (Value(envelope, "action") as string)
                {
                    case "session": data = recorder.Session(); break;
                    case "connect":
                        data = await recorder.Connect(Value(args, "server") as string,
                            Value(args, "username") as string, Value(args, "password") as string,
                            true.Equals(Value(args, "register")));
                        break;
                    case "request":
                        data = await recorder.Request(Value(args, "method") as string,
                            Value(args, "path") as string, Value(args, "body"));
                        break;
                    case "settings": recorder.OpenSettings(); data = null; break;
                    case "setRecording":
                        object enabled = Value(args, "enabled");
                        if (!(enabled is bool)) throw new ApiError(400, "请选择开始或暂停记录");
                        data = recorder.SetClientRecording((bool)enabled);
                        break;
                    case "logout": data = await recorder.Logout(); break;
                    default: throw new ApiError(400, "客户端操作无效");
                }
                answer = new { id = id, ok = true, data = data };
            }
            catch (ApiError error) { answer = new { id = id, ok = false, error = error.Message, status = error.Status }; }
            catch (TaskCanceledException) { answer = new { id = id, ok = false, error = "服务响应超时", status = 504 }; }
            catch (HttpRequestException) { answer = new { id = id, ok = false, error = "无法连接校园达人服务", status = 502 }; }
            catch (Exception) { answer = new { id = id, ok = false, error = "客户端操作失败，请重试", status = 500 }; }

            if (!IsDisposed && generation == navigation && IsProductUri(view.Source == null ? null : view.Source.AbsoluteUri))
                view.CoreWebView2.PostWebMessageAsJson(LocalStore.Json.Serialize(answer));
        }
    }
}
