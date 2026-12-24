"""Project defaults, title matches and individual overrides on an isolated account."""

from contextlib import closing
from datetime import date
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import auth
import models
from activity import DAY_MS, midnight
from routes.activity_routes import activity_bp
from routes.time_routes import time_bp


DAY = date(2025, 9, 2)
START = midnight(DAY)
APP = {"platform": "android", "app": "学习通"}
DEFAULT = {**APP, "scope": "app", "project": "课程学习"}
RULES = "/activity/rules"


def event(index, **fields):
    start = START + index * 60_000
    return {**APP, "id": str(index), "device_id": "phone", "title": "",
            "start_ms": start, "end_ms": start + 60_000, **fields}


class ProjectRulesTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(models, "DATABASE", str(Path(directory) / "rules.db")))
        self.enterContext(patch.object(auth, "SECRET_KEY", "project-rules-offline-session-tests-only"))
        models.init_db()
        with closing(models.get_db()) as db, db:
            db.executemany("INSERT INTO users(id, username, password_hash) VALUES (?, ?, 'test')",
                           [(1, "one"), (2, "two")])
        app = Flask(__name__)
        app.register_blueprint(activity_bp)
        app.register_blueprint(time_bp)
        self.client = app.test_client()

    def api(self, method, path, data=None, *, user=1, status=200):
        headers = {}
        if user:
            headers["Authorization"] = "Bearer " + auth.generate_token(user, "one" if user == 1 else "two")
        res = self.client.open(path, method=method, headers=headers, json=data)
        self.assertEqual(res.status_code, status, res.get_data(as_text=True))
        return res.get_json()

    def projects(self):
        day = self.api("GET", f"/activity/day?date={DAY}")
        return [record["project"] for record in day["timeline"]]

    def test_priority_and_reversible_changes(self):
        self.api("POST", "/activity/events", {"events": [
            event(1), event(2, project="已有项目"), event(3, title="Java 实验", project="课设"),
            event(4, title="Java 实验", platform="windows", device_id="desktop"), event(5, app="浏览器"),
        ]})
        default = self.api("POST", RULES, DEFAULT)
        self.assertEqual(self.projects(), ["课程学习", "已有项目", "课设", "", ""])
        short = self.api("POST", RULES, {**APP, "contains": "JAVA", "project": "编程"})
        long = self.api("POST", RULES, {**APP, "scope": "title", "contains": "Java 实验", "project": "实验课"})
        self.assertEqual(self.projects()[2], "实验课")
        edit = {"device_id": "phone", "event_ids": ["3"]}
        self.api("POST", "/activity/corrections", {**edit, "title": "Java 实验", "project": ""})
        self.assertEqual(self.projects()[2], "")
        self.api("POST", "/activity/corrections", {**edit, "reset": True})
        self.assertEqual(self.projects()[2], "实验课")
        self.api("DELETE", f"{RULES}/{long['id']}")
        self.assertEqual(self.projects()[2], "编程")
        self.api("DELETE", f"{RULES}/{short['id']}")
        self.assertEqual(self.projects()[2], "课设")
        updated = self.api("POST", RULES, {**DEFAULT, "contains": "", "project": "课程讨论"})
        self.assertEqual(updated["id"], default["id"])
        self.assertEqual(self.projects()[0], "课程讨论")
        self.api("DELETE", f"{RULES}/{default['id']}")
        self.assertEqual(self.projects()[0], "")

    def test_rule_inventory_and_project_names_are_private(self):
        self.api("GET", RULES, user=None, status=401)
        default = self.api("POST", RULES, DEFAULT)
        title = self.api("POST", RULES, {**APP, "contains": "  JAVA  ", "project": "编程"})
        self.assertEqual(title["contains"], "java")
        self.assertEqual(title["scope"], "title")
        self.assertEqual(default["scope"], "app")
        self.assertEqual(default["contains"], "")
        self.api("POST", "/activity/events", {"events": [event(1), event(2, project="小组作业")]})
        self.api("POST", "/activity/corrections", {"device_id": "phone", "event_ids": ["1"],
                                                   "title": "答疑", "project": "习题课"})
        self.api("POST", "/time-records", {"category": "阅读", "project": "读书会", "duration_min": 20}, status=201)
        view = self.api("GET", RULES)
        self.assertEqual(view["rules"], [title, default])
        self.assertCountEqual(view["projects"], ["小组作业", "习题课", "读书会", "课程学习", "编程"])
        self.assertEqual(self.api("GET", RULES, user=2), {"rules": [], "projects": []})
        self.api("POST", RULES, {**DEFAULT, "project": "另一门课"}, user=2)
        self.api("DELETE", f"{RULES}/{default['id']}", user=2, status=404)
        self.assertEqual(self.api("GET", RULES), view)

    def test_recent_projects_ignore_reserved_names_and_deduplicate_before_limiting(self):
        events = [event(i, project=f"项目{i}") for i in range(52)]
        events.extend([event(52, project="项目0"), event(53, project="多项目并行"), event(54, project="未归属")])
        self.api("POST", "/activity/events", {"events": events})
        projects = self.api("GET", RULES)["projects"]
        self.assertEqual(projects, ["项目0"] + [f"项目{i}" for i in range(51, 2, -1)])

    def test_renamed_android_client_reuses_old_rules_without_mutating_raw_events(self):
        with closing(models.get_db()) as db, db:
            db.execute("""INSERT INTO activity_rules(user_id,platform,app,needle,project)
                          VALUES (1,'android','珠光记录','回顾','每日复盘')""")
        batch = {"events": [event(1, app="珠光记录", title="回顾"), event(3, app="CampusAI", title="回顾")]}
        self.api("POST", "/activity/events", batch)
        rule, = self.api("GET", RULES)["rules"]
        self.assertEqual(rule["app"], "CampusAI")
        self.assertEqual(self.projects(), ["每日复盘", "每日复盘"])
        edited = self.api("POST", RULES, {**rule, "project": "每周复盘"})
        self.assertEqual(rule["id"], edited["id"])
        self.assertEqual(self.projects(), ["每周复盘", "每周复盘"])
        self.assertEqual(self.api("GET", f"/activity/day?date={DAY}")["by_app"],
                         [{"app": "CampusAI", "total_ms": 120_000}])
        self.assertEqual(self.api("POST", "/activity/events", batch)["duplicates"], 2)
        self.api("DELETE", f"{RULES}/{rule['id']}")
        self.assertEqual(self.projects(), ["", ""])

    def test_assignment_only_updates_manual_project_and_preserves_other_fields(self):
        original = self.api("POST", "/time-records", {
            "category": "上课", "description": "实验", "start_ms": START, "end_ms": START + 60000,
        }, status=201)
        url = f"/time-records/{original['id']}"
        self.api("PUT", url, {"project": "多项目并行"}, status=400)
        updated = self.api("PUT", url, {"project": "数据结构"})
        self.assertEqual(updated["project"], "数据结构")
        for field in ("description", "category", "start_ms", "end_ms", "duration_min"):
            self.assertEqual(original[field], updated[field])

    def test_bad_title_never_turns_into_app_default(self):
        for invalid in [{}, {"contains": ""}, {"contains": " "}, {"contains": None},
                        {"scope": "app", "contains": "标题"}, {"scope": "app", "contains": None},
                        {"scope": "unknown"}, {"scope": "title", "contains": "x" * 1025},
                        {"scope": "app", "project": "未归属"}, {"scope": "app", "project": " 多项目并行 "}]:
            with self.subTest(invalid):
                self.api("POST", RULES, {**APP, "project": "课程", **invalid}, status=400)
        self.assertEqual(self.api("GET", RULES)["rules"], [])

    def test_default_invalidates_only_reports_whose_classification_changed(self):
        self.api("POST", "/activity/events", {"events": [
            event(1, project="已有课程"), event(2, app="系统桌面", title="com.miui.home.launcher.Launcher"),
            event(3, start_ms=START + DAY_MS, end_ms=START + DAY_MS + 60_000),
        ]})
        with closing(models.get_db()) as db, db:
            db.execute("INSERT INTO daily_report_settings VALUES (1,1,'deepseek','2025-09-02')")
            db.executemany("""INSERT INTO daily_report_jobs(user_id, day, state, updated_at)
                              VALUES (1, ?, 'complete', 0)""", [("2025-09-02",), ("2025-09-03",)])
        self.api("POST", RULES, {**DEFAULT, "app": "系统桌面"})
        self.api("POST", RULES, DEFAULT)
        with closing(models.get_db()) as db:
            states = [r["state"] for r in db.execute("SELECT state FROM daily_report_jobs ORDER BY day")]
            self.assertEqual(states, ["complete", "pending"])


if __name__ == "__main__":
    unittest.main()
