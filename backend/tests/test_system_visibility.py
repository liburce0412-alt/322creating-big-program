"""Old and new Android screen transitions must not become account activity."""
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flask import Flask
import auth
import daily_reports
import models
from activity import activity_brief, midnight, today
from caesar_achievements import caesar_badges
from routes.activity_routes import activity_bp
from routes.time_routes import time_bp


class SystemVisibilityTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(models, "DATABASE", str(Path(temp) / "test.sqlite")))
        self.enterContext(patch.object(auth, "SECRET_KEY", "system-visibility-offline-test-only"))
        models.init_db()
        self.day = today() - timedelta(days=1)
        self.start = midnight(self.day)
        with closing(models.get_db()) as db, db:
            db.execute("INSERT INTO users(id, username, password_hash) VALUES (1, 'one', 'test')")
            db.execute("INSERT INTO daily_report_settings VALUES (1, 1, 'deepseek', ?)", (self.day.isoformat(),))
        app = Flask(__name__)
        app.register_blueprint(activity_bp)
        app.register_blueprint(time_bp)
        self.client = app.test_client()
        self.headers = {"Authorization": "Bearer " + auth.generate_token(1, "one")}

    def api(self, path, body=None):
        response = self.client.open(path, method="POST" if body else "GET", headers=self.headers, json=body)
        self.assertIn(response.status_code, (200, 201), response.get_data(as_text=True))
        return response.get_json()

    def event(self, name, app, title, start, end, project="", platform="android"):
        return dict(id=name, app=app, title=title, project=project, platform=platform, device_id=platform,
                    start_ms=self.start + start, end_ms=self.start + end)

    def check_totals(self, expected):
        day = self.api(f"/activity/day?date={self.day}&include=project_timeline")
        week = self.api(f"/activity/week?date={self.day}")
        heat = self.api(f"/activity/heatmap?days=1&end={self.day}")
        self.assertEqual(day["total_ms"], expected)
        self.assertEqual(week["days"][self.day.weekday()]["total_ms"], expected)
        self.assertEqual(week["by_app"], day["by_app"])
        self.assertEqual(week["by_project"], day["by_project"])
        self.assertEqual(sum(row["total_ms"] for row in day["by_project"]), expected)
        self.assertEqual(sum(s["end_ms"] - s["start_ms"] for s in day["project_timeline"]), expected)
        self.assertEqual(heat["days"][0]["total_ms"], expected)
        with closing(models.get_db()) as db:
            self.assertEqual(activity_brief(db, 1)["去重秒"], expected / 1000)
        return day

    def test_noise_only_preserves_original_events_and_replay(self):
        batch = {"events": [
            self.event("unknown", "Android 系统屏幕", "亮屏 · 前台应用未识别", 0, 9),
            self.event("home", "系统桌面", "com.miui.home.launcher.Launcher", 9, 839),
            self.event("raw-pkg", "com.android.launcher3", "Launcher", 839, 3700000),
        ]}
        self.assertEqual(self.api("/activity/events", batch), {"accepted": 3, "duplicates": 0})
        self.assertEqual(self.api("/activity/events", batch), {"accepted": 0, "duplicates": 3})
        day = self.check_totals(0)
        for field in ("timeline", "by_app", "by_project", "by_device"):
            self.assertEqual(day[field], [])
        self.assertEqual(daily_reports._candidates(today(), 0), [])
        self.assertEqual(daily_reports._day_context(1, self.day.isoformat())[0], 0)
        with closing(models.get_db()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM activity_intervals").fetchone()[0], 3)
            self.assertFalse(any(b["unlocked"] for b in caesar_badges(db, 1)))

    def test_keeps_short_apps_other_platforms_and_non_system_launchers(self):
        self.api("/activity/events", {"events": [
            self.event("short", "学习通", "CourseChatActivity", 0, 876),
            self.event("unknown", "Android 系统屏幕", "亮屏 · 前台应用未识别", 876, 881),
            self.event("client", "珠光记录", "ClientActivity", 881, 882),
            self.event("miui", "Home", "com.miui.home.launcher.Launcher", 882, 1882),
            self.event("game", "Game Launcher", "com.game.launcher.Launcher", 1882, 5882),
            self.event("pc", "系统桌面", "Launcher", 5882, 6882, platform="windows"),
        ]})
        day = self.check_totals(5877)
        self.assertEqual([row["id"] for row in day["timeline"]], ["short", "client", "game", "pc"])
        self.assertEqual(daily_reports._candidates(today(), 0)[0]["samples"], 4)
        self.assertEqual(daily_reports._day_context(1, self.day.isoformat())[0], 4)

    def test_keeps_projects_manual_entries_and_corrections_until_reset(self):
        self.api("/activity/events", {"events": [
            self.event("a", "系统桌面", "Launcher", 0, 60000),
            self.event("b", "系统桌面", "Launcher", 60000, 120000, project="系统设计"),
        ]})
        self.api("/time-records", {"category": "系统桌面", "start_ms": self.start + 120000,
                                   "end_ms": self.start + 180000})
        correction = {"device_id": "android", "event_ids": ["a"]}
        self.api("/activity/corrections", dict(correction, title="检查桌面布局", project=""))
        self.assertEqual(self.check_totals(180000)["timeline"][0]["title"], "检查桌面布局")
        self.api("/activity/corrections", dict(correction, reset=True))
        rows = self.check_totals(120000)["timeline"]
        self.assertEqual([r["platform"] for r in rows], ["android", "manual"])
        self.assertEqual(rows[0]["project"], "系统设计")

    def test_upgrades_old_range_view_without_rewriting_history_or_schema_on_restart(self):
        self.api("/activity/events", {"events": [self.event("old", "系统桌面", "Launcher", 0, 1000)]})
        with closing(models.get_db()) as db, db:
            db.executescript("""
                DROP VIEW activity_ranges;
                DROP VIEW visible_activity_intervals;
                CREATE VIEW activity_ranges AS
                SELECT user_id, start_ms, end_ms FROM activity_intervals
                UNION ALL
                SELECT user_id, start_ms, end_ms FROM time_records WHERE start_ms IS NOT NULL;
            """)
            self.assertEqual(db.execute("SELECT count(*) FROM activity_ranges").fetchone()[0], 1)
        models.init_db()
        self.check_totals(0)
        with closing(models.get_db()) as db:
            version = db.execute("PRAGMA schema_version").fetchone()[0]
        models.init_db()
        with closing(models.get_db()) as db:
            self.assertEqual(db.execute("PRAGMA schema_version").fetchone()[0], version)
            self.assertEqual(db.execute("SELECT id FROM activity_intervals").fetchone()[0], "old")


if __name__ == "__main__":
    unittest.main()
