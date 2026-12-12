using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Automation;

namespace CampusActivity
{
    public sealed class Activity
    {
        public string id { get; set; }
        public string device_id { get; set; }
        public string platform { get; set; }
        public string app { get; set; }
        public string title { get; set; }
        public string project { get; set; }
        public long start_ms { get; set; }
        public long end_ms { get; set; }
    }

    internal sealed class WindowInfo
    {
        internal string App, Title, Project;
        internal WindowInfo(string app, string title)
        {
            App = app;
            Title = title;
            Project = "";
            if (!app.Equals("Code", StringComparison.OrdinalIgnoreCase) &&
                !app.Equals("Cursor", StringComparison.OrdinalIgnoreCase)) return;
            var pieces = title.Split(new[] { " - ", " — ", " – " }, StringSplitOptions.RemoveEmptyEntries);
            if (pieces.Length >= 2 &&
                (pieces[pieces.Length - 1].StartsWith("Visual Studio Code", StringComparison.OrdinalIgnoreCase) ||
                 pieces[pieces.Length - 1].Equals("Cursor", StringComparison.OrdinalIgnoreCase)))
            {
                // An editor showing only a loose file does not establish the workspace name.
                var label = pieces[pieces.Length - 2].Trim();
                if (pieces.Length >= 3 && label.Length <= 256) Project = label;
            }
        }
    }

    internal static class ForegroundWindow
    {
        private static readonly string[] LockWindows = { "LockApp", "LogonUI", "CredentialUIBroker" };
        [StructLayout(LayoutKind.Sequential)]
        private struct LastInput { public uint size; public uint tick; }
        [DllImport("user32.dll")] private static extern bool GetLastInputInfo(ref LastInput input);
        [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int GetWindowText(IntPtr window, StringBuilder text, int length);

        internal static WindowInfo Read(string[] detailedApps)
        {
            var input = new LastInput { size = (uint)Marshal.SizeOf(typeof(LastInput)) };
            if (!GetLastInputInfo(ref input) || unchecked((uint)Environment.TickCount - input.tick) >= 180000) return null;
            var window = GetForegroundWindow();
            var info = FromWindow(window, true);
            if (info != null && Array.Exists(detailedApps, n => n.Equals(info.App, StringComparison.OrdinalIgnoreCase)))
            {
                string selected = ControlTitle(window);
                if (!String.IsNullOrWhiteSpace(selected) && info.Title.IndexOf(selected, StringComparison.OrdinalIgnoreCase) < 0)
                {
                    string combined = String.IsNullOrEmpty(info.Title) ? selected : info.Title + " · " + selected;
                    info.Title = combined.Substring(0, Math.Min(combined.Length, 1024));
                }
            }
            return info;
        }

        internal static string ControlTitle(IntPtr window)
        {
            try
            {
                var root = AutomationElement.FromHandle(window);
                var heading = new OrCondition(
                    new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Document),
                    new AndCondition(new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.TabItem),
                        new PropertyCondition(SelectionItemPattern.IsSelectedProperty, true)));
                var element = root.FindFirst(TreeScope.Descendants, new AndCondition(heading,
                    new PropertyCondition(AutomationElement.IsPasswordProperty, false),
                    new PropertyCondition(AutomationElement.IsOffscreenProperty, false)));
                return element == null ? "" : element.Current.Name;
            }
            catch (ElementNotAvailableException) { return ""; }
            catch (InvalidOperationException) { return ""; }
            catch (COMException) { return ""; }
        }

        internal static WindowInfo FromWindow(IntPtr window, bool excludeOwnWindow)
        {
            if (window == IntPtr.Zero) return null;
            uint pid;
            if (GetWindowThreadProcessId(window, out pid) == 0) return null;
            using (var self = Process.GetCurrentProcess())
                if (excludeOwnWindow && pid == self.Id) return null;
            try
            {
                using (var process = Process.GetProcessById((int)pid))
                {
                    string app = process.ProcessName;
                    if (Array.Exists(LockWindows, n => n.Equals(app, StringComparison.OrdinalIgnoreCase))) return null;
                    var title = new StringBuilder(1025);
                    GetWindowText(window, title, title.Capacity);
                    return new WindowInfo(app, title.ToString());
                }
            }
            catch (ArgumentException) { return null; } // Window closed between the two Win32 calls.
            catch (InvalidOperationException) { return null; }
            catch (System.ComponentModel.Win32Exception) { return null; }
        }

    }

    // A sample confirms the preceding foreground window up to this tick. Long gaps
    // after sleep and invisible intervals are never filled in by the next sample.
    internal sealed class Segmenter
    {
        private readonly string device;
        private readonly Action<Activity> save;
        private WindowInfo previous;
        private long start, last;
        internal Segmenter(string device, Action<Activity> save) { this.device = device; this.save = save; }

        private void Close(long end)
        {
            if (previous == null || end <= start) return;
            save(new Activity { id = Guid.NewGuid().ToString("N"), device_id = device, platform = "windows",
                app = previous.App, title = previous.Title, project = previous.Project, start_ms = start, end_ms = end });
        }

        internal void Sample(long now, WindowInfo current)
        {
            bool continuous = now >= last && now - last <= 12000;
            bool same = previous != null && current != null && previous.App == current.App && previous.Title == current.Title;
            if (!continuous || !same || now - start >= 60000)
            {
                Close(continuous ? now : last);
                start = now;
            }
            previous = current;
            last = now;
        }
    }
}
