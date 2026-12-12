"""Intervals use UTC milliseconds. The campus calendar starts each day at Beijing midnight."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone


CAMPUS_ZONE = timezone(timedelta(hours=8))
DAY_MS = 86_400_000
OFFSET_MS = 8 * 3_600_000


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


def intervals(db, user_id, start, end):
    rows = db.execute(
        """SELECT id, device_id, platform, app, title, project,
                  max(start_ms, ?) AS start_ms, min(end_ms, ?) AS end_ms
           FROM activity_intervals WHERE user_id = ? AND end_ms > ? AND start_ms < ?
           ORDER BY activity_intervals.start_ms, activity_intervals.end_ms""",
        (start, end, user_id, start, end),
    )
    return resolve_projects(db, user_id, rows)


def resolve_projects(db, user_id, rows):
    rules = defaultdict(list)
    for rule in db.execute(
        """SELECT id, platform, app, needle, project FROM activity_rules WHERE user_id = ?
           ORDER BY length(needle) DESC, id DESC""", (user_id,),
    ):
        rules[(rule["platform"], rule["app"])].append(rule)
    records = []
    for row in rows:
        item = dict(row)
        title = item["title"].casefold()
        match = next((rule for rule in rules[(item["platform"], item["app"])]
                      if rule["needle"] in title), None)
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


def _daily_spans(start, end):
    while start < end:
        day = local_day(start)
        stop = min(end, midnight(day) + DAY_MS)
        yield day, stop - start
        start = stop


def daily_totals(ranges):
    totals = Counter()
    for start, end in merged_ranges(ranges):
        for day, duration in _daily_spans(start, end):
            totals[day] += duration
    return totals


def _timeline(rows):
    # Merge each device independently, even when another device sampled in between.
    devices = defaultdict(list)
    for row in sorted(rows, key=lambda r: r["start_ms"]):
        group = devices[row["device_id"]]
        if group and group[-1]["end_ms"] >= row["start_ms"] and all(
            group[-1][key] == row[key] for key in ("platform", "app", "title", "project")
        ):
            group[-1]["end_ms"] = max(group[-1]["end_ms"], row["end_ms"])
        else:
            group.append(dict(row))
    return sorted((row for group in devices.values() for row in group), key=lambda r: r["start_ms"])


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


def summarize(rows, *, project_days=False, project_timeline=False):
    # Attribute each slice once. Distinct simultaneous projects stay visibly ambiguous.
    boundaries = defaultdict(list)
    platforms = {}
    for row in rows:
        device, project = row["device_id"], row["project"]
        platforms[device] = row["platform"]
        activity = (row["platform"], row["app"], row["title"]) if project_timeline else None
        boundaries[row["start_ms"]].append((device, project, row["app"], activity, 1))
        boundaries[row["end_ms"]].append((device, project, row["app"], activity, -1))
    active_apps, app_time = Counter(), Counter()
    active_devices, active_projects = Counter(), Counter()
    device_time, project_time = Counter(), Counter()
    day_projects = defaultdict(Counter)
    active_activities, project_spans = Counter(), []
    total = overlap = previous = 0
    for instant, changes in sorted(boundaries.items()):
        span = instant - previous
        if active_devices:
            total += span
            if len(active_devices) > 1:
                overlap += span
            for device in active_devices:
                device_time[device] += span
            # 同名应用在多台设备同时出现时只累计一次。
            for app in active_apps:
                app_time[app] += span
            project = next(iter(active_projects), "未归属") if len(active_projects) <= 1 else "多项目并行"
            project_time[project] += span
            if project_days:
                for day, duration in _daily_spans(previous, instant):
                    day_projects[day][project] += duration
            if project_timeline:
                _append_project_span(project_spans, previous, instant, project, active_activities)
        for device, project, app, activity, change in changes:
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
        "total_ms": total, "overlap_ms": overlap,
        "by_device": [{"device_id": d, "platform": platforms[d], "total_ms": ms}
                      for d, ms in device_time.most_common()],
        "by_project": _project_totals(project_time),
        "by_app": [{"app": app, "total_ms": ms} for app, ms in app_time.most_common()],
        "timeline": _timeline(rows),
    }
    if project_days:
        result["project_days"] = {day: _project_totals(totals) for day, totals in day_projects.items()}
    if project_timeline:
        result["project_timeline"] = project_spans
    return result


def app_seconds(summary):
    return {row["app"]: row["total_ms"] / 1000 for row in summary["by_app"][:30]}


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
        "应用用时秒（前30，同名去重，不同应用可能重叠）": app_seconds(summary),
        "多设备同时使用分钟": round(summary["overlap_ms"] / 60_000, 1),
        "多设备同时使用秒": summary["overlap_ms"] / 1000,
        "每日分钟": {day.isoformat(): round(ms / 60_000, 1) for day, ms in sorted(totals.items())},
        "项目或课程分钟": {row["project"]: round(row["total_ms"] / 60_000, 1)
                         for row in summary["by_project"][:30]},
        "最近活动（最多二十四段）": [{
            "起止": [local_timestamp(row["start_ms"]), local_timestamp(row["end_ms"])],
            "时长秒": (row["end_ms"] - row["start_ms"]) / 1000,
            "设备": row["platform"], "应用": row["app"], "标题": row["title"], "项目": row["project"],
        } for row in summary["timeline"][-24:]],
    }
