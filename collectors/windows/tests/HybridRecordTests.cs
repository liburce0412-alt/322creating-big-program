using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Web.WebView2.WinForms;

namespace CampusActivity
{
    internal static partial class ClientTests
    {
        private static async Task ClickEntry(WebView2 view, string selector, string text = "")
        {
            string query = "Array.from(document.querySelectorAll(" + LocalStore.Json.Serialize(selector) +
                ")).find(item => !item.disabled && item.getClientRects().length && item.textContent.includes(" +
                LocalStore.Json.Serialize(text) + "))";
            await Rendered(view, query, "action " + selector + " " + text);
            await view.ExecuteScriptAsync(query + ".click()");
        }

        private static async Task FillEntry(WebView2 view, object fields)
        {
            await Rendered(view, "document.querySelector('.entry-form')", "open editor");
            string result = await view.ExecuteScriptAsync(@"(() => {
                const form = document.querySelector('.entry-form');
                const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
                const values = Object.entries(" + LocalStore.Json.Serialize(fields) + @");
                for (const [key, value] of values) {
                    const input = form.elements.namedItem(key);
                    set.call(input, value);
                    input.dispatchEvent(new Event('input', {bubbles: true}));
                    input.dispatchEvent(new Event('change', {bubbles: true}));
                }
                return values.every(([key, value]) => form.elements.namedItem(key).value === value);
            })()");
            Check(result == "true", "editor fields reflected by the WebView");
        }

        private static async Task CheckTimeInput(WebView2 view)
        {
            const string field = "document.querySelector('.entry-form input[name=start_time]')";
            view.FindForm().Activate();
            view.Focus();
            await Rendered(view, "document.hasFocus()", "editor focus");
            await view.ExecuteScriptAsync(field + ".focus()");
            await PressKey(view, "ArrowUp", 38);
            await Rendered(view, field + ".value !== '09:00'", "time field increment");
            await PressKey(view, "ArrowDown", 40);
            await Rendered(view, field + ".value === '09:00'", "time field decrement");
            var picker = await view.CoreWebView2.CallDevToolsProtocolMethodAsync("Runtime.evaluate",
                LocalStore.Json.Serialize(new { expression = field + ".showPicker()", userGesture = true }));
            Check(!picker.Contains("exceptionDetails"), "native time picker opened");
            await Task.Delay(250);
            await PressKey(view, "Escape", 27);
            await Rendered(view, field + "?.value === '09:00'", "picker Escape kept the editor open");
        }

        private static async Task SelectRecord(WebView2 view, string label)
        {
            await ClickEntry(view, ".journal-row", label);
            await Rendered(view, "document.querySelector('.side-panel')?.textContent.includes(" +
                LocalStore.Json.Serialize(label) + ")", "selected record " + label);
        }

        private static async Task CheckDay(WebView2 view, string day, int manual, int overlap, bool corrected)
        {
            var summary = Data(await Bridge(view, "request", new { method = "GET", path = "/activity/day?date=" + day }));
            const long minute = 60000L;
            int total = 144 + manual - overlap;
            await Rendered(view, "document.querySelector('.totals .main-total strong')?.textContent === " +
                "activityCalendar.duration(" + total * minute + ")", "visible net duration");
            Check(Convert.ToInt64(summary["auto_ms"]) == 144 * minute &&
                Convert.ToInt64(summary["overlap_ms"]) == 9 * minute &&
                Convert.ToInt64(summary["manual_ms"]) == manual * minute &&
                Convert.ToInt64(summary["manual_overlap_ms"]) == overlap * minute &&
                Convert.ToInt64(summary["total_ms"]) == total * minute, "deduplicated day totals");
            var rows = ((IEnumerable)summary["timeline"]).Cast<Dictionary<string, object>>().ToList();
            Check(rows.Count == (manual == 0 ? 6 : 7), "manual and automatic event count");
            var slides = rows.Single(item => (string)item["app"] == "PowerPoint");
            var start = DateTimeOffset.ParseExact(day + " 10:22 +08:00", "yyyy-MM-dd HH:mm zzz",
                CultureInfo.InvariantCulture).ToUnixTimeMilliseconds();
            Check((bool)slides["corrected"] == corrected &&
                (string)slides["title"] == (corrected ? "答辩演练" : "期末答辩.pptx") &&
                (string)slides["project"] == (corrected ? "项目答辩" : "软件工程") &&
                Convert.ToInt64(slides["start_ms"]) == start && Convert.ToInt64(slides["end_ms"]) == start + 35 * minute,
                "automatic title and project changed without changing recorded time");
        }

