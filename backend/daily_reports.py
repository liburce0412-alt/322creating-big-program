"""Opt-in daily activity reports. For WSGI deployments run python daily_reports.py alongside the API."""
from contextlib import closing
from datetime import date
import argparse
import json
import logging
import threading
import time
import uuid

from flask import Blueprint, g, jsonify, request

from activity import (
    DAY_MS, OFFSET_MS, app_seconds, duration_notes, excerpts, intervals, local_timestamp,
    midnight, source_seconds, summarize, today,
)
from auth import login_required
from models import get_db, init_db
from routes import ai_routes as ai

daily_bp = Blueprint("daily_reports", __name__)
wake_worker = threading.Event()
LEASE_SECONDS = 180
POLL_SECONDS = 60
PAGE_SIZE = 8


def _server_key(model):
    return ai.DEEPSEEK_API_KEY if model == "deepseek" else ai.GEMINI_API_KEY


def _candidates(before, now):
    # Count each half-open interval once per day, and untimed notes only on the logging day.
    # Keep existing jobs in the scan even after the last record moved or was deleted.
    with closing(get_db()) as db:
        return db.execute("""
            WITH RECURSIVE bounds AS (
                SELECT s.user_id, s.start_day,
                       min(s.start_day, coalesce((SELECT min(j.day) FROM daily_report_jobs j
                                                 WHERE j.user_id = s.user_id), s.start_day)) AS first_day
                FROM daily_report_settings s WHERE s.enabled = 1
            ), slices(user_id, first_day, last_day) AS (
                SELECT i.user_id, max((i.start_ms + :offset) / :day_ms, cast(strftime('%s', s.first_day) AS INTEGER) / 86400),
                       (min(i.end_ms, :cutoff) - 1 + :offset) / :day_ms
                FROM bounds AS s JOIN activity_ranges AS i ON i.user_id = s.user_id
                WHERE s.first_day < :before AND i.start_ms < :cutoff
                  AND i.end_ms > cast(strftime('%s', s.first_day) AS INTEGER) * 1000 - :offset
                UNION ALL
                SELECT user_id, first_day + 1, last_day FROM slices WHERE first_day < last_day
            ), inputs(user_id, day, n) AS (
                SELECT user_id, date(first_day * 86400, 'unixepoch'), 1 FROM slices
                UNION ALL
                SELECT t.user_id, date(t.created_at, '+8 hours'), 1
                FROM time_records t JOIN bounds s ON t.user_id = s.user_id
                WHERE t.start_ms IS NULL AND date(t.created_at, '+8 hours') >= s.first_day
                UNION ALL
                SELECT user_id, day, 0 FROM daily_report_jobs WHERE state IN ('pending', 'running', 'complete')
            ), recorded AS (
                SELECT user_id, day, sum(n) AS samples FROM inputs
                WHERE day < :before GROUP BY user_id, day
            )
            SELECT r.* FROM recorded AS r JOIN bounds s ON r.user_id = s.user_id
            LEFT JOIN daily_report_jobs AS j
              ON j.user_id = r.user_id AND j.day = r.day
            WHERE (r.day >= s.start_day OR j.report_id IS NOT NULL OR j.state IN ('pending', 'running'))
              AND (j.day IS NULL OR j.state = 'pending'
                   OR (j.state = 'complete' AND r.samples != j.sample_count)
                   OR (j.state = 'running' AND j.lease_until <= :now))
            ORDER BY (j.state = 'pending') DESC, r.day DESC, r.user_id
        """, {"offset": OFFSET_MS, "day_ms": DAY_MS, "cutoff": midnight(before),
              "before": before.isoformat(), "now": now}).fetchall()


def _claim(user_id, day, samples, now):
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        settings = db.execute("SELECT enabled, model, start_day FROM daily_report_settings WHERE user_id = ?", (user_id,)).fetchone()
        if not settings or not settings["enabled"]:
            return None
        job = db.execute("SELECT * FROM daily_report_jobs WHERE user_id = ? AND day = ?", (user_id, day)).fetchone()
        if day < settings["start_day"] and not (job and (job["report_id"] or job["state"] in ("pending", "running"))):
            return None
        attempts = 1
        if job:
            if job["state"] == "failed" or (job["state"] == "complete" and samples == job["sample_count"]):
                return None
            if job["state"] == "running":
                if job["lease_until"] > now:
                    return None
                if job["attempts"] >= 2:
                    db.execute("""UPDATE daily_report_jobs SET state = 'failed', lease_token = NULL, lease_until = 0,
                                  error = '工作进程连续中断，请手动重试。', updated_at = ?
                                  WHERE user_id = ? AND day = ?""", (now, user_id, day))
                    return None
                attempts = job["attempts"] + 1
        token = uuid.uuid4().hex
        db.execute("""
            INSERT INTO daily_report_jobs(user_id, day, state, attempts, lease_token, lease_until, updated_at)
            VALUES (?, ?, 'running', ?, ?, ?, ?)
            ON CONFLICT(user_id, day) DO UPDATE SET state = 'running', attempts = excluded.attempts,
                lease_token = excluded.lease_token, lease_until = excluded.lease_until, error = '',
                updated_at = excluded.updated_at
        """, (user_id, day, attempts, token, now + LEASE_SECONDS, now))
        return settings["model"], token


