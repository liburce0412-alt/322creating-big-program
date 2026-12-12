"""Authenticated, replay-safe collection and cross-device views of foreground activity."""

from contextlib import closing, contextmanager
from datetime import date, timedelta
import time

from flask import Blueprint, g, jsonify, request
from activity import (
    DAY_MS, TIME_FIELDS, daily_spans, daily_totals, intervals, invalidate_reports,
    midnight, resolve_projects, summarize, today,
)
from auth import login_required
from models import get_db


activity_bp = Blueprint("activity", __name__)
FIELDS = ("id", "device_id", "platform", "app", "title", "project", "start_ms", "end_ms")


def _event(raw, now):
    if not isinstance(raw, dict):
        raise ValueError("每条活动必须是 JSON 对象")
    event = {}
    for key, limit in (("id", 128), ("device_id", 128), ("platform", 16),
                       ("app", 256), ("title", 1024), ("project", 256)):
        value = raw.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f"{key} 格式或长度无效")
        event[key] = value.strip()
    if not event["id"] or not event["device_id"] or not event["app"]:
        raise ValueError("活动需要 ID、设备和应用名")
    if event["platform"] not in ("android", "windows"):
        raise ValueError("未知设备平台")
    start, end = raw.get("start_ms"), raw.get("end_ms")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= now + 300_000:
        raise ValueError("活动起止时间必须是有效的 Unix 毫秒")
    if end - start > DAY_MS:
        raise ValueError("单段活动最多 24 小时")
    event.update(start_ms=start, end_ms=end)
    return tuple(event[key] for key in FIELDS)


@activity_bp.post("/activity/events")
@login_required
def collect():
    body = request.get_json(silent=True)
    batch = body.get("events") if isinstance(body, dict) else None
    if not isinstance(batch, list) or not 1 <= len(batch) <= 256:
        return jsonify(error="每批需要 1 至 256 条活动"), 400
    try:
        now = time.time_ns() // 1_000_000
        events = [_event(item, now) for item in batch]
    except ValueError as error:
        return jsonify(error=str(error)), 400
    accepted = 0
    with closing(get_db()) as db, db:
        for event in events:
            cursor = db.execute(
                """INSERT INTO activity_intervals
                   (user_id, id, device_id, platform, app, title, project, start_ms, end_ms)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, device_id, id) DO NOTHING""", (g.user_id, *event),
            )
            if cursor.rowcount:
                accepted += 1
            else:
                existing = db.execute(
                    """SELECT platform, app, title, project, start_ms, end_ms FROM activity_intervals
                       WHERE user_id = ? AND id = ? AND device_id = ?""", (g.user_id, event[0], event[1]),
                ).fetchone()
                if tuple(existing) != event[2:]:
                    db.rollback()
                    return jsonify(error="同一设备的活动 ID 对应不同内容"), 409
    return jsonify(accepted=accepted, duplicates=len(events) - accepted)


def _date_arg(key):
    value = request.args.get(key)
    return date.fromisoformat(value) if value is not None else today()


@activity_bp.post("/activity/corrections")
@login_required
def correct_activity():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="请选择一段自动活动"), 400
    device, ids = data.get("device_id"), data.get("event_ids")
    if not isinstance(ids, list) or not ids or any(
        not isinstance(value, str) or not value.strip() or len(value) > 128 for value in (device, *ids)
    ) or len(set(ids)) != len(ids):
        return jsonify(error="设备或活动 ID 无效"), 400
    reset = data.get("reset", False)
    if type(reset) is not bool:
        return jsonify(error="请指定是否撤销修改"), 400
    if not reset:
        title, project = data.get("title"), data.get("project")
        if not isinstance(title, str) or len(title) > 1024 or not isinstance(project, str) or len(project) > 256:
            return jsonify(error="标题或项目名格式无效"), 400
        title, project = title.strip(), project.strip()
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        # A merged segment may contain more event IDs than SQLite permits in one IN list.
        rows = []
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            rows.extend(db.execute(f"""
                SELECT i.id, i.start_ms, i.end_ms, c.title, c.project
                FROM activity_intervals i LEFT JOIN activity_corrections c USING(user_id, device_id, id)
                WHERE i.user_id = ? AND i.device_id = ? AND i.id IN ({','.join('?' * len(chunk))})
            """, (g.user_id, device, *chunk)))
        if len(rows) != len(ids):
            return jsonify(error="活动不存在，请刷新后重试"), 404
        if reset:
            changed = [r for r in rows if r["title"] is not None]
            db.executemany("DELETE FROM activity_corrections WHERE user_id=? AND device_id=? AND id=?",
                           ((g.user_id, device, r["id"]) for r in changed))
        else:
            changed = [r for r in rows if (r["title"], r["project"]) != (title, project)]
            db.executemany("""
                INSERT INTO activity_corrections(user_id, device_id, id, title, project) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, device_id, id) DO UPDATE
                SET title = excluded.title, project = excluded.project
            """, ((g.user_id, device, r["id"], title, project) for r in changed))
        invalidate_reports(db, g.user_id, (day.isoformat() for r in changed
                                           for day, _ in daily_spans(r["start_ms"], r["end_ms"])))
    return jsonify(corrected=not reset, updated=len(changed))


