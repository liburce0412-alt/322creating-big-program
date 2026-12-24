import React, { useEffect, useId, useRef, useState } from 'react';
import AppTile from './app-tile.jsx';
import { displayProject } from './project-model.mjs';

const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
const MOBILE_WIDTH = '(max-width: 860px)';

function dateText(date, year = false) {
    const [yyyy, mm, dd] = date.split('-').map(Number);
    return (year ? `${yyyy} 年 ` : '') + `${mm} 月 ${dd} 日`;
}

function weekday(date) {
    return WEEKDAYS[new Date(`${date}T00:00:00Z`).getUTCDay()];
}

function durationText(ms) {
    return activityCalendar.detailDuration(ms);
}

function Duration({ ms }) {
    return durationText(ms).split(/(\d+(?:\.\d+)?)/).map((part, index) => (
        index % 2 ? <b key={index}>{part}</b> : part
    ));
}

function timeText(ms, cutoff, places) {
    if (ms === cutoff) return '24:00:00.000'.slice(0, places);
    return new Date(ms + 8 * 3_600_000).toISOString().slice(11, 11 + places);
}

function chartScale(maximum) {
    if (maximum === 0 || maximum >= 60_000) return { unit: '分钟', divisor: 60_000, places: 1 };
    if (maximum >= 1000) return { unit: '秒', divisor: 1000, places: 2 };
    return { unit: '毫秒', divisor: 1, places: 0 };
}

function chartValue(ms, { divisor, places }) {
    const number = ms / divisor;
    const minimum = 10 ** -places;
    if (ms > 0 && number < minimum) return `<${minimum}`;
    return number.toLocaleString('zh-CN', { maximumFractionDigits: places });
}

function DayChart({ days, maximum, detailId, activeDate, onSelect, chartRef }) {
    const scale = chartScale(maximum);
    return <section className="project-week-chart">
        <header><h2>每日投入</h2><span>{scale.unit}</span></header>
        <div className="project-week-bars" style={{ '--day-count': days.length }} ref={chartRef}>
            {days.map(day => <button type="button" key={day.date} className="project-week-bar"
                aria-label={`${weekday(day.date)}，${dateText(day.date)}，${durationText(day.total_ms)}`}
                aria-pressed={activeDate === day.date} aria-controls={activeDate === day.date ? detailId : undefined}
                onClick={() => onSelect(day.date)}>
                <span className="project-week-plot" aria-hidden="true">
                    <span className="project-week-column" data-recorded={day.total_ms > 0}
                        style={{ height: maximum ? day.total_ms / maximum * 100 + '%' : 0 }}>
                        <span className="project-week-value">{chartValue(day.total_ms, scale)}</span>
                        {day.total_ms > 0 && <span className="project-week-fill" />}
                    </span>
                </span>
                <span className="project-week-weekday">{weekday(day.date)}</span>
            </button>)}
        </div>
    </section>;
}

function ActivitySpan({ span, cutoff, showProject }) {
    const elapsed = span.end_ms - span.start_ms;
    const places = elapsed < 1000 ? 12 : elapsed < 60_000 ? 8 : 5;
    const titles = [...new Set(span.activities.map(source => activityCalendar.activityLabel(source).title))].join(' · ');
    const apps = [...new Set(span.activities.map(source => source.app))].join(' · ');
    const platforms = [...new Set(span.activities.map(source => source.platform === 'manual' ? '补记' : source.platform === 'android' ? 'Android' : 'Windows'))].join(' · ');
    const subtitle = [titles === apps ? platforms : platforms.includes('补记') ? apps + ' · 补记' : apps, showProject ? displayProject(span.project) : ''].filter(Boolean).join(' · ');
    const source = span.activities[0];
    return <li className="project-week-record">
        <AppTile className="project-week-icon" record={source} />
        <span className="project-week-time">
            <time dateTime={new Date(span.start_ms).toISOString()}>{timeText(span.start_ms, cutoff, places)}</time>
            <span aria-hidden="true">–</span>
            <time dateTime={new Date(span.end_ms).toISOString()}>{timeText(span.end_ms, cutoff, places)}</time>
        </span>
        <span className="project-week-activity">
            <strong title={titles}>{titles}</strong>
            <span title={subtitle}>{subtitle}</span>
        </span>
        <span className="project-week-elapsed">{durationText(elapsed)}</span>
    </li>;
}

