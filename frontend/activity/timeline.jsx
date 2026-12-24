import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Button, Input, SegmentedControl, Sheet } from 'glisse';
import { ManualEditor, CorrectionEditor } from './entry-editor.jsx';
import { dayAt, gapsFor, midnight, overlapOf } from './intervals.mjs';
import Records from './records.jsx';
import WeeklyReport from './weekly-report.jsx';
import Projects, { Assignment, RevokeRule, useDirectory } from './projects.jsx';
import { displayProject, journalGroups, purposeOf, rowKey, sourceName } from './project-model.mjs';
import AppTile from './app-tile.jsx';

const periods = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const dateLabel = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' });
const weekdayLabel = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', weekday: 'short' });
const tabs = [{ value: 'timeline', label: '时间线' }, { value: 'projects', label: '项目' }, { value: 'devices', label: '设备' }, { value: 'week', label: '周报' }];
const formatDuration = activityCalendar.duration;
const deviceName = platform => platform === 'manual' ? '手工补记' : platform === 'android' ? 'Android 手机' : 'Windows 电脑';
const mobileSize = window.matchMedia('(max-width: 760px)');
const glyphs = {
    manual: 'M4 16l12-12a2.83 2.83 0 0 1 4 4L8 20l-5 1 1-5Zm10-10 4 4M13 21h8',
    plus: 'M12 4v16M4 12h16',
    android: 'M7 2.5h10a1.5 1.5 0 0 1 1.5 1.5v16a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 20V4A1.5 1.5 0 0 1 7 2.5ZM11 18.5h2',
    windows: 'M4.5 4.5h15v12h-15zM2 19.5h20',
    time: 'M12 2.5a9.5 9.5 0 1 0 0 19 9.5 9.5 0 1 0 0-19ZM12 6.5v6l4 2',
    overlap: 'M9 3.5h11v11h-4M4 9h11v11H4z',
    project: 'm2.5 7.5 9.5-5 9.5 5-9.5 5zM3 12l9 5 9-5M3 16.5l9 5 9-5',
    duration: 'M5 3h14M5 21h14M7 3c0 4 1 6 5 9-4 3-5 5-5 9M17 3c0 4-1 6-5 9 4 3 5 5 5 9',
};
function Icon({ name }) {
    return <svg className={'activity-icon icon-' + name} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <path d={glyphs[name]} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>;
}

function readDay() {
    return new URL(location.href).searchParams.get('date') ?? activityCalendar.today();
}

function timeAt(ms, day) {
    return ms === Date.parse(day + 'T00:00:00+08:00') + 86400000 ? '24:00' : periods.format(ms);
}

function precisePeriod(record, day) {
    const duration = record.end_ms - record.start_ms;
    if (duration >= 60_000) return [timeAt(record.start_ms, day), timeAt(record.end_ms, day)];
    const places = duration < 1000 ? 12 : 8;
    const endOfDay = Date.parse(day + 'T00:00:00+08:00') + 86400000;
    return [record.start_ms, record.end_ms].map(ms => ms === endOfDay
        ? '24:00:00.000'.slice(0, places) : new Date(ms + 28800000).toISOString().slice(11, 11 + places));
}

function Totals({ data }) {
    const hasManual = data.manual_ms > 0;
    const stats = hasManual
        ? [['time', '自动', data.auto_ms], ['manual', '补记', data.manual_ms], ['overlap', '两者重叠', data.manual_overlap_ms]]
        : [...data.by_device.map(item => [item.platform, sourceName(item.platform), item.total_ms]),
            ...(data.by_device.length > 1 ? [['overlap', '设备重叠', data.overlap_ms]] : [])];
    return <div className="totals">
        <div className="main-total"><span>去重用时</span><strong>{activityCalendar.summaryDuration(data.total_ms).split(/(\d+)/).map((text, index) =>
            index % 2 ? <b key={index}>{text}</b> : text)}</strong></div>
        {stats.map(([icon, label, ms], i) => <div className="device-total" key={i}>
            <span><Icon name={icon} />{label}</span><strong>{activityCalendar.summaryDuration(ms)}</strong>
        </div>)}
    </div>;
}

