"""Manual entries with optional, precise Beijing-calendar time ranges."""
from collections import Counter
from contextlib import closing
import time

from flask import Blueprint, request, jsonify, g

from activity import MINUTE_MS, RESERVED_PROJECTS, daily_spans, invalidate_reports
from auth import add_exp, login_required
from config import EXP_PER_RECORD
from models import get_db
from routes.pomodoro_routes import check_and_unlock_achievements

time_bp = Blueprint("time", __name__)


def _record(data, previous=None):
    if not isinstance(data, dict):
        raise ValueError("请提交一条手工记录")
    values = {}
    for name, label, limit in (("category", "类别", 256), ("description", "备注", 4096),
                               ("project", "项目", 256)):
        value = data.get(name, previous[name] if previous is not None else "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f"{label}应为不超过 {limit} 个字符的文字")
        values[name] = value.strip()
    if not values["category"]:
        raise ValueError("类别不能为空")
    if values["project"] in RESERVED_PROJECTS and (previous is None or previous["project"] != values["project"]):
        raise ValueError("这是系统统计分组，请换一个项目或课程名称")

    if "start_ms" in data or "end_ms" in data:
        start, end = data.get("start_ms"), data.get("end_ms")
        if type(start) is not int or type(end) is not int or start % MINUTE_MS or end % MINUTE_MS:
            raise ValueError("请同时填写精确到分钟的开始和结束时间")
        if not 0 <= start < end <= time.time_ns() // 1_000_000:
            raise ValueError("结束时间必须晚于开始时间，且不能超过现在")
    elif previous is not None:
        # Older clients submit duration_min even when editing only the description.
        start, end = previous["start_ms"], previous["end_ms"]
    else:
        start = end = None

    if start is not None:
        duration = (end - start) // MINUTE_MS
    else:
        duration = data.get("duration_min")
        if type(duration) is not int or not 0 < duration <= 2**31 - 1:
            raise ValueError("时长必须为正整数分钟")
    return {**values, "start_ms": start, "end_ms": end, "duration_min": duration}


def _stored(db, record_id):
    return db.execute("""
        SELECT *, date(created_at, '+8 hours') AS logged_day
        FROM time_records WHERE id = ? AND user_id = ?
    """, (record_id, g.user_id)).fetchone()


def _days(record, logged_day):
    if record["start_ms"] is None:
        return {logged_day}
    return {day.isoformat() for day, _ in daily_spans(record["start_ms"], record["end_ms"])}


@time_bp.post("/time-records")
@login_required
def add_time_record():
    try:
        record = _record(request.get_json(silent=True))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    with closing(get_db()) as db, db:
        record_id = db.execute("""
            INSERT INTO time_records(user_id, category, description, project, duration_min, start_ms, end_ms)
            VALUES (:uid, :category, :description, :project, :duration_min, :start_ms, :end_ms)
        """, {**record, "uid": g.user_id}).lastrowid
        invalidate_reports(db, g.user_id, _days(record, _stored(db, record_id)["logged_day"]))
        add_exp(g.user_id, EXP_PER_RECORD, db)
        new_achievements = check_and_unlock_achievements(g.user_id, db)
    return jsonify(id=record_id, message="记录添加成功", new_achievements=new_achievements, **record), 201


@time_bp.get("/time-records")
@login_required
def get_time_records():
    page = max(1, request.args.get("page", 1, type=int))
    limit = max(1, request.args.get("limit", 20, type=int))
    category = request.args.get("category", "").strip()
    condition = "user_id = ?"
    params = [g.user_id]
    if category:
        condition += " AND category = ?"
        params.append(category)
    with closing(get_db()) as db:
        total = db.execute(f"SELECT COUNT(*) FROM time_records WHERE {condition}", params).fetchone()[0]
        records = db.execute(f"""
            SELECT * FROM time_records WHERE {condition}
            ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?
        """, (*params, limit, (page - 1) * limit)).fetchall()
    return jsonify(total=total, page=page, limit=limit, records=[dict(row) for row in records])


@time_bp.route("/time-records/<int:record_id>", methods=["PUT", "DELETE"])
@login_required
def update_time_record(record_id):
    with closing(get_db()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old = _stored(db, record_id)
        if not old:
            return jsonify(error="记录不存在"), 404
        if request.method == "DELETE":
            db.execute("DELETE FROM time_records WHERE id = ? AND user_id = ?", (record_id, g.user_id))
            invalidate_reports(db, g.user_id, _days(old, old["logged_day"]))
            return jsonify(message="记录已删除", id=record_id)
        try:
            record = _record(request.get_json(silent=True), old)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        if any(value != old[key] for key, value in record.items()):
            db.execute("""
                UPDATE time_records
                SET category = :category, description = :description, project = :project,
                    duration_min = :duration_min, start_ms = :start_ms, end_ms = :end_ms
                WHERE id = :id AND user_id = :uid
            """, {**record, "id": record_id, "uid": g.user_id})
            days = _days(old, old["logged_day"]) | _days(record, old["logged_day"])
            invalidate_reports(db, g.user_id, days)
        return jsonify(message="记录已更新", id=record_id, **record)


@time_bp.get("/time-records/stats")
@login_required
def get_time_stats():
    # This is the manual log ledger. Mixed, deduplicated elapsed time lives under /activity.
    with closing(get_db()) as db:
        db.execute("BEGIN")
        categories = db.execute("""
            SELECT category, SUM(duration_min) AS total_min, COUNT(*) AS count
            FROM time_records WHERE user_id = ?
            GROUP BY category ORDER BY total_min DESC, category
        """, (g.user_id,)).fetchall()
        days = Counter()
        for row in db.execute("""
            SELECT date(created_at, '+8 hours') AS logged_day, duration_min, start_ms, end_ms
            FROM time_records WHERE user_id = ?
        """, (g.user_id,)):
            if row["start_ms"] is None:
                days[row["logged_day"]] += row["duration_min"]
            else:
                for day, ms in daily_spans(row["start_ms"], row["end_ms"]):
                    days[day.isoformat()] += ms // MINUTE_MS
    return jsonify(
        total_minutes=sum(row["total_min"] for row in categories),
        total_records=sum(row["count"] for row in categories),
        by_category=[dict(row) for row in categories],
        by_date=[{"date": day, "total_min": days[day]} for day in sorted(days, reverse=True)[:30]],
    )
