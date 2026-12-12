"""Authenticated, replay-safe collection and cross-device views of foreground activity."""

from contextlib import closing
from datetime import date, timedelta
import time

from flask import Blueprint, g, jsonify, request
from activity import DAY_MS, daily_totals, intervals, midnight, summarize, today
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
        removed = db.execute("DELETE FROM activity_rules WHERE user_id = ? AND id = ?", (g.user_id, rule_id))
        if not removed.rowcount:
            return jsonify(error="归属规则不存在"), 404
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
            """SELECT max(start_ms, ?), min(end_ms, ?) FROM activity_intervals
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
        day_rows.append({"date": d.isoformat(), "total_ms": sum(p["total_ms"] for p in projects), "by_project": projects})
    return jsonify(
        start_date=first.isoformat(), end_date=days[-1].isoformat(), timezone="Asia/Shanghai",
        total_ms=summary["total_ms"], overlap_ms=summary["overlap_ms"],
        by_device=summary["by_device"], by_project=summary["by_project"], by_app=summary["by_app"],
        days=day_rows,
    )