        private static async Task CaptureTimeline(WebView2 view, string directory, string name)
        {
            await Rendered(view, "!document.querySelector('.pearl-shell .notice')", "saved notification dismissed");
            var window = view.FindForm();
            var original = window.ClientSize;
            int height = Convert.ToInt32(await view.ExecuteScriptAsync("document.documentElement.scrollHeight"));
            try
            {
                window.ClientSize = new System.Drawing.Size(original.Width, Math.Min(height, 1440));
                await Capture(view, directory, name);
            }
            finally { window.ClientSize = original; }
        }

        private static async Task VerifyArchive(WebView2 view, string day)
        {
            view.CoreWebView2.Navigate("https://" + ClientWindow.Host + "/records.html");
            await Page(view, "/records.html");
            await ClickEntry(view, ".archive-row", "小组讨论纪要");
            await Rendered(view, "document.querySelector('.entry-form input[name=start_time]')?.value === '09:05' && " +
                "document.querySelector('.entry-form input[name=end_time]')?.value === '09:35'", "shared editor in manual records");
            await ClickEntry(view, ".entry-form button", "取消");
            view.CoreWebView2.Navigate("https://" + ClientWindow.Host + "/activity.html?date=" + day);
            await Page(view, "/activity.html");
            await SelectRecord(view, "小组讨论纪要");
        }

        private static async Task CheckTimelineLayout(WebView2 view)
        {
            const string ticks = "Array.from(document.querySelectorAll('.tracks figcaption span'), el => el.textContent).join(',')";
            const string focused = "'08:00,09:00,10:00,11:00,12:00'";
            await Rendered(view, ticks + " === " + focused, "focused time scale");
            await ClickEntry(view, ".track-switch", "全天");
            await Rendered(view, ticks + " === '00:00,06:00,12:00,18:00,24:00'", "full-day scale");
            await ClickEntry(view, ".track-switch", "聚焦");
            await Rendered(view, ticks + " === " + focused, "restore focused scale");
            var window = view.FindForm();
            var original = window.ClientSize;
            try
            {
                foreach (int width in new[] { 930, 650, 520 })
                {
                    window.ClientSize = new System.Drawing.Size(width, 800);
                    await Rendered(view, "Math.abs(innerWidth * devicePixelRatio - " + width + ") < 3 && " +
                        "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1 && " +
                        "document.querySelector('.add-manual')?.getBoundingClientRect().right <= innerWidth && " +
                        "document.querySelector('.track-switch')?.getBoundingClientRect().left >= 0", "timeline width " + width);
                }
            }
            finally { window.ClientSize = original; }
            await Rendered(view, "document.querySelector('.side-panel')", "restore desktop layout");
            Console.WriteLine("PASS focused and full-day scales, 930/650/520 pixel Windows layouts");
        }

