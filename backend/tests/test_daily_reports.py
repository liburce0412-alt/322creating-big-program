"""Offline regression coverage for the opt-in daily worker and its HTTP controls."""
import json
import sys
import tempfile
import threading
import unittest
import multiprocessing
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flask import Flask
import auth
import daily_reports as daily
import models
from activity import midnight
from routes.activity_routes import activity_bp
from routes.time_routes import time_bp

DAY = date(2026, 11, 3)
TOMORROW = DAY + timedelta(days=1)


def run_until_interrupted(database, started):
    """A separate worker process that can be terminated while its offline provider is busy."""
    def wait_for_termination(*args):
        started.set()
        threading.Event().wait(45)
        return "未及时终止的测试进程"

    with (patch.object(models, "DATABASE", database),
          patch.object(daily.ai, "DEEPSEEK_API_KEY", "offline-worker-fixture"),
          patch.object(daily.ai, "_completion", side_effect=wait_for_termination)):
        daily.process_due(TOMORROW)


class DailyReportsTest(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(models, "DATABASE", str(Path(self.temp) / "test.sqlite")))
        self.enterContext(patch.object(auth, "SECRET_KEY", "daily-unit-test-session-signing-only"))
        self.enterContext(patch.object(daily.ai, "DEEPSEEK_API_KEY", "offline-deepseek-fixture"))
        self.enterContext(patch.object(daily.ai, "GEMINI_API_KEY", "offline-gemini-fixture"))
        self.day_clock = self.enterContext(patch.object(daily, "today", return_value=DAY))
        self.provider = self.enterContext(patch.object(daily.ai, "_completion", return_value="根据实际时间段归纳。"))
        models.init_db()
        with closing(models.get_db()) as db, db:
            db.executemany("INSERT INTO users(id, username, password_hash) VALUES (?, ?, 'test')", [(1, "one"), (2, "two")])
        app = Flask(__name__)
        app.register_blueprint(daily.daily_bp, url_prefix="/api")
        app.register_blueprint(daily.ai.ai_bp, url_prefix="/api")
        app.register_blueprint(activity_bp, url_prefix="/api")
        app.register_blueprint(time_bp, url_prefix="/api")
        self.client = app.test_client()

    def headers(self, user):
        return {"Authorization": "Bearer " + auth.generate_token(user, {1: "one", 2: "two"}[user])}

    def setting(self, enabled=True, model="deepseek", user=1):
        return self.client.put("/api/ai/daily-settings", json={"enabled": enabled, "model": model}, headers=self.headers(user))

    def event(self, name, start, end, user=1, device="desktop"):
        with closing(models.get_db()) as db, db:
            db.execute("""INSERT INTO activity_intervals(user_id,device_id,id,platform,app,title,project,start_ms,end_ms)
                          VALUES (?,?,?,'windows','editor',?,'课程',?,?)""", (user, device, name, name, start, end))

    def jobs(self, user=1):
        return self.client.get("/api/ai/daily-settings", headers=self.headers(user)).get_json()["jobs"]

    def value(self, sql):
        with closing(models.get_db()) as db:
            return db.execute(sql).fetchone()[0]

    def test_opt_in_beijing_midnight_and_actual_only(self):
        start = midnight(DAY)
        split = midnight(TOMORROW)
        self.event("历史档案", start - 86400000, start - 80000000)
        self.event("正好结束", start - 60000, start)
        self.event("跨午夜", split - 300000, split + 300000)
        self.event("同时使用", split - 180000, split, device="phone")
        self.event("别人的标题", split - 100000, split + 300000, user=2)
        self.assertEqual(daily.process_due(before=TOMORROW), 0)
        self.assertEqual(self.setting().status_code, 200)
        self.assertEqual(daily.process_due(before=DAY), 0)
        self.assertEqual(daily.process_due(before=TOMORROW), 1)
        prompt = self.provider.call_args.args[3][0]["content"]
        self.assertIn('"跨设备去重分钟": 5.0', prompt)
        self.assertIn('"多设备同时使用分钟": 3.0', prompt)
        self.assertIn('"多设备同时使用秒": 180.0', prompt)
        self.assertNotIn("历史档案", prompt)
        self.assertNotIn("别人的标题", prompt)
        self.assertEqual([j["day"] for j in self.jobs()], [DAY.isoformat()])
        self.assertEqual(self.jobs(2), [])
        self.assertEqual(daily.process_due(before=TOMORROW + timedelta(days=3)), 1)
        self.assertEqual(self.provider.call_count, 2)
        self.assertEqual(self.value("SELECT COUNT(*) FROM achievements WHERE badge_id='ai_first'"), 1)

    def test_report_context_keeps_subsecond_activity(self):
        self.assertEqual(self.setting().status_code, 200)
        start = midnight(DAY) + 9 * 3_600_000
        self.event("编辑器", start + 536, start + 883)
        self.event("终端", start + 883, start + 1165)
        self.event("编辑器文件", start + 1783, start + 2064)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        prompt = self.provider.call_args.args[3][0]["content"]
        context = json.loads(prompt.rsplit("\n", 1)[1])
        self.assertEqual((context["跨设备去重分钟"], context["跨设备去重秒"]), (0.02, 0.91))
        self.assertEqual([(row["标题"], row["起止"], row["时长秒"]) for row in context["按时间抽样的活动段"]], [
            ("编辑器", ["11-03 09:00:00.536", "11-03 09:00:00.883"], 0.347),
            ("终端", ["11-03 09:00:00.883", "11-03 09:00:01.165"], 0.282),
            ("编辑器文件", ["11-03 09:00:01.783", "11-03 09:00:02.064"], 0.281),
        ])

    def test_failure_manual_retry_and_late_arrivals_update_same_report(self):
        self.setting()
        start = midnight(DAY)
        self.event("第一段", start, start + 60000)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        report_id = self.jobs()[0]["report_id"]
        self.event("补传", start + 90000, start + 120000)
        self.provider.side_effect = daily.ai.ProviderError("供应商请求超时", 504)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        job = self.jobs()[0]
        self.assertEqual((job["state"], job["report_id"], job["error"]), ("failed", report_id, "供应商请求超时"))
        self.assertIn("根据实际时间段归纳", self.value("SELECT report_content FROM ai_reports"))
        self.assertEqual(daily.process_due(TOMORROW), 0)
        retry = "/api/ai/daily-reports/" + DAY.isoformat() + "/retry"
        self.assertEqual(self.client.post(retry, headers=self.headers(2)).status_code, 409)
        self.assertEqual(self.client.post(retry, headers=self.headers(1)).status_code, 202)
        self.assertEqual(self.client.post(retry, headers=self.headers(1)).status_code, 409)
        self.provider.side_effect = None
        self.provider.return_value = "包含补传记录的更新。"
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertEqual(self.jobs()[0]["report_id"], report_id)
        self.assertEqual(self.value("SELECT COUNT(*) FROM ai_reports"), 1)
        self.assertIn("包含补传记录的更新", self.value("SELECT report_content FROM ai_reports"))
        self.assertEqual(daily.process_due(TOMORROW), 0)

    def test_reenable_retains_old_reports_without_creating_disabled_days(self):
        self.setting()
        start = midnight(DAY)
        self.event("旧日报", start, start + 60000)
        daily.process_due(TOMORROW)
        old_id = self.jobs()[0]["report_id"]
        self.setting(False)
        self.event("关闭期间", midnight(TOMORROW), midnight(TOMORROW) + 10000)
        self.event("补传到旧日报", start + 100000, start + 110000)
        self.day_clock.return_value = TOMORROW + timedelta(days=1)
        self.setting(model="gemini")
        self.assertEqual(daily.process_due(TOMORROW + timedelta(days=2)), 1)
        self.assertEqual([(j["day"], j["report_id"]) for j in self.jobs()], [(DAY.isoformat(), old_id)])
        self.assertEqual(self.provider.call_args.args[:2], ("gemini", "offline-gemini-fixture"))

    def test_worker_releases_write_lock_and_disable_fences_inflight(self):
        self.setting()
        start = midnight(DAY)
        self.event("初始记录", start, start + 5000)
        entered, release = threading.Event(), threading.Event()

        def blocked_provider(*args):
            entered.set()
            self.assertTrue(release.wait(5))
            return "已取消的结果"

        self.provider.side_effect = blocked_provider
        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(daily.process_due, TOMORROW)
            try:
                self.assertTrue(entered.wait(5))
                self.event("同时入库", start + 90000, start + 100000)
                self.assertEqual(daily.process_due(TOMORROW), 0)
                self.assertEqual(self.setting(False).status_code, 200)
            finally:
                release.set()
            worker.result(timeout=5)
        self.assertEqual(self.value("SELECT COUNT(*) FROM ai_reports"), 0)
        self.assertEqual(self.provider.call_count, 1)
        self.assertEqual(daily.process_due(TOMORROW), 0)

    def test_interrupted_worker_fenced_and_second_crash_requires_manual_retry(self):
        self.setting()
        day = DAY.isoformat()
        first = daily._claim(1, day, 1, 1000)
        self.assertIsNone(daily._claim(1, day, 1, 1001))
        second = daily._claim(1, day, 1, 1000 + daily.LEASE_SECONDS)
        self.assertNotEqual(first[1], second[1])
        self.assertFalse(daily._finish(1, day, first[1], first[0], 1, content="过期的结果"))
        self.assertIsNone(daily._claim(1, day, 1, 1000 + 2 * daily.LEASE_SECONDS))
        self.assertEqual(self.jobs()[0]["state"], "failed")
        self.assertFalse(daily._finish(1, day, second[1], second[0], 1, content="过期的结果"))
        self.assertEqual(self.value("SELECT COUNT(*) FROM ai_reports"), 0)

    def test_second_process_recovers_after_interruption_without_a_duplicate_report(self):
        self.setting()
        start = midnight(DAY)
        self.event("等待分析", start, start + 6000)
        context = multiprocessing.get_context("spawn")
        started = context.Event()
        worker = context.Process(target=run_until_interrupted, args=(models.DATABASE, started))
        worker.start()
        try:
            self.assertTrue(started.wait(12), "独立工作进程未取得租约")
            self.assertEqual(daily.process_due(TOMORROW), 0)
            self.event("进程在途时补传", start + 8000, start + 12000)
        finally:
            worker.terminate()
            worker.join(10)
            self.assertFalse(worker.is_alive())
        self.assertEqual(self.value("SELECT COUNT(*) FROM ai_reports"), 0)
        with closing(models.get_db()) as db, db:
            db.execute("UPDATE daily_report_jobs SET lease_until = 0")
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertEqual(daily.process_due(TOMORROW), 0)
        self.assertEqual(self.value("SELECT COUNT(*) FROM ai_reports"), 1)
        self.assertIn("进程在途时补传", self.provider.call_args.args[3][0]["content"])

    def test_manual_only_midnight_edit_move_and_empty_day_archive(self):
        self.setting()
        split = midnight(TOMORROW)
        args = dict(category="纸笔练习", description="第一次做题", project="线代",
                    start_ms=split - 30 * 60000, end_ms=split + 15 * 60000)
        auth = self.headers(1)
        with patch("time.time_ns", return_value=(split + 86400000)*1000000):
            add = self.client.post("/api/time-records", json=args, headers=auth)
            self.assertEqual(add.status_code, 201, add.get_data(as_text=True))
            path = "/api/time-records/" + str(add.get_json()["id"])
            self.assertEqual(daily.process_due(TOMORROW), 1)
            first_id = self.jobs()[0]["report_id"]
            text = self.provider.call_args.args[3][0]["content"]
            self.assertIn('"手工时段去重秒": 1800.0', text)
            self.assertIn('"自动去重秒": 0.0', text)
            self.assertIn("第一次做题", text)
            args.update(description="第二次做题", project="矩阵")
            self.assertEqual(self.client.put(path, json=args, headers=auth).status_code, 200)
            self.assertEqual(daily.process_due(TOMORROW), 1)
            self.assertEqual(self.jobs()[0]["report_id"], first_id)
            updated = self.provider.call_args.args[3][0]["content"]
            self.assertNotIn("第一次做题", updated)
            self.assertIn("第二次做题", updated)
            self.assertIn("矩阵", updated)
            self.client.put(path, json=args, headers=auth)
            self.assertEqual(daily.process_due(TOMORROW), 0)
            args.update(start_ms=split)
            self.client.put(path, json=args, headers=auth)
            self.assertEqual(daily.process_due(TOMORROW + timedelta(days=1)), 1)
            self.assertEqual([job["day"] for job in self.jobs()], [TOMORROW.isoformat()])
            self.assertIn('"手工时段去重秒": 900.0', self.provider.call_args.args[3][0]["content"])
            self.assertEqual(self.client.get(f"/api/ai/reports/{first_id}", headers=auth).status_code, 404)
            self.client.delete(path, headers=auth)
            self.assertEqual(daily.process_due(TOMORROW + timedelta(days=1)), 0)
            self.assertEqual(self.provider.call_count, 3)
            self.assertEqual(self.jobs(), [])
            self.assertEqual(self.client.get("/api/ai/reports", headers=auth).get_json()["reports"], [])
            self.assertEqual(self.value("SELECT count(*) FROM ai_reports"), 2)

    def test_correction_reset_rule_and_removing_manual_overlap_update_same_report(self):
        self.setting()
        start, auth = midnight(DAY), self.headers(1)
        self.event("草稿文件", start, start + 120000)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        report_id = self.jobs()[0]["report_id"]
        rule = dict(platform="windows", app="editor", contains="草稿", project="理论课")
        self.client.post("/api/activity/rules", json=rule, headers=auth)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertIn("理论课", self.provider.call_args.args[3][0]["content"])
        edit = dict(device_id="desktop", event_ids=["草稿文件"], title="写论文", project="实践")
        self.client.post("/api/activity/corrections", json=edit, headers=auth)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        prompt = self.provider.call_args.args[3][0]["content"]
        self.assertIn("写论文", prompt)
        self.assertNotIn("草稿文件", prompt)
        self.assertIn("实践", prompt)
        self.client.post("/api/activity/corrections", json=edit, headers=auth)
        self.client.post("/api/activity/rules", json={**rule, "project": "复习课"}, headers=auth)
        self.assertEqual(daily.process_due(TOMORROW), 0)
        self.client.post("/api/activity/corrections", json={**edit, "reset": True}, headers=auth)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertIn("复习课", self.provider.call_args.args[3][0]["content"])
        with patch("time.time_ns", return_value=(start + 360000)*1000000):
            added = self.client.post("/api/time-records", json={
                "category": "做笔记", "start_ms": start + 60000, "end_ms": start + 180000,
            }, headers=auth)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        prompt = self.provider.call_args.args[3][0]["content"]
        self.assertIn('"自动与手工重叠秒": 60.0', prompt)
        self.assertIn('"跨设备去重秒": 180.0', prompt)
        self.client.delete("/api/time-records/" + str(added.get_json()["id"]), headers=auth)
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertNotIn("做笔记", self.provider.call_args.args[3][0]["content"])
        self.assertEqual(self.jobs()[0]["report_id"], report_id)
        self.assertEqual(self.value("SELECT count(*) FROM ai_reports"), 1)

    def test_legacy_only_note_uses_beijing_logging_day_without_inventing_time(self):
        self.setting()
        with closing(models.get_db()) as db, db:
            db.execute("""INSERT INTO time_records(user_id, category, description, duration_min, created_at)
                          VALUES (1, '读书', '只记时长', 50, '2026-11-02 17:00:00')""")
        self.assertEqual(daily.process_due(TOMORROW), 1)
        context = json.loads(self.provider.call_args.args[3][0]["content"].rsplit("\n", 1)[1])
        self.assertEqual(context["跨设备去重秒"], 0)
        self.assertEqual(context["按时间抽样的活动段"], [])
        self.assertEqual(context["无起止手记（当日登记，最多三十条）"][0]["description"], "只记时长")
        self.assertEqual(daily.process_due(TOMORROW), 0)

    def test_edit_in_flight_fences_late_provider_content(self):
        self.setting()
        start = midnight(DAY)
        self.event("原始活动", start, start + 60000)

        def edit_before_return(*args):
            response = self.client.post("/api/activity/corrections", json={
                "device_id": "desktop", "event_ids": ["原始活动"], "title": "更新后", "project": "编程",
            }, headers=self.headers(1))
            self.assertEqual(response.status_code, 200)
            return "旧结果"

        self.provider.side_effect = edit_before_return
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertEqual(self.value("SELECT count(*) FROM ai_reports"), 0)
        self.provider.side_effect = None
        self.assertEqual(daily.process_due(TOMORROW), 1)
        self.assertIn("更新后", self.provider.call_args.args[3][0]["content"])
        self.assertEqual(self.value("SELECT count(*) FROM ai_reports"), 1)

    def test_settings_are_account_scoped_and_require_configured_server_key(self):
        endpoint = "/api/ai/daily-settings"
        self.assertEqual(self.client.get(endpoint).status_code, 401)
        self.assertFalse(self.client.get(endpoint, headers=self.headers(1)).get_json()["enabled"])
        with patch.object(daily.ai, "DEEPSEEK_API_KEY", ""):
            self.assertEqual(self.setting().status_code, 503)
        self.assertEqual(self.client.put(endpoint, headers=self.headers(1), json={
            "enabled": True, "model": "deepseek", "api_key": "unsaved-fixture"}).status_code, 400)
        self.assertEqual(self.setting(model="gemini").status_code, 200)
        self.assertFalse(self.client.get(endpoint, headers=self.headers(2)).get_json()["enabled"])
        self.assertEqual(self.provider.call_count, 0)


if __name__ == "__main__":
    unittest.main()
