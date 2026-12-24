using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace CampusActivity
{
    internal sealed class ApiError : Exception
    {
        internal readonly int Status;
        internal ApiError(int status, string message) : base(message) { Status = status; }
    }

    internal static class Service
    {
        // Match the original path before Uri canonicalizes dot segments or escaped characters.
        private static readonly Regex ServerUrl = new Regex(
            @"\A(?i:https?)://[^/?#\\@\s]+(?<prefix>/pearl)?(?:/api)?/?\z");
        private static readonly Regex ApiRoute = new Regex(
            @"\A/(activity|ai|user|time-records|pomodoro|search|admin)(/[A-Za-z0-9_-]+)*\z");

        internal static string ServerAddress(string input)
        {
            Uri uri;
            string address = (input ?? "").Trim().Replace('：', ':').Replace('。', '.').Replace('．', '.');
            var match = ServerUrl.Match(address);
            if (!match.Success || !Uri.TryCreate(address, UriKind.Absolute, out uri) || uri.UserInfo.Length != 0)
                throw new ApiError(400, "请输入完整的 CampusAI 服务地址");
            if (uri.Scheme == "http" && !IsLocal(uri)) throw new ApiError(400, "公网服务器请使用 HTTPS");
            return uri.GetLeftPart(UriPartial.Authority) + match.Groups["prefix"].Value;
        }

        private static bool IsLocal(Uri uri)
        {
            if (uri.IsLoopback || uri.Host.EndsWith(".local", StringComparison.OrdinalIgnoreCase)) return true;
            IPAddress ip;
            if (!IPAddress.TryParse(uri.Host, out ip)) return false;
            var bytes = ip.GetAddressBytes();
            if (bytes.Length == 16) return ip.IsIPv6LinkLocal || (bytes[0] & 0xfe) == 0xfc;
            return bytes[0] == 10 || (bytes[0] == 192 && bytes[1] == 168) ||
                (bytes[0] == 172 && bytes[1] >= 16 && bytes[1] <= 31);
        }

        internal static string ApiPath(string path)
        {
            if (string.IsNullOrEmpty(path) || path.Length > 6000 || path.IndexOf('#') >= 0 || path.Any(char.IsControl))
                throw new ApiError(400, "接口地址无效");
            int separator = path.IndexOf('?');
            string route = separator < 0 ? path : path.Substring(0, separator);
            if (!ApiRoute.IsMatch(route)) throw new ApiError(400, "接口地址无效");
            return "/api" + path;
        }

        internal static HttpMethod ApiMethod(string method)
        {
            switch (method)
            {
                case "GET": return HttpMethod.Get;
                case "POST": return HttpMethod.Post;
                case "PUT": return HttpMethod.Put;
                case "DELETE": return HttpMethod.Delete;
                default: throw new ApiError(405, "请求方式无效");
            }
        }

        internal static Task<HttpResponseMessage> Post(HttpClient http, string url, string token, object data)
        {
            return Send(http, HttpMethod.Post, url, token, data);
        }

        internal static async Task<HttpResponseMessage> Send(HttpClient http, HttpMethod method, string url, string token, object data,
            CancellationToken cancellation = default(CancellationToken))
        {
            using (var req = new HttpRequestMessage(method, url))
            {
                if (token != null) req.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
                if (data != null && method != HttpMethod.Get)
                    req.Content = new StringContent(LocalStore.Json.Serialize(data), Encoding.UTF8, "application/json");
                return await http.SendAsync(req, cancellation).ConfigureAwait(false);
            }
        }

        // Local sign-out has already completed. Do not retain a credential to replay a failed logout.
        internal static async Task Revoke(HttpClient http, Account owner)
        {
            if (owner == null || !owner.HasSession) return;
            try
            {
                using (var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(3)))
                using (await Send(http, HttpMethod.Post, owner.Server + "/api/logout", owner.Token(), null, timeout.Token)
                    .ConfigureAwait(false)) { }
            }
            catch (OperationCanceledException) { }
            catch (HttpRequestException) { }
        }

        internal static async Task<object> Response(HttpResponseMessage response)
        {
            string body = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
            if (response.IsSuccessStatusCode)
                return string.IsNullOrWhiteSpace(body) ? null : LocalStore.Json.DeserializeObject(body);

            string message = "服务请求失败（HTTP " + (int)response.StatusCode + "）";
            try
            {
                var payload = LocalStore.Json.Deserialize<Dictionary<string, object>>(body);
                object error;
                if (payload != null && payload.TryGetValue("error", out error) && error is string)
                    message = (string)error;
            }
            catch (ArgumentException) { }
            catch (InvalidOperationException) { }
            throw new ApiError((int)response.StatusCode, message);
        }

        internal static async Task<int> Upload(HttpClient http, LocalStore store, Account owner)
        {
            var batch = store.Batch(owner);
            if (batch.Count == 0) return 0;
            var entries = batch.Select(file => LocalStore.Json.Deserialize<Activity>(File.ReadAllText(file))).ToList();
            using (var response = await Post(http, owner.Server + "/api/activity/events", owner.Token(), new { events = entries }).ConfigureAwait(false))
            {
                if (response.StatusCode == HttpStatusCode.Unauthorized) throw new ApiError(401, "登录已过期");
                response.EnsureSuccessStatusCode();
                var ack = LocalStore.Json.Deserialize<Dictionary<string, int>>(await response.Content.ReadAsStringAsync().ConfigureAwait(false));
                if (ack["accepted"] < 0 || ack["duplicates"] < 0 || ack["accepted"] != batch.Count - ack["duplicates"])
                    throw new InvalidDataException("服务器确认的条数不符");
                foreach (string file in batch) File.Delete(file);
                return batch.Count;
            }
        }
    }
}
