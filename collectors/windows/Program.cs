using System;
using System.IO;
using System.Threading;
using System.Windows.Forms;

// The standalone framework compiler otherwise applies legacy TLS defaults to this executable.
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.7.2")]

namespace CampusActivity
{
    internal static class Program
    {
        [STAThread]
        private static int Main()
        {
            System.Net.ServicePointManager.SecurityProtocol = System.Net.SecurityProtocolType.SystemDefault;
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            bool first;
            using (var mutex = new Mutex(true, @"Local\CampusActivityTray", out first))
            {
                if (!first) { MessageBox.Show("记录器已在系统托盘运行。", "校园达人"); return 0; }
                var folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CampusActivity");
                using (var app = new ApplicationContext())
                using (var recorder = new Tray(new LocalStore(folder)))
                {
                    recorder.FormClosed += (sender, args) => app.ExitThread();
                    recorder.StartClient();
                    Application.Run(app);
                }
            }
            return 0;
        }

    }
}