function DayDetails({ day, project, detailId, detailRef, refreshKey, onClose, onDay }) {
    const titleId = useId();
    const [result, setResult] = useState(null);
    const [retry, setRetry] = useState(0);
    useEffect(() => {
        let current = true;
        async function read() {
            try {
                const detail = await api.get('/activity/day', { date: day.date, include: 'project_timeline' });
                if (!Array.isArray(detail.project_timeline)) throw new Error('服务未返回项目明细。');
                if (current) setResult({ spans: detail.project_timeline });
            } catch (error) {
                if (current) setResult(previous => ({ ...previous, error: error.message }));
            }
        }
        read();
        return () => { current = false; };
    }, [day.date, refreshKey, retry]);
    const cutoff = Date.parse(`${day.date}T00:00:00+08:00`) + 86_400_000;
    const spans = result?.spans?.filter(span => !project || span.project === project);
    const total = spans ? spans.reduce((sum, span) => sum + span.end_ms - span.start_ms, 0) : day.total_ms;

    function openDay(event) {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        onDay(day.date);
    }

    return <aside className="project-week-detail pearl-lens" id={detailId} ref={detailRef} aria-labelledby={titleId}
        onKeyDown={event => { if (event.key === 'Escape') onClose(); }}>
        <header className="project-week-detail-head">
            <div><h2 id={titleId}>{weekday(day.date)}明细</h2><p><time dateTime={day.date}>{dateText(day.date)}</time></p></div>
            <button type="button" className="project-week-close" onClick={onClose} aria-label="关闭当天明细">×</button>
        </header>
        <p className="project-week-detail-total project-week-number"><Duration ms={total} /></p>
        {!result && <p className="project-week-state" role="status">正在读取当天明细…</p>}
        {result?.error && <div className="project-week-state project-week-error" role="status">
            <p>{spans ? '明细更新失败。' : '当天明细读取失败。'}{result.error}</p>
            <button type="button" onClick={() => { setResult(null); setRetry(value => value + 1); }}>重试</button>
        </div>}
        {spans && (spans.length > 0 ? <ul className="project-week-records" aria-label="当天活动" tabIndex={0}>
            {spans.map(span => <ActivitySpan key={span.start_ms} span={span} cutoff={cutoff} showProject={!project} />)}
        </ul> : <p className="project-week-state">当天没有{project ? `「${displayProject(project)}」的` : ''}活动记录。</p>)}
        <a className="project-week-day-link" href={`/activity.html?date=${day.date}`} onClick={openDay}>打开当日时间线 <span aria-hidden="true">›</span></a>
    </aside>;
}

export default function WeeklyReport({ data, today, onDay }) {
    const headingId = useId();
    const detailId = useId();
    const [requestedProject, setProject] = useState('');
    const [requestedDay, setDay] = useState(undefined);
    const chartRef = useRef(null);
    const detailRef = useRef(null);
    const hasProjectDays = data.days.every(day => Array.isArray(day.by_project));
    const projects = hasProjectDays ? data.by_project : [];
    const project = projects.some(item => item.project === requestedProject) ? requestedProject : '';
    const days = data.days.filter(day => day.date <= today).map(day => ({
        date: day.date,
        total_ms: project ? day.by_project.find(item => item.project === project)?.total_ms ?? 0 : day.total_ms,
    }));
    const end = days[days.length - 1]?.date || data.end_date;
    const includeYear = [data.start_date, end].some(date => date.slice(0, 4) !== today.slice(0, 4));
    const total = days.reduce((sum, day) => sum + day.total_ms, 0);
    const maximum = Math.max(0, ...days.map(day => day.total_ms));
    const activeDays = days.filter(day => day.total_ms > 0);
    const selectedDay = requestedDay === null ? null : days.find(day => day.date === requestedDay)
        || activeDays[activeDays.length - 1] || days[days.length - 1];

    function revealOnMobile() {
        if (window.matchMedia(MOBILE_WIDTH).matches) detailRef.current?.scrollIntoView({ block: 'nearest' });
    }

    useEffect(() => {
        if (requestedDay) revealOnMobile();
    }, [requestedDay]);

    function closeDetails() {
        chartRef.current?.querySelector('[aria-pressed="true"]')?.focus();
        setDay(null);
    }

    return <section className="project-week" aria-labelledby={headingId}>
        <div className="project-week-main">
            <header className="project-week-head">
                <h1 id={headingId}>项目周报</h1>
                <p>{dateText(data.start_date, includeYear)} — {dateText(end, includeYear)}</p>
            </header>
            <div className="project-week-picker">
                <select aria-label="筛选项目" value={project} onChange={event => setProject(event.target.value)} disabled={!projects.length}>
                    <option value="">全部项目</option>
                    {projects.map(item => <option key={item.project} value={item.project}>{displayProject(item.project)}</option>)}
                </select>
            </div>
            {!hasProjectDays && <p className="project-week-state" role="status">服务暂未提供按项目的每日时长。</p>}
            <div className="project-week-total">
                <span>本周累计{!project && data.manual_ms > 0 && ' · 已去重'}</span>
                <p className="project-week-number"><Duration ms={total} /></p>
            </div>
            {days.length > 0 && <DayChart days={days} maximum={maximum} activeDate={selectedDay?.date}
                chartRef={chartRef} detailId={detailId} onSelect={date => { setDay(date); if (date === requestedDay) revealOnMobile(); }} />}
            <footer className="project-week-insight">
                <div>
                    <strong>记录小结</strong>
                    {!project && data.manual_ms > 0 && <p>自动 {durationText(data.auto_ms)}，补记 {durationText(data.manual_ms)}，二者重叠 {durationText(data.manual_overlap_ms)}。</p>}
                    <p>{activeDays.length ? `本周有 ${activeDays.length} 天活动，${activeDays.filter(day => day.total_ms === maximum)
                        .map(day => weekday(day.date)).join('、')}投入最多。` : '本周还没有活动记录。'}</p>
                </div>
            </footer>
        </div>
        {selectedDay && <DayDetails key={selectedDay.date} day={selectedDay} project={project}
            detailId={detailId} detailRef={detailRef} refreshKey={data} onClose={closeDetails} onDay={onDay} />}
    </section>;
}