def _day_context(user_id, day):
    start = midnight(date.fromisoformat(day))
    with closing(get_db()) as db:
        db.execute("BEGIN")
        rows = intervals(db, user_id, start, start + DAY_MS)
        note_count, notes = duration_notes(db, user_id, day, day)
    summary = summarize(rows)
    timeline = summary["timeline"]
    context = {
        "北京时间日期": day,
        "跨设备去重分钟": round(summary["total_ms"] / 60000, 2),
        "跨设备去重秒": summary["total_ms"] / 1000,
        **source_seconds(summary),
        "无起止手记（当日登记，最多三十条）": notes,
        "应用用时秒（前30，同名去重，不同应用可能重叠）": app_seconds(summary),
        "多设备同时使用分钟": round(summary["overlap_ms"] / 60000, 2),
        "多设备同时使用秒": summary["overlap_ms"] / 1000,
        "按时长排名的项目分钟（最多30项）": {
            p["project"]: round(p["total_ms"] / 60000, 2) for p in summary["by_project"][:30]
        },
        "原始记录数": len(rows), "合并后活动段数": len(timeline),
        "按时间抽样的活动段": [{
            "起止": [local_timestamp(r["start_ms"]), local_timestamp(r["end_ms"])],
            "时长秒": (r["end_ms"] - r["start_ms"]) / 1000,
            "平台": r["platform"], "应用": r["app"], "标题": r["title"][:320], "项目": r["project"],
            "已修正": r.get("corrected", False),
        } for r in excerpts(timeline, 96, whole_day=True)],
    }
    return len(rows) + note_count, json.dumps(context, ensure_ascii=False)


def _finish(user_id, day, token, model, samples, *, content=None, error=""):
    # A disabled setting, changed provider or replaced lease cannot publish a stale response.
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute("""SELECT report_id FROM daily_report_jobs
                            WHERE user_id = ? AND day = ? AND state = 'running' AND lease_token = ?""",
                         (user_id, day, token)).fetchone()
        if not job:
            return False
        report_id = job["report_id"]
        if content is not None:
            body = f"# {day} 活动日报\n\n{content}"
            if report_id is None:
                report_id = db.execute("INSERT INTO ai_reports(user_id, model, report_content) VALUES (?, ?, ?)",
                                       (user_id, model, body)).lastrowid
                ai.check_and_unlock_achievements(user_id, db)
            else:
                db.execute("UPDATE ai_reports SET model = ?, report_content = ? WHERE id = ? AND user_id = ?",
                           (model, body, report_id, user_id))
        db.execute("""UPDATE daily_report_jobs SET state = ?, error = ?, report_id = ?, sample_count = ?,
                      lease_token = NULL, lease_until = 0, updated_at = ? WHERE user_id = ? AND day = ?""",
                   ("failed" if error else "complete", error, report_id, samples, int(time.time()), user_id, day))
        return True


def process_due(before=None):
    """Process closed Beijing dates with new, edited or explicitly retried inputs."""
    handled = 0
    for candidate in _candidates(before or today(), int(time.time())):
        user_id, day, samples = candidate["user_id"], candidate["day"], candidate["samples"]
        claim = _claim(user_id, day, samples, int(time.time()))
        if not claim:
            continue
        model, token = claim
        try:
            samples, context = _day_context(user_id, day)
            if not samples:
                _finish(user_id, day, token, model, 0)
                continue
            key = _server_key(model)
            if not key:
                raise ai.ProviderError(f"{ai.PROVIDER_NAMES[model]} 尚未配置服务端密钥。", 503)
            prompt = "仅根据下列活动写一份当日复盘。用 Markdown 简述做了什么、各项目时长和一条可执行的建议，有明确起止时才引用时间段。"
            content = ai._completion(model, key, ai.SYSTEM_PROMPT, [{"role": "user", "content": prompt + "\n" + context}], 1600)
        except ai.ProviderError as error:
            _finish(user_id, day, token, model, samples, error=str(error))
        except Exception:
            logging.exception("Daily report generation interrupted, user=%s day=%s", user_id, day)
            _finish(user_id, day, token, model, samples, error="生成中断，请手动重试。")
        else:
            _finish(user_id, day, token, model, samples, content=content)
        handled += 1
    return handled


