using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

namespace CampusActivity
{
    internal sealed class Tray : Form
    {
        private readonly LocalStore store;
        private readonly HttpClient http, clientHttp;
        private readonly Func<string[], WindowInfo> readWindow;
        private readonly TextBox address = new TextBox(), username = new TextBox(), password = new TextBox();
        private readonly TextBox detailed = new TextBox();
        private string[] detailedApps = new string[0];
        private readonly Button login = new Button(), toggle = new Button(), openDay = new Button();
        private readonly Label status = new Label();
        private readonly NotifyIcon tray = new NotifyIcon();
        private readonly Icon appIcon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        private readonly ToolStripMenuItem trayToggle = new ToolStripMenuItem();
        private readonly Timer timer = new Timer { Interval = 4000 };
        private static readonly Color Accent = Color.FromArgb(184, 82, 70);
        private ClientWindow client;
        private Account account;
        private Segmenter segmenter;
        private bool started, recording, locked, syncing, signingIn, exiting;
        private const string Expired = "登录已过期，记录保留在本机。重新登录后即可同步。";
        private string syncStatus = "";
        private long nextSync;
        private static long Now() { return DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(); }

        internal Tray(LocalStore store, Func<string[], WindowInfo> readWindow = null, HttpMessageHandler handler = null)
        {
            this.store = store;
            this.readWindow = readWindow ?? ForegroundWindow.Read;
            var transport = handler ?? new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false };
            http = new HttpClient(transport, false) { Timeout = TimeSpan.FromSeconds(12) };
            clientHttp = new HttpClient(transport) { Timeout = TimeSpan.FromSeconds(45) };
            account = store.Load();
            if (account != null && !account.HasSession) syncStatus = Expired;
            Text = "CampusAI · 记录设置";
            Font = new Font("Microsoft YaHei UI", 10);
            ForeColor = Color.FromArgb(44, 40, 37);
            BackColor = Color.FromArgb(249, 245, 240);
            using (var stream = typeof(Tray).Assembly.GetManifestResourceStream("CampusActivity.PearlScene"))
            using (var scene = Image.FromStream(stream)) BackgroundImage = new Bitmap(scene);
            BackgroundImageLayout = ImageLayout.Stretch;
            ClientSize = new Size(542, 425);
            MinimumSize = new Size(480, 450);
            StartPosition = FormStartPosition.CenterScreen;
            Icon = appIcon;
            var grid = new TableLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(24),
                BackColor = Color.Transparent, ColumnCount = 2, RowCount = 8 };
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            var heading = new Label { Text = "自动记录", AutoSize = true, Font = new Font(Font.FontFamily, 20, FontStyle.Bold) };
            grid.Controls.Add(heading, 0, 0); grid.SetColumnSpan(heading, 2);
            grid.Controls.Add(new Label { Text = "服务地址", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 1);
            grid.Controls.Add(address, 1, 1);
            grid.Controls.Add(new Label { Text = "账号", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 2);
            grid.Controls.Add(username, 1, 2);
            grid.Controls.Add(new Label { Text = "密码", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 3);
            password.UseSystemPasswordChar = true;
            grid.Controls.Add(password, 1, 3);
            grid.Controls.Add(new Label { Text = "读取控件的应用", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 4);
            grid.Controls.Add(detailed, 1, 4);
            foreach (var input in new[] { address, username, password, detailed })
            {
                input.Dock = DockStyle.Fill; input.ForeColor = ForeColor; input.BackColor = Color.FromArgb(255, 252, 248);
                input.BorderStyle = BorderStyle.FixedSingle;
            }
            address.Text = account == null ? store.LastServer : account.Server;
            username.Text = account == null ? "" : account.Username;
            detailed.Text = account == null ? "" : account.DetailedApps;
            login.Text = "登录"; toggle.Text = "开始记录"; openDay.Text = "返回客户端";
            var buttons = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Fill, BackColor = Color.Transparent };
            foreach (var button in new[] { login, toggle, openDay })
            {
                button.AutoSize = true; button.FlatStyle = FlatStyle.Flat; button.Padding = new Padding(7, 3, 7, 3);
                button.FlatAppearance.BorderColor = Color.FromArgb(219, 202, 195);
                button.BackColor = button == toggle ? Accent : Color.FromArgb(253, 250, 246);
                button.ForeColor = button == toggle ? Color.White : ForeColor;
                buttons.Controls.Add(button);
            }
            grid.Controls.Add(buttons, 0, 5); grid.SetColumnSpan(buttons, 2);
            status.Dock = DockStyle.Fill;
            status.ForeColor = Accent;
            grid.Controls.Add(status, 0, 6); grid.SetColumnSpan(status, 2);
            var help = new Label { AutoSize = true, Text = "默认记录应用和窗口标题。需要文档或选中标签标题时，\n填写进程名，如 Code, msedge。锁屏或闲置 3 分钟暂停计时。\n关闭窗口可收至托盘，在托盘菜单暂停或退出。" };
            help.ForeColor = Color.FromArgb(97, 89, 84);
            grid.Controls.Add(help, 0, 7); grid.SetColumnSpan(help, 2);
            Controls.Add(grid);
            var menu = new ContextMenuStrip();
            menu.Items.Add("打开 CampusAI", null, (s, e) => RevealClient());
            menu.Items.Add("记录设置", null, (s, e) => OpenSettings());
            menu.Items.Add(trayToggle);
            menu.Items.Add("退出", null, (s, e) => { exiting = true; Close(); });
            tray.ContextMenuStrip = menu; tray.Icon = appIcon;
            tray.DoubleClick += (s, e) => RevealClient();
            trayToggle.Click += (s, e) => Toggle();
            toggle.Click += (s, e) => Toggle();
            login.Click += async (s, e) => await SignIn();
            detailed.Validated += (s, e) => SaveRecordingSettings();
            openDay.Click += (s, e) => { Hide(); RevealClient(); };
            timer.Tick += async (s, e) => await SampleAndSync();
            SystemEvents.SessionSwitch += SessionChanged;
            Shown += (s, e) => StartRecorder();
            FormClosing += ClosingWindow;
            Resize += (s, e) => { if (WindowState == FormWindowState.Minimized) Hide(); };
            RefreshStatus();
        }

        internal void StartClient()
        {
            StartRecorder();
            RevealClient();
        }

        private void StartRecorder()
        {
            if (started) return;
            if (!IsHandleCreated) CreateHandle();
            started = true;
            tray.Visible = true;
            if (account != null && account.ResumeRecording) SetRecording(true);
            RefreshStatus();
            timer.Start();
        }

        private void RevealClient()
        {
            if (client == null) client = new ClientWindow(this, store.WebProfile);
            client.Show();
            client.WindowState = FormWindowState.Normal;
            client.Activate();
        }

        internal void OpenSettings() { Show(); WindowState = FormWindowState.Normal; Activate(); }

        private void SaveRecordingSettings()
        {
            if (account == null || recording || account.DetailedApps == detailed.Text.Trim()) return;
            account.DetailedApps = detailed.Text.Trim();
            SavePreferences();
        }

        private void SavePreferences()
        {
            try { store.Save(account); }
            catch (IOException) { syncStatus = "无法保存本机设置，请检查可用空间"; }
            catch (UnauthorizedAccessException) { syncStatus = "无法写入本机设置，请检查目录权限"; }
            RefreshStatus();
        }

        private void RefreshStatus()
        {
            string state = recording ? "正在记录" : "已暂停";
            string identity = account == null ? "请登录 CampusAI 账号" : account.Username + " · " + state;
            status.Text = identity + (syncStatus.Length == 0 ? "" : "\n" + syncStatus);
            tray.Text = "CampusAI · " + state;
            toggle.Text = trayToggle.Text = recording ? "暂停记录" : "开始记录";
            toggle.Enabled = trayToggle.Enabled = account != null && (recording || account.HasSession) && !signingIn;
            login.Enabled = !signingIn && (!recording || !account.HasSession);
            address.Enabled = username.Enabled = detailed.Enabled = !recording && !signingIn;
            password.Enabled = login.Enabled;
        }

        private async Task SignIn()
        {
            try
            {
                await Connect(address.Text, username.Text, password.Text, false);
                if (client != null) client.ShowSession();
            }
            catch (Exception error) { syncStatus = "登录失败 · " + error.Message; }
            finally { password.Clear(); RefreshStatus(); }
        }

        internal object Session()
        {
            return new {
                platform = "windows", server = account == null ? address.Text : account.Server,
                recording = recording,
                user = account == null || !account.HasSession ? null : new {
                    id = account.UserId, username = account.Username, is_admin = account.IsAdmin
                }
            };
        }

        internal async Task<object> Connect(string baseAddress, string name, string pass, bool register)
        {
            if (signingIn) throw new ApiError(409, "正在处理登录，请稍候");
            string server = Service.ServerAddress(baseAddress);
            signingIn = true; syncStatus = "正在登录"; RefreshStatus();
            try
            {
                string endpoint = register ? "/api/register" : "/api/login";
                using (var response = await Service.Post(clientHttp, server + endpoint, null,
                    new { username = (name ?? "").Trim(), password = pass ?? "", client_session = true }))
                {
                    var data = (Dictionary<string, object>)await Service.Response(response);
                    var user = (Dictionary<string, object>)data["user"];
                    object admin;
                    var signed = new Account {
                        Server = server, UserId = Convert.ToInt32(user["id"]), Username = (string)user["username"],
                        IsAdmin = user.TryGetValue("is_admin", out admin) && Convert.ToBoolean(admin)
                    };
                    signed.SetToken((string)data["token"]);
                    var previous = account;
                    bool same = previous != null && previous.Server == server && previous.UserId == signed.UserId;
                    if (recording && !same) SetRecording(false);
                    signed.DetailedApps = same || previous == null ? detailed.Text.Trim() : "";
                    signed.ResumeRecording = same && recording;
                    store.LastServer = signed.Server;
                    store.Save(signed);
                    account = signed;
                    address.Text = signed.Server; username.Text = signed.Username; detailed.Text = signed.DetailedApps;
                    nextSync = 0; syncStatus = "登录成功";
                    if (previous != null && (!same || previous.Token() != (string)data["token"]))
                        await Service.Revoke(clientHttp, previous);
                    return Session();
                }
            }
            catch { syncStatus = "账号连接失败"; throw; }
            finally { signingIn = false; RefreshStatus(); }
        }

        internal async Task<object> Logout()
        {
            if (signingIn) throw new ApiError(409, "正在处理登录，请稍候");
            var previous = account;
            if (recording) SetRecording(false);
            store.ClearAccount();
            account = null; syncStatus = "";
            if (previous != null) address.Text = previous.Server;
            username.Clear(); password.Clear(); detailed.Clear();
            signingIn = true;
            RefreshStatus();
            try { await Service.Revoke(clientHttp, previous); }
            finally { signingIn = false; RefreshStatus(); }
            return Session();
        }

        internal object SetClientRecording(bool enabled)
        {
            if (enabled && (account == null || !account.HasSession || signingIn)) OpenSettings();
            else if (recording != enabled) SetRecording(enabled);
            return Session();
        }

        private void ExpireSession(Account owner)
        {
            if (!ReferenceEquals(owner, account) || !owner.HasSession) return;
            owner.ProtectedToken = null;
            syncStatus = Expired;
            SavePreferences();
        }

        internal async Task<object> Request(string method, string path, object data)
        {
            var owner = account;
            if (owner == null || !owner.HasSession) throw new ApiError(401, "请登录 CampusAI 账号");
            if (signingIn) throw new ApiError(409, "正在切换账号，请稍候");
            string url = owner.Server + Service.ApiPath(path);
            using (var response = await Service.Send(clientHttp, Service.ApiMethod(method), url, owner.Token(), data))
            {
                if (!ReferenceEquals(owner, account)) throw new ApiError(409, "账号已切换，请刷新后重试");
                if (response.StatusCode == HttpStatusCode.Unauthorized) ExpireSession(owner);
                if (!owner.HasSession) throw new ApiError(401, Expired);
                return await Service.Response(response);
            }
        }

        private void Toggle()
        {
            try { SetRecording(!recording); }
            catch (IOException e) { syncStatus = "写入本地队列失败 · " + e.Message; RefreshStatus(); }
        }
        private void SetRecording(bool enable)
        {
            if (account == null) return;
            if (enable)
            {
                var owner = account;
                account.DetailedApps = detailed.Text.Trim();
                detailedApps = account.DetailedApps.Split(new[] { ',', '，' }, StringSplitOptions.RemoveEmptyEntries)
                    .Select(name => name.Trim()).ToArray();
                segmenter = new Segmenter(store.DeviceId, entry => store.Enqueue(owner, entry));
                if (!locked) segmenter.Sample(Now(), readWindow(detailedApps));
            }
            else if (segmenter != null) segmenter.Sample(Now(), null);
            recording = account.ResumeRecording = enable; store.Save(account); RefreshStatus();
        }

        internal async Task SampleAndSync()
        {
            long now = Now();
            try { if (recording && !locked) segmenter.Sample(now, readWindow(detailedApps)); }
            catch (IOException error) { syncStatus = "本地记录暂未保存 · " + error.Message; RefreshStatus(); }
            var owner = account;
            if (owner == null || syncing || signingIn || !owner.HasSession || now < nextSync) return;
            syncing = true; nextSync = now + 15000;
            try
            {
                int count = await Service.Upload(http, store, owner);
                if (ReferenceEquals(owner, account) && owner.HasSession && count != 0)
                {
                    syncStatus = "已同步 · " + DateTime.Now.ToString("HH:mm:ss");
                    if (count == 50) nextSync = 0;
                }
            }
            catch (ApiError error)
            {
                if (error.Status == 401 && ReferenceEquals(owner, account) && owner.HasSession)
                {
                    ExpireSession(owner);
                    if (client != null) client.NotifyResumed();
                }
            }
            catch (Exception error)
            {
                if (ReferenceEquals(owner, account) && owner.HasSession)
                { syncStatus = "待同步，数据保留在本机 · " + error.Message; nextSync = now + 30000; }
            }
            finally { syncing = false; if (!IsDisposed) RefreshStatus(); }
        }

        private void SessionChanged(object sender, SessionSwitchEventArgs e)
        {
            if (!IsHandleCreated || IsDisposed) return;
            if (e.Reason != SessionSwitchReason.SessionLock && e.Reason != SessionSwitchReason.SessionUnlock) return;
            BeginInvoke((Action)(() => {
                locked = e.Reason == SessionSwitchReason.SessionLock;
                if (locked && recording) segmenter.Sample(Now(), null);
            }));
        }

        private void ClosingWindow(object sender, FormClosingEventArgs e)
        {
            SaveRecordingSettings();
            if (!exiting && e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; Hide(); return; }
            timer.Stop();
            if (recording && segmenter != null) segmenter.Sample(Now(), null);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && !IsDisposed)
            {
                SystemEvents.SessionSwitch -= SessionChanged;
                timer.Dispose(); tray.Visible = false;
                if (tray.ContextMenuStrip != null) tray.ContextMenuStrip.Dispose();
                tray.Dispose(); http.Dispose();
                if (client != null) client.Dispose();
                if (appIcon != null) appIcon.Dispose();
                clientHttp.Dispose();
                if (BackgroundImage != null) BackgroundImage.Dispose();
            }
            base.Dispose(disposing);
        }
    }
}