function TimeTracks({ data, gaps, onAdd }) {
    const [fullDay, setFullDay] = useState(false);
    const origin = midnight(data.date);
    const hour = 3_600_000;
    const first = Math.floor(data.timeline[0].start_ms / hour) * hour;
    const last = Math.ceil(data.timeline.reduce((end, item) => Math.max(end, item.end_ms), first) / hour) * hour;
    const start = fullDay ? origin : first;
    const end = fullDay ? origin + 24 * hour : last;
    const position = (a, b) => ({
        left: (Math.max(a, start) - start) / (end - start) * 100 + '%',
        width: (Math.min(b, end) - Math.max(a, start)) / (end - start) * 100 + '%',
    });
    const sources = ['windows', 'android', 'manual'].filter(platform => data.timeline.some(row => row.platform === platform));
    return <figure className="tracks" aria-label="全天时间分布">
        <div className="track-board">
            {sources.map(platform => <div className="lane" key={platform}>
                <span><Icon name={platform} />{sourceName(platform)}</span>
                <div className="track">{data.timeline.filter(item => item.platform === platform).map(item =>
                    <i key={rowKey(item)} className={platform} style={position(item.start_ms, item.end_ms)} />)}</div>
            </div>)}
            <div className="track-gaps">{gaps.filter(gap => gap.end > start && gap.start < end).map(item => {
                const gap = { start: Math.max(item.start, start), end: Math.min(item.end, end) };
                const title = '补记 ' + timeAt(gap.start, data.date) + ' – ' + timeAt(gap.end, data.date);
                return <button type="button" key={gap.start} title={title} aria-label={title}
                    onClick={event => onAdd(gap, event.currentTarget)} style={position(gap.start, gap.end)} />;
            })}</div>
        </div>
        <figcaption>
            {last - first < 24 * hour && <button type="button" className="track-switch" aria-pressed={fullDay}
                onClick={() => setFullDay(!fullDay)}>{fullDay ? '聚焦' : '全天'} ↔</button>}
            {[0, 1, 2, 3, 4].map(n => <span key={n}>{timeAt(start + (end - start) * n / 4, data.date)}</span>)}
        </figcaption>
    </figure>;
}

function JournalRow({ record, day, selected, onSelect }) {
    const label = activityCalendar.activityLabel(record);
    const duration = record.end_ms - record.start_ms;
    const times = precisePeriod(record, day);
    const subtitle = [record.platform === 'manual' && '补记', record.corrected && '已修正',
        label.subtitle, record.project].filter(Boolean).join(' · ');
    return <button type="button" className={'journal-row ' + record.platform} aria-pressed={selected}
        onClick={event => onSelect(rowKey(record), event.currentTarget)}>
        <AppTile record={record} />
        <span className="period" title={times.join(' – ')}>{duration < 60000 ? times[0].slice(0, 8)
            : <>{times[0]}<span> – {times[1]}</span></>}</span>
        <span className="record-title"><strong>{label.title}</strong>
            <small>{subtitle || purposeOf(record.app) || deviceName(record.platform)}</small></span>
        <span className="row-platform" title={deviceName(record.platform)}>{duration < 1000 ? '不足 1 秒' : formatDuration(duration)}<Icon name={record.platform} />
            <span className="sr-only">{deviceName(record.platform)}</span></span>
    </button>;
}

function JournalGroup({ group, day, selectedId, onSelect }) {
    const [expanded, setExpanded] = useState(false);
    const first = group.records[0];
    const render = record => <JournalRow key={rowKey(record)} record={record} day={day}
        selected={rowKey(record) === selectedId} onSelect={onSelect} />;
    if (group.records.length === 1) return render(first);
    return <div className="journal-group">
        <button type="button" className="journal-row" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            <AppTile record={first} />
            <span className="period">{precisePeriod(first, day)[0].slice(0, 8)}</span>
            <span className="record-title"><strong>{first.app}</strong>
                <small>{[first.project || purposeOf(first.app), group.records.length + ' 段', expanded ? '收起' : '展开'].filter(Boolean).join(' · ')}</small>
            </span>
            <span className="row-platform">{group.ms < 1000 ? '不足 1 秒' : formatDuration(group.ms)}<Icon name="android" /></span>
        </button>
        {expanded && <div className="group-records">{group.records.slice().reverse().map(render)}</div>}
    </div>;
}