def worker_loop():
    while True:
        wake_worker.clear()
        try:
            process_due()
        except Exception:
            logging.exception("Daily report worker could not check the queue")
        wake_worker.wait(POLL_SECONDS)


def start_daily_worker():
    threading.Thread(target=worker_loop, name="daily-reports", daemon=True).start()


@daily_bp.get("/ai/daily-settings")
@login_required
def daily_settings():
    before = request.args.get("before", "9999-12-31")
    try:
        before = date.fromisoformat(before).isoformat()
    except ValueError:
        return jsonify(error="日期无效"), 400
    with closing(get_db()) as db:
        settings = db.execute("SELECT enabled, model, start_day FROM daily_report_settings WHERE user_id = ?", (g.user_id,)).fetchone()
        jobs = db.execute("""SELECT day, state, error, CASE WHEN sample_count > 0 THEN report_id END AS report_id,
                                    updated_at FROM daily_report_jobs
                             WHERE user_id = ? AND day < ? AND (state <> 'complete' OR sample_count > 0)
                             ORDER BY day DESC LIMIT ?""",
                          (g.user_id, before, PAGE_SIZE + 1)).fetchall()
    return jsonify(enabled=bool(settings and settings["enabled"]), model=settings["model"] if settings else None,
                   start_day=settings["start_day"] if settings else None, jobs=[dict(job) for job in jobs[:PAGE_SIZE]],
                   next_before=jobs[PAGE_SIZE - 1]["day"] if len(jobs) > PAGE_SIZE else None)


@daily_bp.put("/ai/daily-settings")
@login_required
def update_daily_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or type(data.get("enabled")) is not bool or data.get("model") not in ("deepseek", "gemini"):
        return jsonify(error="请选择供应商并指定是否开启自动日报"), 400
    if "api_key" in data:
        return jsonify(error="自动日报仅使用服务端配置的密钥"), 400
    enabled, model = data["enabled"], data["model"]
    if enabled and not _server_key(model):
        return jsonify(error=f"{ai.PROVIDER_NAMES[model]} 尚未配置服务端密钥"), 503
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute("""INSERT INTO daily_report_settings(user_id, enabled, model, start_day) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET enabled = excluded.enabled, model = excluded.model,
              start_day = CASE WHEN excluded.enabled AND NOT daily_report_settings.enabled
                               THEN excluded.start_day ELSE daily_report_settings.start_day END
            WHERE daily_report_settings.enabled != excluded.enabled OR daily_report_settings.model != excluded.model""",
                             (g.user_id, enabled, model, today().isoformat())).rowcount
        if changed:
            db.execute("""UPDATE daily_report_jobs SET state = ?, lease_token = NULL, lease_until = 0,
                          attempts = 0, error = ? WHERE user_id = ?
                          AND (state = 'running' OR (state = 'pending' AND ? = 0))""",
                       ("pending" if enabled else "failed", "" if enabled else "已关闭自动日报，本次生成已取消。",
                        g.user_id, enabled))
    wake_worker.set()
    return jsonify(enabled=enabled, model=model)


@daily_bp.post("/ai/daily-reports/<day>/retry")
@login_required
def retry_daily_report(day):
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        settings = db.execute("SELECT enabled, model FROM daily_report_settings WHERE user_id = ?", (g.user_id,)).fetchone()
        if not settings or not settings["enabled"]:
            return jsonify(error="请先开启自动日报"), 409
        if not _server_key(settings["model"]):
            return jsonify(error="该供应商尚未配置服务端密钥"), 503
        changed = db.execute("""UPDATE daily_report_jobs SET state = 'pending', attempts = 0, error = '',
                                updated_at = ? WHERE user_id = ? AND day = ? AND state = 'failed'""",
                             (int(time.time()), g.user_id, day)).rowcount
        if not changed:
            return jsonify(error="没有可重试的失败日报"), 409
    wake_worker.set()
    return jsonify(state="pending"), 202


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成已开启自动日报账号的北京时间活动日报")
    parser.add_argument("--once", action="store_true", help="处理当前可运行的日期后退出")
    args = parser.parse_args()
    init_db()
    if args.once:
        print(f"处理了 {process_due()} 份日报任务")
    else:
        worker_loop()
