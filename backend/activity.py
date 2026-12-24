"""Intervals use UTC milliseconds. The campus calendar starts each day at Beijing midnight."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import time


CAMPUS_ZONE = timezone(timedelta(hours=8))
DAY_MS = 86_400_000
MINUTE_MS = 60_000
OFFSET_MS = 8 * 3_600_000
TIME_FIELDS = ("total_ms", "auto_ms", "manual_ms", "manual_overlap_ms", "overlap_ms")
RESERVED_PROJECTS = frozenset(("未归属", "多项目并行"))
ANDROID_CLIENT_NAMES = ("CampusAI", "珠光记录")


def app_names(platform, app):
    """Keep old Android uploads and rule IDs intact after the 1.2 display name change."""
    if platform == "android" and app in ANDROID_CLIENT_NAMES:
        return ANDROID_CLIENT_NAMES
    return (app,)


def today():
    return datetime.now(CAMPUS_ZONE).date()


def midnight(day):
    return (day - date(1970, 1, 1)).days * DAY_MS - OFFSET_MS


def local_day(ms):
    return date(1970, 1, 1) + timedelta(days=(ms + OFFSET_MS) // DAY_MS)


def local_timestamp(ms):
    seconds, millis = divmod(ms, 1000)
    clock = datetime.fromtimestamp(seconds, CAMPUS_ZONE)
    return f"{clock:%m-%d %H:%M:%S}.{millis:03d}"


def intervals(db, user_id, start, end, *, completed_only=False):
    """Read automatic and timed manual entries in one snapshot, clipped to [start, end)."""
    if not db.in_transaction:
        db.execute("BEGIN")
    args = dict(uid=user_id, start=start, end=end, completed=completed_only)
    rows = db.execute("""
        SELECT i.id, i.device_id, i.platform, i.app, coalesce(c.title, i.title) AS title,
               coalesce(c.project, i.project) AS project, c.id IS NOT NULL AS corrected,
               max(i.start_ms, :start) AS start_ms, min(i.end_ms, :end) AS end_ms
        FROM visible_activity_intervals i LEFT JOIN activity_corrections c USING(user_id, device_id, id)
        WHERE i.user_id = :uid AND i.end_ms > :start AND i.start_ms < :end
          AND (NOT :completed OR i.end_ms <= :end)
        ORDER BY i.start_ms, i.end_ms, i.device_id, i.id
    """, args)
    records = resolve_projects(db, user_id, rows)
    records.extend(dict(row) for row in db.execute("""
        SELECT id, 'manual' AS device_id, 'manual' AS platform, category AS app,
               coalesce(nullif(description, ''), category) AS title, category, description, project,
               start_ms AS record_start_ms, end_ms AS record_end_ms,
               max(start_ms, :start) AS start_ms, min(end_ms, :end) AS end_ms
        FROM time_records
        WHERE user_id = :uid AND end_ms > :start AND start_ms < :end
          AND (NOT :completed OR end_ms <= :end)
        ORDER BY time_records.start_ms, id
    """, args))
    return records


def resolve_projects(db, user_id, rows):
    rules = defaultdict(list)
    for rule in db.execute(
        """SELECT id, platform, app, needle, project FROM activity_rules WHERE user_id = ?
           ORDER BY length(needle) DESC, id DESC""", (user_id,),
    ):
        rules[(rule["platform"], app_names(rule["platform"], rule["app"])[0])].append(rule)
    records = []
    for row in rows:
        item = dict(row)
        item["app"] = app_names(item["platform"], item["app"])[0]
        item["corrected"] = bool(item.get("corrected"))
        title = item["title"].casefold()
        # A deliberate blank project on an individual correction also overrides a matching rule.
        # An empty needle is the explicit app default, sorted last. Keep a project
        # detected by the collector unless a title-specific rule overrides it.
        match = None if item["corrected"] else next((
            rule for rule in rules.get((item["platform"], item["app"]), ())
            if rule["needle"] in title and (rule["needle"] or not item["project"])
        ), None)
        item["rule_id"] = match["id"] if match else None
        item["rule_contains"] = match["needle"] if match else ""
        if match:
            item["project"] = match["project"]
        records.append(item)
    return records


def merged_ranges(ranges):
    """Union of half-open ranges. Adjacent samples form one continuous interval."""
    merged = []
    for start, end in sorted((start, end) for start, end in ranges):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def daily_spans(start, end):
    while start < end:
        day = local_day(start)
        stop = min(end, midnight(day) + DAY_MS)
        yield day, stop - start
        start = stop


def daily_totals(ranges):
    totals = Counter()
    for start, end in merged_ranges(ranges):
        for day, duration in daily_spans(start, end):
            totals[day] += duration
    return totals


def invalidate_reports(db, user_id, days):
    """Requeue only reports touched by a content change. A late response loses its lease."""
    now = int(time.time())
    db.executemany("""
        UPDATE daily_report_jobs SET state = 'pending', sample_count = 0, attempts = 0, lease_token = NULL,
            lease_until = 0, error = '', updated_at = ?
        WHERE user_id = ? AND day = ? AND state IN ('running', 'complete')
    """, [(now, user_id, day) for day in set(days)])


def _timeline(rows):
    # Merge each device independently, even when another device sampled in between.
    timeline, latest = [], {}
    for row in sorted(rows, key=lambda r: r["start_ms"]):
        if row["platform"] == "manual":
            timeline.append(row)
            continue
        last = latest.get(row["device_id"])
        if last and last["end_ms"] >= row["start_ms"] and all(
            last.get(key) == row.get(key) for key in ("platform", "app", "title", "project", "corrected", "rule_id")
        ):
            last["end_ms"] = max(last["end_ms"], row["end_ms"])
            last["event_ids"].append(row["id"])
        else:
            latest[row["device_id"]] = dict(row, event_ids=[row["id"]])
            timeline.append(latest[row["device_id"]])
    return timeline


def _project_totals(totals):
    return [{"project": project, "total_ms": duration} for project, duration in totals.most_common()]


def _append_project_span(timeline, start, end, project, active_activities):
    activities = [{"platform": platform, "app": app, "title": title}
                  for platform, app, title in sorted(active_activities)]
    if (timeline and timeline[-1]["end_ms"] == start
            and timeline[-1]["project"] == project and timeline[-1]["activities"] == activities):
        timeline[-1]["end_ms"] = end
    else:
        timeline.append({"start_ms": start, "end_ms": end, "project": project, "activities": activities})


def _count_span(totals, span, devices, manual):
    totals["total_ms"] += span
    if devices:
        totals["auto_ms"] += span
    if len(devices) > 1:
        totals["overlap_ms"] += span
    if manual:
        totals["manual_ms"] += span
        if devices:
            totals["manual_overlap_ms"] += span


def summarize(rows, *, project_days=False, project_timeline=False):
    # Attribute each slice once. Distinct simultaneous projects stay visibly ambiguous.
    boundaries = defaultdict(list)
    platforms = {}
    for row in rows:
        device = None if row["platform"] == "manual" else row["device_id"]
        project = row["project"]
        if device is not None:
            platforms[device] = row["platform"]
        activity = (row["platform"], row["app"], row["title"]) if project_timeline else None
        boundaries[row["start_ms"]].append((device, project, row["app"], activity, 1))
        boundaries[row["end_ms"]].append((device, project, row["app"], activity, -1))
    active_apps, app_time = Counter(), Counter()
    active_devices, active_projects = Counter(), Counter()
    device_time, project_time = Counter(), Counter()
    day_projects = defaultdict(Counter)
    day_totals = defaultdict(lambda: dict.fromkeys(TIME_FIELDS, 0))
    active_activities, project_spans = Counter(), []
    totals = dict.fromkeys(TIME_FIELDS, 0)
    active_manual = previous = 0
    for instant, changes in sorted(boundaries.items()):
        span = instant - previous
        if active_devices or active_manual:
            _count_span(totals, span, active_devices, active_manual)
            for device in active_devices:
                device_time[device] += span
            # 同名应用在多台设备同时出现时只累计一次。
            for app in active_apps:
                app_time[app] += span
            project = next(iter(active_projects), "未归属") if len(active_projects) <= 1 else "多项目并行"
            project_time[project] += span
            if project_days:
                for day, duration in daily_spans(previous, instant):
                    day_projects[day][project] += duration
                    _count_span(day_totals[day], duration, active_devices, active_manual)
            if project_timeline:
                _append_project_span(project_spans, previous, instant, project, active_activities)
        for device, project, app, activity, change in changes:
            if device is None:
                active_manual += change
            else:
                active_apps[app] += change
                if not active_apps[app]:
                    del active_apps[app]
                active_devices[device] += change
                if not active_devices[device]:
                    del active_devices[device]
            if project:
                active_projects[project] += change
                if not active_projects[project]:
                    del active_projects[project]
            if activity is not None:
                active_activities[activity] += change
                if not active_activities[activity]:
                    del active_activities[activity]
        previous = instant
    result = {
        **totals,
        "by_device": [{"device_id": d, "platform": platforms[d], "total_ms": ms}
                      for d, ms in device_time.most_common()],
        "by_project": _project_totals(project_time),
        "by_app": [{"app": app, "total_ms": ms} for app, ms in app_time.most_common()],
        "timeline": _timeline(rows),
    }
    if project_days:
        result["project_days"] = {day: _project_totals(totals) for day, totals in day_projects.items()}
        result["day_totals"] = day_totals
    if project_timeline:
        result["project_timeline"] = project_spans
    return result


def app_seconds(summary):
    return {row["app"]: row["total_ms"] / 1000 for row in summary["by_app"][:30]}


def source_seconds(summary):
    return {
        "自动去重秒": summary["auto_ms"] / 1000,
        "手工时段去重秒": summary["manual_ms"] / 1000,
        "自动与手工重叠秒": summary["manual_overlap_ms"] / 1000,
    }


def duration_notes(db, user_id, first, last):
    """Undated durations are supplemental notes by logging date, never inferred intervals."""
    rows = db.execute("""
        SELECT date(created_at, '+8 hours') AS day, category, substr(description, 1, 320) AS description,
               project, duration_min, count(*) OVER () AS samples
        FROM time_records WHERE user_id = ? AND start_ms IS NULL
          AND date(created_at, '+8 hours') BETWEEN ? AND ?
        ORDER BY created_at DESC, id DESC LIMIT 30
    """, (user_id, first, last)).fetchall()
    return (rows[0]["samples"] if rows else 0,
            [{key: row[key] for key in row.keys() if key != "samples"} for row in rows])


def excerpts(timeline, limit, *, whole_day=False):
    """A long automatic log should not crowd every manual entry out of the AI context."""
    if len(timeline) <= limit:
        return timeline
    notes = [row for row in timeline if row["platform"] == "manual"]
    auto = [row for row in timeline if row["platform"] != "manual"]
    note_count = max(limit - len(auto), min(limit // 2, len(notes)))

    def choose(rows, count):
        if not count:
            return []
        if whole_day and count > 1:
            return [rows[i * (len(rows) - 1) // (count - 1)] for i in range(count)]
        return rows[-count:]

    selected = choose(notes, note_count) + choose(auto, limit - note_count)
    return sorted(selected, key=lambda row: row["start_ms"])


def activity_brief(db, user_id):
    last = today()
    first = last - timedelta(days=6)
    rows = intervals(db, user_id, midnight(first), midnight(last) + DAY_MS)
    summary = summarize(rows)
    totals = daily_totals((r["start_ms"], r["end_ms"]) for r in rows)
    return {
        "起止日期": [first.isoformat(), last.isoformat()],
        "去重分钟": round(summary["total_ms"] / 60_000, 1),
        "去重秒": summary["total_ms"] / 1000,
        **source_seconds(summary),
        "应用用时秒（前30，同名去重，不同应用可能重叠）": app_seconds(summary),
        "多设备同时使用分钟": round(summary["overlap_ms"] / 60_000, 1),
        "多设备同时使用秒": summary["overlap_ms"] / 1000,
        "每日分钟": {day.isoformat(): round(ms / 60_000, 1) for day, ms in sorted(totals.items())},
        "项目或课程分钟": {row["project"]: round(row["total_ms"] / 60_000, 1)
                         for row in summary["by_project"][:30]},
        "最近活动（最多二十四段）": [{
            "起止": [local_timestamp(row["start_ms"]), local_timestamp(row["end_ms"])],
            "时长秒": (row["end_ms"] - row["start_ms"]) / 1000,
            "设备": row["platform"], "应用": row["app"], "标题": row["title"][:1024], "项目": row["project"],
            "已修正": row.get("corrected", False),
        } for row in excerpts(summary["timeline"], 24)],
    }