function ActivityList({ data, groups, gaps, app, onApp, selectedId, onSelect, onAdd }) {
    const [limit, setLimit] = useState(60);
    const gapsAfter = new Map(gaps.map(gap => [gap.before, gap]));
    return <section className="journal"><header><h2>活动记录</h2>
        <div className="journal-filter"><small>{groups.length} 条</small>
            <select aria-label="按应用筛选" value={app} onChange={event => onApp(event.target.value)}>
                <option value="">全部记录</option>
                {!!data.manual_ms && <option value=":manual:">仅补记</option>}
                {data.by_app.map(item => <option value={item.app} key={item.app}>{item.app} · {formatDuration(item.total_ms)}</option>)}
            </select>
        </div></header>
        {groups.slice(0, limit).map(group => {
            const record = group.records[0];
            const gap = !app && gapsAfter.get(record);
            return <React.Fragment key={rowKey(record)}>
                <JournalGroup group={group} day={data.date} selectedId={selectedId} onSelect={onSelect} />
                {gap && record !== data.timeline[0] && <button className="inline-gap" type="button" onClick={event => onAdd(gap, event.currentTarget)}>
                    <span>＋ 补记</span> {timeAt(gap.start, data.date)} – {timeAt(gap.end, data.date)}
                </button>}
            </React.Fragment>;
        })}
        {!groups.length && <button type="button" className="inline-gap" onClick={() => onApp('')}>清除筛选，查看全部记录</button>}
        {groups.length > limit && <Button className="more-activities" onClick={() => setLimit(n => n + 60)}>查看更早的记录</Button>}
    </section>;
}

function AppUsage({ rows, onApp }) {
    const [expanded, setExpanded] = useState(false);
    if (!rows?.length) return null;
    return <section className="app-usage"><h2>应用用时</h2>
        <small>同名应用跨设备去重。不同应用可能同时使用。{onApp && '选择应用可查看记录。'}</small>
        {rows.slice(0, expanded ? rows.length : 5).map(row => {
            const content = <><span>{row.app}</span><b>{formatDuration(row.total_ms)}</b>
                <span className="meter"><i className="windows" style={{width: row.total_ms / rows[0].total_ms * 100 + '%'}} /></span></>;
            return onApp ? <button className="app-rank" type="button" key={row.app} onClick={() => onApp(row.app)}>{content}</button>
                : <div className="app-rank" key={row.app}>{content}</div>;
        })}
        {rows.length > 5 && <Button aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? '收起' : '查看全部 ' + rows.length + ' 个应用'}</Button>}
    </section>;
}

function Breakdown({ data, devices = false, onClassify }) {
    const rows = devices ? data.by_device : data.by_project;
    const max = rows.reduce((high, row) => Math.max(high, row.total_ms), 0);
    return <section className="breakdown">
        <h2>{devices ? '设备用时' : '项目与课程'}</h2>
        {rows.length ? rows.map(row => <div className="break-row" key={devices ? row.device_id : row.project}>
            <div><strong>{devices ? deviceName(row.platform) : displayProject(row.project)}</strong><b>{formatDuration(row.total_ms)}</b></div>
            {devices && <small className="device-id">{row.device_id}</small>}
            <div className="meter"><i className={devices ? row.platform : 'project'} style={{ width: row.total_ms / max * 100 + '%' }} /></div>
        </div>) : <p className="quiet">{devices ? '这一天没有设备活动。' : '这一天没有项目或课程用时。'}</p>}
        {onClassify && <button className="more-portions" type="button" onClick={onClassify}>查看分布与归类规则 ›</button>}
    </section>;
}

