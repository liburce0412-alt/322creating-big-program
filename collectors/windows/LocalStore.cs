using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

namespace CampusActivity
{
    internal sealed class Account
    {
        public string Server { get; set; }
        public string Username { get; set; }
        public int UserId { get; set; }
        public bool IsAdmin { get; set; }
        public string ProtectedToken { get; set; }
        public bool ResumeRecording { get; set; }
        public string DetailedApps { get; set; }
        internal bool HasSession { get { return !string.IsNullOrEmpty(ProtectedToken); } }
        internal string Token()
        {
            if (!HasSession) return null;
            return Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(ProtectedToken), null,
                DataProtectionScope.CurrentUser));
        }
        internal void SetToken(string value)
        {
            if (string.IsNullOrWhiteSpace(value)) throw new ApiError(502, "服务器未返回登录凭证");
            ProtectedToken = Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(value), null,
                DataProtectionScope.CurrentUser));
        }
    }

    internal sealed class LocalStore
    {
        internal static JavaScriptSerializer Json { get { return new JavaScriptSerializer(); } }
        internal readonly string DeviceId;
        private readonly string root;
        internal string WebProfile { get { return Path.Combine(root, "client-webview"); } }
        internal string LastServer
        {
            get
            {
                string path = Path.Combine(root, "last-server.txt");
                return File.Exists(path) ? File.ReadAllText(path).Trim() : "";
            }
            set { AtomicText(Path.Combine(root, "last-server.txt"), value); }
        }
        internal LocalStore(string root)
        {
            this.root = root;
            Directory.CreateDirectory(root);
            string path = Path.Combine(root, "device-id.txt");
            if (!File.Exists(path)) AtomicText(path, Guid.NewGuid().ToString("N"));
            DeviceId = File.ReadAllText(path).Trim();
        }
        private static void AtomicText(string path, string contents)
        {
            string temp = path + ".pending";
            File.WriteAllText(temp, contents, new UTF8Encoding(false));
            if (File.Exists(path)) File.Replace(temp, path, null);
            else File.Move(temp, path);
        }
        internal Account Load()
        {
            string path = Path.Combine(root, "account.json");
            if (!File.Exists(path)) return null;
            var account = Json.Deserialize<Account>(File.ReadAllText(path));
            // A profile copied to another Windows user cannot decrypt the old DPAPI key.
            if (account != null && account.HasSession)
            {
                try { account.Token(); }
                catch (CryptographicException) { account.ProtectedToken = null; }
                catch (FormatException) { account.ProtectedToken = null; }
            }
            return account;
        }
        internal void Save(Account account) { AtomicText(Path.Combine(root, "account.json"), Json.Serialize(account)); }
        internal void ClearAccount()
        {
            File.Delete(Path.Combine(root, "account.json.pending"));
            File.Delete(Path.Combine(root, "account.json"));
        }
        private string QueueDir(Account account)
        {
            using (var sha = SHA256.Create())
            {
                string identity = account.Server + "\n" + account.UserId;
                string folder = BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(identity))).Replace("-", "");
                string path = Path.Combine(root, "queue", folder);
                Directory.CreateDirectory(path);
                return path;
            }
        }
        internal void Enqueue(Account account, Activity entry)
        {
            AtomicText(Path.Combine(QueueDir(account), entry.id + ".json"), Json.Serialize(entry));
        }
        internal List<string> Batch(Account account)
        {
            return Directory.EnumerateFiles(QueueDir(account), "*.json").Take(50).ToList();
        }
    }
}