        private static async Task VerifyMixedWeek(WebView2 view, string day, string captures)
        {
            var date = DateTime.ParseExact(day, "yyyy-MM-dd", CultureInfo.InvariantCulture);
            int precedingDays = ((int)date.DayOfWeek + 6) % 7;
            int minutes = 155 + PreviousCodingMinutes.Take(precedingDays).Sum(n => n + DailyReadingMinutes);
            await ClickEntry(view, ".view-switch button", "周报");
            await Rendered(view, "document.querySelector('.project-week-bar[aria-pressed=true] .project-week-value')?.textContent === '155' && " +
                "document.querySelector('.project-week-records')?.textContent.includes('手工讨论') && " +
                "document.querySelector('.project-week-total .project-week-number')?.textContent === " +
                "activityCalendar.duration(" + minutes * 60000L + ")", "weekly total and selected mixed day");
            var week = Data(await Bridge(view, "request", new { method = "GET", path = "/activity/week?date=" + day }));
            Check(Convert.ToInt64(week["total_ms"]) == minutes * 60000L, "weekly net duration matches daily totals");
            if (captures != null) await Capture(view, captures, "windows-mixed-week.png");
            Console.WriteLine("PASS mixed day 155 minutes and current week " + minutes + " minutes");
            await ClickEntry(view, ".project-week-day-link");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 7", "return from mixed week");
        }

        private static async Task VerifyMixedRecords(WebView2 view, string day, string captures)
        {
            await CheckTimelineLayout(view);
            await CheckDay(view, day, 0, 0, false);
            await ClickEntry(view, ".inline-gap", "09:04");
            await Rendered(view, "document.querySelector('.entry-form input[name=start_time]')?.value === '09:04' && " +
                "document.querySelector('.entry-form input[name=end_time]')?.value === '09:15'", "unrecorded interval preset");
            await ClickEntry(view, ".entry-form button", "取消");
            await ClickEntry(view, "button[aria-label=补记活动]");
            await FillEntry(view, new { category = "学习", description = "手工讨论", project = "软件工程",
                start_date = day, end_date = day, start_time = "09:00", end_time = "09:30" });
            await CheckTimeInput(view);
            // Overlap with the editor from 09:00–09:04 and the browser from 09:15–09:30.
            await Rendered(view, "document.querySelector('.range-summary')?.textContent.includes('19 分钟')", "overlap preview");
            await ClickEntry(view, ".entry-form button", "保存补记");
            await SelectRecord(view, "手工讨论");
            await CheckDay(view, day, 30, 19, false);
            if (captures != null) await CaptureTimeline(view, captures, "windows-mixed.png");
            await VerifyMixedWeek(view, day, captures);
            const string appFilter = ".journal-filter select[aria-label=按应用筛选]";
            await Choose(view, appFilter, ":manual:");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 1 && " +
                "document.querySelector('.journal-row.manual')?.textContent.includes('手工讨论')", "manual-only filter");
            await Choose(view, appFilter, "");

            await SelectRecord(view, "期末答辩.pptx");
            await ClickEntry(view, ".side-panel button", "修正记录");
            await FillEntry(view, new { title = "答辩演练", project = "项目答辩" });
            await ClickEntry(view, ".entry-form button", "保存修正");
            await SelectRecord(view, "答辩演练");
            await CheckDay(view, day, 30, 19, true);
            if (captures != null) await CaptureTimeline(view, captures, "windows-correction.png");
            await ClickEntry(view, ".side-panel button", "撤销修正");
            await SelectRecord(view, "期末答辩.pptx");
            await CheckDay(view, day, 30, 19, false);