@contextmanager
def _rule_change(db, platform, app, needle):
    # Only dates whose resolved project actually changes need a new provider call.
    if not db.execute("SELECT 1 FROM daily_report_jobs WHERE user_id = ? LIMIT 1", (g.user_id,)).fetchone():
        yield
        return
    rows = [r for r in db.execute("""
        SELECT i.* FROM activity_intervals i LEFT JOIN activity_corrections c USING(user_id, device_id, id)
        WHERE i.user_id = ? AND i.platform = ? AND i.app = ? AND c.id IS NULL
    """, (g.user_id, platform, app)) if needle in r["title"].casefold()]
    before = resolve_projects(db, g.user_id, rows)
    yield
    after = resolve_projects(db, g.user_id, rows)
    invalidate_reports(db, g.user_id, (day.isoformat() for a, b in zip(before, after)
                                       if a["project"] != b["project"]
                                       for day, _ in daily_spans(a["start_ms"], a["end_ms"])))


@activity_bp.post("/activity/rules")
@login_required
def set_project_rule():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="需要应用、标题匹配词和项目名"), 400
    values = []
    for field, size in (("platform", 16), ("app", 256), ("contains", 1024), ("project", 256)):
        text = data.get(field)
        if not isinstance(text, str) or not text.strip() or len(text) > size:
            return jsonify(error=f"{field} 不能为空或超出长度"), 400
        values.append(text.strip())
    platform, app, needle, project = values
    if platform not in ("windows", "android"):
        return jsonify(error="未知设备平台"), 400
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        with _rule_change(db, platform, app, needle.casefold()):
            db.execute(
                """INSERT INTO activity_rules (user_id, platform, app, needle, project) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, platform, app, needle) DO UPDATE SET project = excluded.project""",
                (g.user_id, platform, app, needle.casefold(), project),
            )
    return jsonify(project=project)


@activity_bp.delete("/activity/rules/<int:rule_id>")
@login_required
def remove_project_rule(rule_id):
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        rule = db.execute("SELECT platform, app, needle FROM activity_rules WHERE user_id = ? AND id = ?",
                          (g.user_id, rule_id)).fetchone()
        if not rule:
            return jsonify(error="归属规则不存在"), 404
        with _rule_change(db, *rule):
            db.execute("DELETE FROM activity_rules WHERE user_id = ? AND id = ?", (g.user_id, rule_id))
    return jsonify(removed=rule_id)


@activity_bp.get("/activity/day")
@login_required
def day_view():
    try:
        day = _date_arg("date")
    except ValueError:
        return jsonify(error="日期格式为 YYYY-MM-DD"), 400
    start = midnight(day)
    include_project_timeline = request.args.get("include") == "project_timeline"
    with closing(get_db()) as db:
        rows = intervals(db, g.user_id, start, start + DAY_MS)
    result = summarize(rows, project_timeline=include_project_timeline)
    return jsonify(date=day.isoformat(), timezone="Asia/Shanghai", **result)


@activity_bp.get("/activity/heatmap")
@login_required
def heatmap():
    try:
        end = _date_arg("end")
        count = int(request.args.get("days", 91))
        if not 1 <= count <= 366:
            raise ValueError()
        first = end - timedelta(days=count - 1)
    except (ValueError, OverflowError):
        return jsonify(error="指定有效的结束日期和 1 至 366 天的范围"), 400
    start, stop = midnight(first), midnight(end) + DAY_MS
    with closing(get_db()) as db:
        rows = db.execute(
            """SELECT max(start_ms, ?), min(end_ms, ?) FROM activity_ranges
               WHERE user_id = ? AND end_ms > ? AND start_ms < ?""", (start, stop, g.user_id, start, stop),
        )
        totals = daily_totals(rows)
    days = [first + timedelta(days=i) for i in range(count)]
    return jsonify(timezone="Asia/Shanghai", days=[{"date": d.isoformat(), "total_ms": totals[d]} for d in days])


@activity_bp.get("/activity/week")
@login_required
def week_view():
    try:
        day = _date_arg("date")
        first = day - timedelta(days=day.weekday())
        days = [first + timedelta(days=i) for i in range(7)]
    except (ValueError, OverflowError):
        return jsonify(error="请选择有效的周报日期"), 400
    with closing(get_db()) as db:
        rows = intervals(db, g.user_id, midnight(first), midnight(days[-1]) + DAY_MS)
    summary = summarize(rows, project_days=True)
    day_rows = []
    for d in days:
        projects = summary["project_days"].get(d, [])
        day_rows.append({"date": d.isoformat(), **summary["day_totals"][d], "by_project": projects})
    return jsonify(
        start_date=first.isoformat(), end_date=days[-1].isoformat(), timezone="Asia/Shanghai",
        **{key: summary[key] for key in TIME_FIELDS},
        by_device=summary["by_device"], by_project=summary["by_project"], by_app=summary["by_app"],
        days=day_rows,
    )
