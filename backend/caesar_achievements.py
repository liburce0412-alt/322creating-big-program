"""Caesar Achievements.kt milestones, computed from completed, account-owned activity."""

from datetime import timedelta
import time

from activity import daily_totals, merged_ranges, resolve_projects


PALETTE = ("#BC715E", "#D9987E", "#DAB984", "#A78368", "#CA8F88")
# name, description, metric, target, icon, palette index, shape
MILESTONES = (
    ("第一束光", "留下第一段自动记录", "segments", 1, "eco", 0, 0),
    ("专注起航", "完成一次至少 25 分钟的番茄钟", "focus", 1, "rocket_launch", 1, 6),
    ("稳定节奏", "连续记录 7 天", "streak", 7, "local_fire_department", 3, 6),
    ("深度轨道", "累计活动 10 小时", "minutes", 600, "public", 2, 0),
    ("时间建筑师", "留下 25 段自动记录", "segments", 25, "architecture", 0, 6),
    ("完整光谱", "记录 5 个项目或课程", "projects", 5, "palette", 4, 8),
    ("百小时节点", "累计活动 100 小时", "minutes", 6000, "diamond", 3, 6),
    ("初见山峰", "累计活动 1 小时", "minutes", 60, "landscape", 1, 6),
    ("星星之火", "留下 5 段自动记录", "segments", 5, "star", 3, 0),
    ("专注巡航", "完成 10 次至少 25 分钟的番茄钟", "focus", 10, "flight", 0, 6),
    ("心流时刻", "一段连续活动达到 60 分钟", "long_session", 1, "waves", 1, 0),
    ("拾光手记", "为 10 条手工记录填写备注", "notes", 10, "edit_note", 2, 8),
    ("三色探索", "记录 3 个项目或课程", "projects", 3, "explore", 4, 0),
    ("月光旅人", "在 30 个不同日期留下记录", "days", 30, "dark_mode", 2, 6),
    ("双周坚持", "连续记录 14 天", "streak", 14, "calendar_month", 0, 8),
    ("光之收藏家", "留下 100 段自动记录", "segments", 100, "emoji_events", 3, 6),
)
UNITS = {"minutes": "分钟", "segments": "段", "streak": "天", "focus": "次",
         "projects": "项", "long_session": "次", "notes": "条", "days": "天"}


def caesar_badges(db, user_id):
    rows = resolve_projects(db, user_id, db.execute(
        "SELECT start_ms, end_ms, project, platform, app, title FROM activity_intervals WHERE user_id = ? AND end_ms <= ?",
        (user_id, time.time_ns() // 1_000_000),
    ))
    sessions = merged_ranges((r["start_ms"], r["end_ms"]) for r in rows)
    days = sorted(daily_totals(sessions))
    longest = consecutive = 0
    previous = None
    for day in days:
        consecutive = consecutive + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, consecutive)
        previous = day
    progress = {
        "minutes": sum(b - a for a, b in sessions) // 60_000,
        "segments": len(sessions), "days": len(days), "streak": longest,
        "projects": len({r["project"] for r in rows if r["project"]}),
        "long_session": sum(b - a >= 3_600_000 for a, b in sessions),
        "notes": db.execute(
            "SELECT COUNT(*) FROM time_records WHERE user_id = ? AND trim(description) <> ''", (user_id,),
        ).fetchone()[0],
        "focus": db.execute(
            "SELECT COUNT(*) FROM pomodoro_sessions WHERE user_id = ? AND duration_min >= 25", (user_id,),
        ).fetchone()[0],
    }
    return [{
        "id": icon, "name": name, "description": description, "progress": progress[metric],
        "target": target, "unit": UNITS[metric], "icon": icon, "sides": sides,
        "colors": [PALETTE[color], PALETTE[(color + 1) % len(PALETTE)]],
        "unlocked": progress[metric] >= target,
    } for name, description, metric, target, icon, color, sides in MILESTONES]