function RuleForm({ record, refresh, directory }) {
    const [editing, setEditing] = useState(false);
    function saved(message) {
        setEditing(false);
        refresh(message);
    }
    const scope = record.rule_contains ? '标题含「' + record.rule_contains + '」' : '应用默认';
    return <div className="rule-form">
        {record.rule_id != null && <p className="quiet">当前规则 · {scope}</p>}
        {editing ? <Assignment records={[record]} fromDetails directory={directory} onSave={saved} onCancel={() => setEditing(false)} />
            : <div className="actions">
                <button type="button" onClick={() => setEditing(true)}>设置归类规则</button>
                {record.rule_id != null && <RevokeRule id={record.rule_id} onSave={saved} />}
            </div>}
    </div>;
}

function Details({ record, data, refresh, directory, onEdit }) {
    const [error, setError] = useState('');
    const [pending, setPending] = useState(false);
    const manual = record.platform === 'manual';
    const label = activityCalendar.activityLabel(record);
    const entries = [
        ['project', '项目 / 课程', record.project || '待归类'], ['time', '时间', precisePeriod(record, data.date).join(' – ')],
        ['duration', '当日时长', activityCalendar.detailDuration(record.end_ms - record.start_ms)],
        ['overlap', '与其他段重叠', activityCalendar.detailDuration(overlapOf(record, data.timeline))],
        [record.platform, '来源', deviceName(record.platform) + (record.corrected ? ' · 已修正' : '')]
    ];
    async function reset() {
        setPending(true);
        try {
            await api.post('/activity/corrections', { device_id: record.device_id, event_ids: record.event_ids, reset: true });
            refresh('已撤销修正');
        } catch (err) {
            setError(err.message);
        } finally {
            setPending(false);
        }
    }
    return <div className="details-body">
        <div className="detail-app"><AppTile record={record} className="detail-tile" />
            <div><h3>{label.title}</h3><p>{label.subtitle || deviceName(record.platform)}</p></div></div>
        <dl>{entries.map(([icon, name, value]) => <div key={name}><dt><Icon name={icon} />{name}</dt><dd>{value}</dd></div>)}</dl>
        {manual && (record.record_start_ms !== record.start_ms || record.record_end_ms !== record.end_ms)
            && <p className="overnight">跨日补记 · 全程 {formatDuration(record.record_end_ms - record.record_start_ms)}。编辑时可调整完整时段。</p>}
        <div className="actions">
            <button className="entry-primary" type="button" onClick={onEdit} disabled={pending}><Icon name="manual" />{manual ? '编辑补记' : '修正记录'}</button>
            {record.corrected && <button type="button" disabled={pending} onClick={reset}>撤销修正</button>}
        </div>
        {!manual && <>
            {!record.corrected && <RuleForm record={record} refresh={refresh} directory={directory} />}
            <details className="system-identifier"><summary>设备与页面标识</summary><code>{record.device_id}</code>
                {label.identifier && <code>{label.identifier}</code>}</details>
        </>}
        {error && <p className="error" role="alert">{error}</p>}
    </div>;
}

