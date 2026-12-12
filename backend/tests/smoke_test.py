"""Offline API smoke tests. Run with python backend/tests/smoke_test.py."""

from contextlib import ExitStack, closing
from datetime import timedelta
import json
import hashlib
import time
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def provider_response(payload, status=200):
    response = requests.Response()
    response.status_code = status
    response.url = "https://provider.invalid/"
    response.encoding = "utf-8"
    response._content = json.dumps(payload).encode("utf-8")
    return response


class CampusApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        resources = ExitStack()
        cls.addClassCleanup(resources.close)
        resources.enter_context(patch.dict(os.environ, {
            "CAMPUS_SECRET": "test-only-signing-secret-at-least-32-bytes",
            "DEEPSEEK_API_KEY": "",
            "GEMINI_API_KEY": "",
        }))
        resources.enter_context(patch.object(
            requests.Session, "request", side_effect=AssertionError("Unexpected network request")
        ))

        # app initializes SQLite on import, and models reads DATABASE from config.
        cls.database = Path(resources.enter_context(tempfile.TemporaryDirectory())) / "test.db"
        import config
        resources.enter_context(patch.object(config, "DATABASE", cls.database))
        import models
        resources.enter_context(patch.object(models, "DATABASE", cls.database))
        from app import app
        cls.app = app
        resources.enter_context(patch.dict(app.config, {"TESTING": True}))

    def setUp(self):
        self.client = self.app.test_client()
        self.headers = {}
        self.credentials = {"username": "test_" + uuid4().hex[:12], "password": "test-password"}
        registered = self.api("POST", "/register", data=self.credentials, status=201)
        self.user_id = registered["user"]["id"]
        self.headers = {"Authorization": "Bearer " + registered["token"]}

    def api(self, method, path, *, data=None, status=200, headers=None):
        response = self.client.open(
            "/api" + path, method=method, json=data,
            headers=self.headers if headers is None else headers,
        )
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        return response.get_json()

    def assert_no_ai_writes(self):
        with closing(sqlite3.connect(self.database)) as db:
            for table in ("ai_reports", "chat_history", "achievements"):
                count = db.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (self.user_id,)
                ).fetchone()[0]
                self.assertEqual(count, 0, table)

    def test_native_session_renewal_revocation_and_expiry(self):
        import auth
        creds = {**self.credentials, "client_session": True}
        tokens = [self.api("POST", "/login", data=creds)["token"] for _ in range(2)]
        first, second = ({"Authorization": "Bearer " + token} for token in tokens)
        self.assertNotEqual(*tokens)
        with closing(sqlite3.connect(self.database)) as db, db:
            self.assertEqual(db.execute("SELECT count(*) FROM client_sessions WHERE token_hash IN (?,?)",
                                        tokens).fetchone()[0], 0)
            db.execute("UPDATE client_sessions SET expires_at=? WHERE token_hash=?",
                       (int(time.time()) + 120, auth.session_digest(tokens[0])))
        self.api("GET", "/user/profile", headers=first)
        with closing(sqlite3.connect(self.database)) as db:
            expiry = db.execute("SELECT expires_at FROM client_sessions WHERE token_hash=?",
                                (auth.session_digest(tokens[0]),)).fetchone()[0]
            self.assertGreater(expiry, time.time() + 29 * 86400)
        self.api("POST", "/logout", headers=first)
        self.api("GET", "/user/profile", headers=first, status=401)
        self.api("GET", "/user/profile", headers=second)
        with patch("auth.time.time", return_value=time.time() + 31 * 86400):
            self.api("GET", "/user/profile", headers=second, status=401)

    def test_legacy_password_migration_and_account_deletion(self):
        old_hash = hashlib.sha256(self.credentials["password"].encode()).hexdigest()
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (old_hash, self.user_id))
        self.api("POST", "/login", data={**self.credentials, "password": "incorrect"}, status=401)
        self.api("POST", "/login", data=[1], status=400)
        self.api("POST", "/register", data={"username": 8, "password": True}, status=400)
        login = self.api("POST", "/login", data={**self.credentials, "client_session": True})
        self.api("POST", "/login", data=self.credentials)
        with closing(sqlite3.connect(self.database)) as db, db:
            password = db.execute("SELECT password_hash FROM users WHERE id=?", (self.user_id,)).fetchone()[0]
            self.assertTrue(password.startswith("scrypt:"))
            db.execute("DELETE FROM users WHERE id=?", (self.user_id,))
        self.api("GET", "/user/profile", status=401)
        self.api("GET", "/user/profile", headers={"Authorization": "Bearer " + login["token"]}, status=401)

    def test_account_time_and_achievements(self):
        self.assertEqual(self.api("GET", "/health")["status"], "ok")
        login = self.api("POST", "/login", data=self.credentials)
        self.headers = {"Authorization": "Bearer " + login["token"]}
        self.assertEqual(self.api("GET", "/user/profile")["username"], self.credentials["username"])

        record = {"category": "学习", "description": "复习高数", "duration_min": 25}
        record_id = self.api("POST", "/time-records", data=record, status=201)["id"]
        records = self.api("GET", "/time-records")
        self.assertEqual(records["total"], 1)
        self.assertEqual(records["records"][0]["id"], record_id)
        stats = self.api("GET", "/time-records/stats")
        self.assertEqual((stats["total_records"], stats["total_minutes"]), (1, 25))
        self.assertEqual(stats["by_category"][0]["category"], "学习")
        self.assertEqual([row["id"] for row in self.api("GET", "/search?q=高数")["results"]], [record_id])
        self.assertEqual([row["id"] for row in self.api("GET", "/search?q=学习")["results"]], [record_id])
        self.assertEqual(self.api("GET", "/search?q=%25")["results"], [])

        self.api("POST", "/pomodoro/complete", data={"duration_min": 25}, status=201)
        self.assertEqual(self.api("GET", "/pomodoro/stats")["total_minutes"], 25)
        badges = self.api("GET", "/user/achievements")["achievements"]
        self.assertTrue({"first_record", "first_pomodoro"} <= {b["badge_id"] for b in badges})

    def test_frontend_is_only_distributed_with_the_clients(self):
        for path in ("/", "/client.html", "/activity.html", "/assets/pearl-scene.webp"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.api("GET", "/health")["status"], "ok")

    def test_models_and_missing_credentials(self):
        models = self.api("GET", "/ai/models")["models"]
        self.assertEqual({m["id"] for m in models}, {"deepseek", "gemini"})
        self.assertFalse(any(m["available"] for m in models))
        with patch("requests.post") as provider:
            self.api("GET", "/ai/report?model=deepseek", status=503)
            for path in ("/ai/report", "/ai/chat"):
                for model, status in (("deepseek", 503), ("gemini", 503), ("unknown", 400), ("mock", 400)):
                    with self.subTest(path=path, model=model):
                        data = {"model": model}
                        if path == "/ai/chat":
                            data["message"] = "今天做了什么？"
                        self.assertTrue(self.api("POST", path, data=data, status=status)["error"])
            provider.assert_not_called()
        self.assert_no_ai_writes()

    def test_provider_errors_leave_no_report_turn_or_achievement(self):
        cases = (
            ("deepseek", provider_response({}, status=503), 502),
            ("deepseek", requests.Timeout("test timeout"), 504),
            ("deepseek", provider_response({"choices": []}), 502),
            ("gemini", provider_response({
                "candidates": [{"content": {"parts": [{"text": "  "}]}}]
            }), 502),
        )
        for path in ("/ai/report", "/ai/chat"):
            for model, outcome, status in cases:
                with self.subTest(path=path, model=model, expected=status):
                    data = {"model": model, "api_key": "test-only-provider-key"}
                    if path == "/ai/chat":
                        data["message"] = "今天做了什么？"
                    with patch("requests.post", side_effect=[outcome]) as provider:
                        self.assertTrue(self.api("POST", path, data=data, status=status)["error"])
                        provider.assert_called_once()
                    self.assert_no_ai_writes()

    def test_successful_report_and_chat_are_saved_for_their_owner(self):
        content = "这份报告来自测试供应商。"
        report_result = provider_response({"choices": [{"message": {"content": content}}]})
        with patch("requests.post", return_value=report_result) as provider:
            report = self.api("POST", "/ai/report", data={
                "model": "deepseek", "api_key": "test-only-provider-key"
            })
            provider.assert_called_once()
        self.assertEqual((report["model"], report["content"]), ("deepseek", content))
        report_path = f"/ai/reports/{report['report_id']}"
        self.assertEqual(self.api("GET", report_path)["report_content"], content)
        self.assertEqual([r["id"] for r in self.api("GET", "/ai/reports")["reports"]], [report["report_id"]])
        badges = self.api("GET", "/user/achievements")["achievements"]
        self.assertIn("ai_first", [b["badge_id"] for b in badges])

        question, answer = "今天做了什么？", "这是测试供应商的回复。"
        chat_result = provider_response({"candidates": [{"content": {"parts": [{"text": answer}]}}]})
        with patch("requests.post", return_value=chat_result) as provider:
            chat = self.api("POST", "/ai/chat", data={
                "model": "gemini", "api_key": "test-only-provider-key", "message": question
            })
            provider.assert_called_once()
        self.assertEqual(chat["reply"], answer)
        messages = self.api("GET", "/ai/chat-history")["messages"]
        self.assertEqual([(m["role"], m["content"]) for m in messages],
                         [("user", question), ("assistant", answer)])

        other = self.api("POST", "/register", data={
            "username": "peer_" + uuid4().hex[:12], "password": "test-password"
        }, status=201)
        peer = {"Authorization": "Bearer " + other["token"]}
        self.api("GET", report_path, headers=peer, status=404)
        self.assertEqual(self.api("GET", "/ai/reports", headers=peer)["reports"], [])
        self.assertEqual(self.api("GET", "/ai/chat-history", headers=peer)["messages"], [])

    def test_ai_chat_and_weekly_report_keep_subsecond_activity(self):
        from activity import midnight, today
        day = today() - timedelta(days=1)
        start = midnight(day) + 9 * 3_600_000
        window = dict(device_id="tray", platform="windows", app="editor")
        self.api("POST", "/activity/events", data={"events": [
            dict(window, id="a", title="窗口 A", start_ms=start + 536, end_ms=start + 883),
            dict(window, id="b", title="窗口 B", start_ms=start + 883, end_ms=start + 1165),
            dict(window, id="c", title="窗口 A", start_ms=start + 1783, end_ms=start + 2064),
        ]})
        gemini = provider_response({"candidates": [{"content": {"parts": [{"text": "分析完成"}]}}]})
        credentials = {"model": "gemini", "api_key": "test-key"}
        with patch("requests.post", return_value=gemini) as provider:
            self.api("POST", "/ai/chat", data={**credentials, "message": "昨天九点做了什么？"})
            self.api("POST", "/ai/report", data=credentials)
        chat_request, report_request = (call.kwargs["json"] for call in provider.call_args_list)
        chat_text = chat_request["systemInstruction"]["parts"][0]["text"]
        report_text = report_request["contents"][0]["parts"][0]["text"]
        key = "自动活动（最近七个北京时间自然日）"
        context = json.loads(chat_text.rsplit("\n", 1)[1])[key]
        self.assertEqual(json.loads(report_text.rsplit("\n", 1)[1])[key], context)
        self.assertEqual((context["去重分钟"], context["去重秒"]), (0.0, 0.91))
        activity = context["最近活动（最多二十四段）"]
        clock = day.strftime("%m-%d") + " 09:00:"
        self.assertEqual([(row["标题"], row["起止"], row["时长秒"]) for row in activity], [
            ("窗口 A", [clock + "00.536", clock + "00.883"], 0.347),
            ("窗口 B", [clock + "00.883", clock + "01.165"], 0.282),
            ("窗口 A", [clock + "01.783", clock + "02.064"], 0.281),
        ])

    def test_legacy_mock_report_is_hidden_and_does_not_unlock_ai_badge(self):
        with closing(sqlite3.connect(self.database)) as db:
            cursor = db.execute(
                "INSERT INTO ai_reports (user_id, report_content, model) VALUES (?, ?, ?)",
                (self.user_id, "旧演示报告", "mock"),
            )
            legacy_id = cursor.lastrowid
            db.execute("INSERT INTO achievements(user_id,badge_id) VALUES (?, 'ai_first')", (self.user_id,))
            db.commit()
        self.assertEqual(self.api("GET", "/ai/reports")["reports"], [])
        self.assertEqual(self.api("GET", "/user/profile")["total_achievements"], 0)
        badge = next(b for b in self.api("GET", "/user/achievements/all")["badges"] if b["badge_id"] == "ai_first")
        self.assertFalse(badge["unlocked"])
        self.api("GET", f"/ai/reports/{legacy_id}", status=404)
        self.api("POST", "/time-records", data={"category": "学习", "duration_min": 10}, status=201)
        badges = self.api("GET", "/user/achievements")["achievements"]
        self.assertNotIn("ai_first", [b["badge_id"] for b in badges])

    def test_app_usage_counts_concurrent_devices_once(self):
        from activity import midnight, today
        day = today() - timedelta(days=1)
        t = midnight(day) + 3600000
        event = dict(id="first", device_id="pc", platform="windows", app="课件",
                     title="第一页", start_ms=t, end_ms=t + 90000)
        self.api("POST", "/activity/events", data={"events": [
            event, dict(event, id="second", device_id="phone", platform="android",
                        title="第二页", start_ms=t+60000, end_ms=t+120000),
            dict(event, id="third", app="笔记", start_ms=t+90000, end_ms=t+105000),
        ]})
        for scope in ("day", "week"):
            data = self.api("GET", f"/activity/{scope}?date={day}")
            self.assertEqual(data["total_ms"], 120000)
            self.assertEqual(data["by_app"], [{"app": "课件", "total_ms": 120000},
                                              {"app": "笔记", "total_ms": 15000}])

    def test_device_overlap_replay_rules_and_achievement_progress(self):
        from activity import midnight, today
        day = today() - timedelta(days=1)
        start = midnight(day) + 9 * 3_600_000
        desktop = dict(id="d", device_id="desktop", platform="windows", app="Code",
                       title="main.py - 课设 - Visual Studio Code", project="课设",
                       start_ms=start, end_ms=start + 60 * 60_000)
        phone = dict(id="p", device_id="phone", platform="android", app="课件",
                     title="算法 第二课", start_ms=start + 50 * 60_000, end_ms=start + 70 * 60_000)
        batch = {"events": [desktop, phone]}
        self.assertEqual(self.api("POST", "/activity/events", data=batch), {"accepted": 2, "duplicates": 0})
        self.assertEqual(self.api("POST", "/activity/events", data=batch), {"accepted": 0, "duplicates": 2})
        url = f"/activity/day?date={day}"
        summary = self.api("GET", url)
        self.assertEqual(summary["total_ms"], 70 * 60_000)
        self.assertEqual(summary["overlap_ms"], 10 * 60_000)
        week = self.api("GET", f"/activity/week?date={day}")
        self.assertEqual(week["total_ms"], 70 * 60_000)
        self.assertEqual(len(week["days"]), 7)
        self.assertEqual(sum(d["total_ms"] for d in week["days"]), week["total_ms"])
        self.assertEqual(week["days"][day.weekday()]["date"], day.isoformat())
        self.assertEqual([r["total_ms"] for r in summary["by_device"]], [60 * 60_000, 20 * 60_000])
        self.assertEqual(len(summary["timeline"]), 2)
        profile = self.api("GET", "/user/profile")
        self.assertEqual((profile["total_records"], profile["exp"]), (0, 0))
        badges = {b["name"]: b for b in self.api("GET", "/user/achievements/all")["caesar"]}
        self.assertEqual(len(badges), 16)
        self.assertEqual(badges["初见山峰"]["progress"], 70)
        self.assertEqual(badges["第一束光"]["progress"], 1)
        self.assertFalse(badges["专注起航"]["unlocked"])
        self.api("POST", "/activity/rules", data={
            "app": "课件", "platform": "android", "contains": "算法", "project": "算法课",
        })
        summary = self.api("GET", url)
        projects = {r["project"]: r["total_ms"] // 60_000 for r in summary["by_project"]}
        self.assertEqual(projects, {"课设": 50, "多项目并行": 10, "算法课": 10})
        gemini = provider_response({"candidates": [{"content": {"parts": [{"text": "分析完成"}]}}]})
        with patch("requests.post", return_value=gemini) as provider:
            self.api("POST", "/ai/chat", data={"model": "gemini", "api_key": "test-key", "message": "昨天做了什么？"})
            sent = provider.call_args.kwargs
        self.assertIn("算法课", sent["json"]["systemInstruction"]["parts"][0]["text"])
        self.assertIn('"去重分钟": 70.0', sent["json"]["systemInstruction"]["parts"][0]["text"])
        self.assertIn('"多设备同时使用秒": 600.0', sent["json"]["systemInstruction"]["parts"][0]["text"])
        self.assertEqual(sent["headers"]["x-goog-api-key"], "test-key")
        rule_id = summary["timeline"][1]["rule_id"]
        peer = self.api("POST", "/register", data={"username": "rule_" + uuid4().hex[:9], "password": "peer-test"}, status=201)
        other = {"Authorization": "Bearer " + peer["token"]}
        self.assertEqual(self.api("GET", url, headers=other)["total_ms"], 0)
        self.api("DELETE", f"/activity/rules/{rule_id}", headers=other, status=404)
        self.api("DELETE", f"/activity/rules/{rule_id}")
        self.assertEqual(self.api("GET", url)["timeline"][1]["project"], "")
        self.api("POST", "/activity/events", data={"events": [
            dict(phone, id="new"), dict(desktop, title="changed"),
        ]}, status=409)
        self.api("POST", "/activity/events", data={"events": [
            dict(phone, id="new"), dict(desktop, start_ms=desktop["end_ms"]),
        ]}, status=400)
        self.assertEqual(len(self.api("GET", url)["timeline"]), 2)
        self.assertEqual(self.api("POST", "/activity/events", data={"events": [dict(phone, id="new")]}),
                         {"accepted": 1, "duplicates": 0})

    def test_heatmap_clips_midnight_and_merges_adjacent_heartbeats(self):
        from activity import midnight, today
        day = today() - timedelta(days=1)
        boundary = midnight(day)
        sample = dict(device_id="one", platform="windows", app="Reader", title="课程", project="课程")
        self.api("POST", "/activity/events", data={"events": [
            dict(sample, id="first", start_ms=boundary-60_000, end_ms=boundary+120_000),
            dict(sample, id="next", start_ms=boundary+120_000, end_ms=boundary+180_000),
        ]})
        day_view = self.api("GET", f"/activity/day?date={day}")
        self.assertEqual(len(day_view["timeline"]), 1)
        self.assertEqual(day_view["timeline"][0]["start_ms"], boundary)
        heat = self.api("GET", f"/activity/heatmap?days=3&end={day}")["days"]
        self.assertEqual([cell["total_ms"] for cell in heat], [0, 60_000, 180_000])
        self.assertEqual(self.api("GET", f"/activity/day?date={day - timedelta(days=1)}")["total_ms"], 60_000)
        self.api("GET", "/activity/heatmap?days=-1", status=400)
        self.api("GET", "/activity/day?date=invalid", status=400)
        self.api("GET", "/activity/day", headers={}, status=401)

    def test_project_week_and_day_share_exclusive_time_across_devices_and_midnight(self):
        from activity import midnight, today
        day = today() - timedelta(days=2)
        previous = day - timedelta(days=1)
        start = midnight(day)

        def event(device, platform, app, project, first, last):
            return dict(id=device, device_id=device, platform=platform, app=app, title=app, project=project,
                        start_ms=start + first * 1000, end_ms=start + last * 1000)

        self.api("POST", "/activity/events", data={"events": [
            event("desk", "windows", "编辑器", "课程甲", -30, 60),
            event("phone", "android", "课程工具", "课程甲", 10, 40),
            event("browser", "android", "浏览器", "", 20, 95),
            event("paper", "windows", "文档", "课程乙", 45, 75),
        ]})
        week = self.api("GET", f"/activity/week?date={day}")
        actual = week["days"][day.weekday()]
        self.assertEqual(actual["total_ms"], 95_000)
        self.assertEqual({p["project"]: p["total_ms"] for p in actual["by_project"]}, {
            "课程甲": 45_000, "未归属": 20_000, "多项目并行": 15_000, "课程乙": 15_000,
        })
        prior_week = self.api("GET", f"/activity/week?date={previous}")
        self.assertEqual(prior_week["days"][previous.weekday()]["by_project"], [{"project": "课程甲", "total_ms": 30_000}])
        self.assertEqual(sum(d["total_ms"] for d in week["days"]), week["total_ms"])
        self.assertTrue(all(not d["by_project"] for d in week["days"] if d["total_ms"] == 0))

        day_url = f"/activity/day?date={day}"
        self.assertNotIn("project_timeline", self.api("GET", day_url))
        detail = self.api("GET", day_url + "&include=project_timeline")
        spans = detail["project_timeline"]
        self.assertEqual(detail["by_project"], actual["by_project"])
        self.assertEqual([((p["start_ms"] - start) // 1000, (p["end_ms"] - start) // 1000, p["project"])
                          for p in spans], [
            (0, 10, "课程甲"), (10, 20, "课程甲"), (20, 40, "课程甲"), (40, 45, "课程甲"),
            (45, 60, "多项目并行"), (60, 75, "课程乙"), (75, 95, "未归属"),
        ])
        self.assertEqual({source["app"] for source in spans[4]["activities"]}, {"编辑器", "浏览器", "文档"})
        self.assertEqual(sum(p["end_ms"] - p["start_ms"] for p in spans), actual["total_ms"])

    def test_installation_signing_key_is_persistent(self):
        from auth import generate_token, verify_token
        with patch("auth.SECRET_KEY", None):
            token = generate_token(self.user_id, self.credentials["username"])
            self.assertEqual(verify_token(token)["user_id"], self.user_id)
        self.assertIsNone(verify_token(token))


if __name__ == "__main__":
    unittest.main(verbosity=2)