            await SelectRecord(view, "手工讨论");
            await ClickEntry(view, ".side-panel button", "编辑补记");
            await FillEntry(view, new { description = "小组讨论纪要", start_time = "09:05", end_time = "09:35" });
            await ClickEntry(view, ".entry-form button", "保存补记");
            await SelectRecord(view, "小组讨论纪要");
            await CheckDay(view, day, 30, 20, false);
            await VerifyArchive(view, day);
            await ClickEntry(view, ".side-panel button", "编辑补记");
            await ClickEntry(view, ".entry-form button", "删除补记");
            await ClickEntry(view, ".entry-form button", "确认删除");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 6 && " +
                "!document.querySelector('.journal-row.manual')", "remove only the manual entry");
            await CheckDay(view, day, 0, 0, false);
            Console.WriteLine("PASS gap preset, shared manual editor, time picker, correction/undo and totals 144 -> 155 -> 154 -> 144 minutes");
        }

        private static async Task RevokeProjectRule(WebView2 view, string name, int remaining)
        {
            await ClickEntry(view, ".rule-toggle", "归类规则");
            string row = "[...document.querySelectorAll('.project-rule')].find(el => el.querySelector('h3').textContent.includes(" +
                LocalStore.Json.Serialize(name) + "))";
            await Rendered(view, row, "rule for " + name);
            await view.ExecuteScriptAsync("[..." + row + ".querySelectorAll('button')].find(b => b.textContent === '撤回规则').click()");
            await ClickEntry(view, ".revoke-rule button", "确认撤回");
            await Rendered(view, "document.querySelectorAll('.project-rule').length === " + remaining, "removed " + name);
            await ClickEntry(view, ".rule-toggle", "返回分布");
        }

        private static async Task VerifyProjectRules(WebView2 view, string day, string captures)
        {
            string prior = DateTime.ParseExact(day, "yyyy-MM-dd", CultureInfo.InvariantCulture).AddDays(-7).ToString("yyyy-MM-dd");
            view.CoreWebView2.Navigate("https://" + ClientWindow.Host + "/activity.html?date=" + prior);
            await Page(view, "/activity.html");
            await Rendered(view, "document.querySelectorAll('.journal-row').length === 2 && " +
                "document.querySelector('.main-total strong').textContent === '37 分钟' && " +
                "!/系统桌面|前台应用未识别/.test(document.querySelector('.journal').textContent)", "hidden Android transitions");
            await ClickEntry(view, ".view-switch button", "项目");
            const string combined = "document.querySelectorAll('.portion').length === 1 && " +
                "document.querySelector('.portion').textContent.includes('37 分钟') && ";
            await Rendered(view, combined + "document.querySelector('.portion strong').textContent === '课程学习'", "usage by purpose");
            await ClickEntry(view, ".pending-row", "学习通");
            await Rendered(view, "document.querySelector('.assignment-scope [aria-pressed=true]').textContent === '应用默认'", "application default");
            await FillEntry(view, new { project = "通识课程" });
            await ClickEntry(view, ".assignment button", "保存规则");
            const string assigned = combined + "document.querySelector('.portion strong').textContent === '通识课程'";
            await Rendered(view, assigned, "apply default to both activities");
            await ClickEntry(view, ".rule-toggle", "归类规则");
            await ClickEntry(view, ".project-rule button", "新增标题规则");
            await ClickEntry(view, ".assignment .project-options button", "算法复杂度");
            await FillEntry(view, new { project = "算法课" });
            await ClickEntry(view, ".assignment button", "保存规则");
            await Rendered(view, "document.querySelectorAll('.project-rule').length === 2", "saved title rule");
            await ClickEntry(view, ".rule-toggle", "返回分布");
            await Rendered(view, "document.querySelectorAll('.portion').length === 2 && " +
                "document.querySelectorAll('.portion')[0].textContent.includes('算法课20 分钟') && " +
                "document.querySelectorAll('.portion')[1].textContent.includes('通识课程17 分钟')", "title takes priority over default");
            if (captures != null) await Capture(view, captures, "windows-projects.png");
            await RevokeProjectRule(view, "算法课", 1);
            await Rendered(view, assigned, "title withdrawal restores application default");
            await RevokeProjectRule(view, "通识课程", 0);
            await Rendered(view, combined + "document.querySelector('.pending-row')?.textContent.includes('学习通')", "return to unassigned");
            Console.WriteLine("PASS Android system rows hidden, purpose grouping and application/title rules 37 -> 20+17 -> 37 -> unassigned");
        }
    }
}