function App() {
    const [day, setDay] = useState(readDay);
    const [tab, setTab] = useState('timeline');
    const [editor, setEditor] = useState(null);
    const [revision, setRevision] = useState(0);
    const [result, setResult] = useState(null);
    const [selectedId, setSelectedId] = useState(undefined);
    const [app, setApp] = useState('');
    function selectApp(name) {
        setApp(name);
        setSelectedId(undefined);
        setTab('timeline');
        window.scrollTo(0, 0);
    }
    const editing = useRef(false);
    useEffect(() => { editing.current = !!editor; }, [editor]);
    const [mobile, setMobile] = useState(mobileSize.matches);
    const [notice, setNotice] = useState('');
    const lastTrigger = useRef(null);
    const panel = useRef(null);
    const today = activityCalendar.today();
    const valid = activityCalendar.isDay(day) && day >= '1970-01-01' && day <= today;
    const scope = tab === 'week' ? 'week' : 'day';
    const projectView = tab === 'projects';
    const step = scope === 'week' ? 7 : 1;
    const currentMonday = activityCalendar.shift(today, -((new Date(today).getUTCDay() + 6) % 7));
    function selectDay(next, push = true) {
        if (push && next !== day) {
            const url = new URL(location.href);
            url.searchParams.set('date', next);
            history.pushState(null, '', url);
        }
        setDay(next);
        setEditor(null);
        setApp('');
        setSelectedId(undefined);
        setNotice('');
    }
    useEffect(() => {
        const onBack = () => selectDay(readDay(), false);
        const onWidth = event => setMobile(event.matches);
        window.addEventListener('popstate', onBack);
        mobileSize.addEventListener('change', onWidth);
        return () => { window.removeEventListener('popstate', onBack); mobileSize.removeEventListener('change', onWidth); };
    }, []);
    useEffect(() => {
        if (!valid) return;
        let current = true;
        let pending = false;
        async function read(background = false) {
            if (pending) return;
            pending = true;
            try {
                const params = projectView ? { date: day, include: 'project_timeline' } : { date: day };
                const data = await api.get('/activity/' + scope, params);
                if (current) setResult({ day, scope, data });
            } catch (error) {
                if (current) setResult(previous => background && previous?.day === day && previous.scope === scope && previous.data
                    ? { ...previous, updateError: error.message }
                    : { day, scope, error: error.message });
            } finally {
                pending = false;
            }
        }
        read();
        const live = scope === 'week' ? day >= currentMonday : day === today;
        function updateVisible() {
            if (document.hidden || editing.current) return;
            const nextDay = activityCalendar.today();
            if (nextDay !== day && !new URL(location.href).searchParams.has('date')) {
                selectDay(nextDay, false);
            } else if (live) read(true);
        }
        const timer = live ? window.setInterval(updateVisible, 60000) : null;
        if (live) document.addEventListener('visibilitychange', updateVisible);
        window.addEventListener('campus-resume', updateVisible);
        window.addEventListener('campus-recording-changed', updateVisible);
        return () => {
            current = false;
            window.clearInterval(timer);
            document.removeEventListener('visibilitychange', updateVisible);
            window.removeEventListener('campus-resume', updateVisible);
            window.removeEventListener('campus-recording-changed', updateVisible);
        };
    }, [day, scope, projectView, revision, valid, today, currentMonday]);
    const activeResult = result?.day === day && result?.scope === scope ? result : null;
    const data = valid ? activeResult?.data : null;
    const groups = React.useMemo(() => journalGroups(data?.timeline || [], activityCalendar.activityLabel).filter(group => {
        const record = group.records[0];
        if (!app) return true;
        return app === ':manual:' ? record.platform === 'manual' : record.platform !== 'manual' && record.app === app;
    }), [data, app]);
    const selected = tab === 'timeline' && (selectedId != null
        ? data?.timeline.find(record => rowKey(record) === selectedId)
        : !mobile && selectedId === undefined && groups[0]?.records.length === 1 ? groups[0].records[0] : null);
    const directory = useDirectory(projectView || !!editor || !!selected, revision);
    const gaps = React.useMemo(() => data?.timeline ? gapsFor(day, data.timeline) : [], [data, day]);
    function close() {
        if (editor) {
            setEditor(null);
            if (editor.record) return;
        }
        setSelectedId(null);
        lastTrigger.current?.focus({ preventScroll: true });
    }
    const open = !!(editor || selected);
    useEffect(() => {
        if (!open) return;
        const onBack = event => {
            if (event.defaultPrevented) return;
            event.preventDefault();
            close();
        };
        const key = event => { if (!mobile && event.key === 'Escape') onBack(event); };
        window.addEventListener('campus-back', onBack);
        window.addEventListener('keydown', key);
        if (!mobile && (editor || selectedId != null)) {
            panel.current?.parentElement.scrollTo(0, 0);
            panel.current?.focus({ preventScroll: true });
        }
        return () => {
            window.removeEventListener('campus-back', onBack);
            window.removeEventListener('keydown', key);
        };
    }, [open, editor, selectedId, mobile]);
    useEffect(() => {
        if (!notice) return;
        const dismiss = () => setNotice('');
        const timeout = window.setTimeout(dismiss, 3000);
        window.addEventListener('pointerdown', dismiss, { once: true });
        window.addEventListener('keydown', dismiss, { once: true });
        return () => {
            window.clearTimeout(timeout);
            window.removeEventListener('pointerdown', dismiss);
            window.removeEventListener('keydown', dismiss);
        };
    }, [notice]);
    const refresh = message => { setNotice(message); setRevision(value => value + 1); };
    function add(gap, trigger) {
        lastTrigger.current = trigger;
        setNotice('');
        setSelectedId(null);
        setEditor({ gap });
    }
    function saved(message, record) {
        setEditor(null);
        if (record) {
            const onDay = record.start_ms < midnight(day) + 86_400_000 && record.end_ms > midnight(day);
            if (!onDay) selectDay(dayAt(record.start_ms));
            setApp('');
            setSelectedId(mobile ? null : rowKey({ device_id: 'manual', id: record.id }));
        } else if (editor.record?.platform === 'manual' || mobile) setSelectedId(null);
        refresh(message);
    }
    const shownDay = valid ? new Date(day + 'T12:00:00+08:00') : null;
    const caption = shownDay ? dateLabel.format(shownDay) + ' · ' + weekdayLabel.format(shownDay) : '日期无效';
    const compactPicker = mobile && valid && tab !== 'week';
    const timeline = tab === 'timeline';
    const canAdd = timeline && valid && data;
    const automatic = editor?.record && editor.record.platform !== 'manual';
    const panelTitle = !editor ? '活动详情' : automatic ? '修正记录' : editor.record ? '编辑补记' : '补记活动';
    const content = editor ? (automatic
        ? <CorrectionEditor record={editor.record} projectNames={directory.projects} onSave={saved} onCancel={close} />
        : <ManualEditor key={editor.gap?.start || editor.record?.id || 'new'} {...editor} data={data} projectNames={directory.projects} onSave={saved} onCancel={close} />)
        : selected && <Details key={rowKey(selected)} record={selected} data={data} directory={directory} refresh={refresh} onEdit={() => setEditor({ record: selected })} />;
    return <main className={'pearl-shell' + (canAdd ? ' split-day' : '') + (tab === 'week' ? ' showing-week' : '')}>
        <section className="date-head">{tab !== 'week' && <div><h1>{timeline ? (day === today ? '今日时间线' : '活动时间线') : tab === 'projects' ? '项目与课程' : '设备用时'}</h1>
            {compactPicker ? <label className="compact-date">{caption}<span aria-hidden="true">⌄</span>
                <input aria-label="选择日期" type="date" value={day} min="1970-01-01" max={today}
                    onChange={event => { if (activityCalendar.isDay(event.target.value)) selectDay(event.target.value); }} /></label>
                : <p title="北京时间">{caption}</p>}</div>}
            {!compactPicker && <div className="date-picker"><Button icon={<span>‹</span>} aria-label={step === 7 ? '上一周' : '前一天'} disabled={!valid || activityCalendar.shift(day, -step) < '1970-01-01'} onClick={() => selectDay(activityCalendar.shift(day, -step))} />
                <Input aria-label="选择日期" type="date" min="1970-01-01" max={today} value={valid ? day : ''} onValueChange={value => { if (activityCalendar.isDay(value)) selectDay(value); }} />
                <Button icon={<span>›</span>} aria-label={step === 7 ? '下一周' : '后一天'} disabled={!valid || day >= (step === 7 ? currentMonday : today)} onClick={() => { const next = activityCalendar.shift(day, step); selectDay(next > today ? today : next); }} />
                {day !== today && <Button className="jump-today" onClick={() => selectDay(today)}>今天</Button>}</div>}
            {compactPicker && <div className="compact-controls">
                {day !== today && <button type="button" onClick={() => selectDay(today)}>今天</button>}
                {canAdd && <AddButton onAdd={add} />}
            </div>}</section>
        <div className="view-actions">
            <nav className="view-switch" aria-label="活动视图"><SegmentedControl items={tabs} value={tab} onValueChange={value => {
                setTab(value); setEditor(null); setSelectedId(undefined); setNotice(''); window.scrollTo(0, 0);
            }} size="lg" aria-label="活动视图" /></nav>
            {!mobile && canAdd && <AddButton onAdd={add} />}
        </div>
        {notice && <p role="status" className="notice">{notice}</p>}
        {activeResult?.updateError && <p role="status" className="error">自动更新失败，当前显示上次读到的记录。{activeResult.updateError}</p>}
        {!valid ? <p role="alert" className="page-state">请选择今天或更早的有效日期。</p>
            : !data ? <div className="page-state" role="status">{activeResult?.error ? <><p>活动读取失败。{activeResult.error}</p><Button onClick={() => refresh('')}>重试</Button></> : '正在读取活动…'}</div>
            : <>{tab !== 'week' && !projectView && <Totals data={data} />}
                {tab === 'week' ? <><WeeklyReport key={data.start_date} data={data} today={today} onDay={next => { setTab('timeline'); selectDay(next); window.scrollTo(0, 0); }} />
                    <AppUsage key={data.start_date + '-apps'} rows={data.by_app} /></>
                    : projectView ? <Projects key={day} data={data} directory={directory} refresh={refresh} onTimeline={() => selectApp('')} />
                    : !timeline ? <div className="standalone"><Breakdown data={data} devices />
                        <AppUsage key={day} rows={data.by_app} onApp={selectApp} /></div>
                    : <>{data.timeline.length ? <div className="journal-column">
                        <TimeTracks key={day} data={data} gaps={gaps} onAdd={add} />
                        <ActivityList key={day + app} data={data} gaps={gaps} groups={groups} app={app}
                            onApp={name => { setSelectedId(undefined); setApp(name); }} onAdd={add}
                            selectedId={selected ? rowKey(selected) : null} onSelect={(id, trigger) => {
                                lastTrigger.current = trigger; setEditor(null); setSelectedId(id);
                            }} /></div>
                        : <div className="page-state"><h2>这一天还没有记录</h2>
                            <p>{day !== today ? '可以补上当天的课程、运动或休息。'
                                : campusClient.session()?.recording ? '正在记录。切换应用后，已完成的活动会自动同步到这里。' : '点击「开始记录」采集设备活动，也可以手动补记。'}</p>
                            <div className="actions">
                                <button className="entry-primary" type="button" onClick={event => add(null, event.currentTarget)}>记下第一段活动</button>
                                <Button onClick={() => refresh('')}>刷新记录</Button>
                            </div></div>}
                        {!mobile && <aside className="side-panel pearl-lens">{open ? <section ref={panel} tabIndex={-1} aria-label={panelTitle}>
                            <header><h2>{panelTitle}</h2><Button icon={<span>×</span>} onClick={close} aria-label={editor ? '取消编辑' : '关闭详情'} /></header>
                            {content}</section> : data.timeline.length ? <Breakdown data={data} onClassify={() => { setTab('projects'); window.scrollTo(0, 0); }} />
                                : <section className="empty-tips"><Icon name="manual" /><h2>把离开屏幕的时间也记下来</h2><p>填好起止时间，跨天会自动拆分。和设备记录重合的时间只算一次。</p>
                                    <a href="records.html">查看手工记录 ›</a></section>}</aside>}
                        {mobile && open && <Sheet open onOpenChange={value => { if (!value) close(); }} title={panelTitle} closeButton handle>
                            {content}</Sheet>}
                    </>}
            </>}
    </main>;
}

function AddButton({ onAdd }) {
    return <button type="button" className="entry-primary add-manual" aria-label="补记活动"
        onClick={event => onAdd(null, event.currentTarget)}><Icon name="plus" />补记</button>;
}

if (auth.requireLogin()) {
    const archive = document.getElementById('records-app');
    createRoot(archive || document.getElementById('activity-app')).render(archive ? <Records /> : <App />);
}
