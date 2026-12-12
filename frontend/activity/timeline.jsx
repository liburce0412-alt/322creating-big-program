import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Button, Input, SegmentedControl, Sheet } from 'glisse';
import WeeklyReport from './weekly-report.jsx';

const periods = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const dateLabel = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' });
const weekdayLabel = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', weekday: 'short' });
const tabs = [{ value: 'timeline', label: '时间线' }, { value: 'projects', label: '项目' }, { value: 'devices', label: '设备' }, { value: 'week', label: '周报' }];
const formatDuration = activityCalendar.duration;
const deviceName = platform => platform === 'android' ? 'Android 手机' : 'Windows 电脑';
const rowKey = record => JSON.stringify([record.device_id, record.id]);
const mobileSize = window.matchMedia('(max-width: 760px)');
const glyphs = {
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
function tileText(app) {
    return Array.from(app.split('.').filter(Boolean).pop() || app)[0];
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

function overlapOf(record, timeline) {
    let cursor = record.start_ms;
    let overlap = 0;
    for (const other of timeline) {
        if (other.device_id === record.device_id) continue;
        const start = Math.max(cursor, other.start_ms);
        const end = Math.min(record.end_ms, other.end_ms);
        if (start < end) {
            overlap += end - start;
            cursor = end;
        }
        if (cursor >= record.end_ms) break;
    }
    return overlap;
}

function Totals({ data }) {
    return <div className="totals">
        <div className="main-total"><span><Icon name="time" />去重用时</span><strong>{formatDuration(data.total_ms)}</strong></div>
        {data.by_device.map(device => <div className="device-total" key={device.device_id}>
            <span><Icon name={device.platform} />{device.platform === 'android' ? '手机' : '电脑'}</span>
            <strong>{formatDuration(device.total_ms)}</strong>
            {data.by_device.filter(item => item.platform === device.platform).length > 1 && <small>{device.device_id}</small>}
        </div>)}
        <div className="device-total"><span><Icon name="overlap" />重叠</span><strong>{formatDuration(data.overlap_ms)}</strong></div>
    </div>;
}

function TimeTracks({ data }) {
    const start = data.timeline[0].start_ms;
    const end = data.timeline.reduce((last, item) => Math.max(last, item.end_ms), start);
    return <figure className="tracks" aria-label="设备活动时间分布">
        {data.by_device.map(device => <div className="lane" key={device.device_id}>
            <span title={device.device_id}><Icon name={device.platform} />{device.platform === 'android' ? '手机' : '电脑'}</span>
            <div className="track">{data.timeline.filter(item => item.device_id === device.device_id).map(item =>
                <i key={item.id} className={device.platform} style={{ left: (item.start_ms - start) / (end - start) * 100 + '%', width: (item.end_ms - item.start_ms) / (end - start) * 100 + '%' }} />)}</div>
        </div>)}
        <figcaption><span>{timeAt(start, data.date)}</span><span>{timeAt(end, data.date)}</span></figcaption>
    </figure>;
}

function ActivityList({ data, records, app, onApp, selectedId, onSelect }) {
    const [limit, setLimit] = useState(60);
    return <section className="journal"><header><h2>活动记录</h2>
        <div className="journal-filter"><small>{records.length} 段</small>
            {!!data.by_app?.length && <select aria-label="按应用筛选" value={app} onChange={event => onApp(event.target.value)}>
                <option value="">全部应用</option>
                {data.by_app.map(item => <option value={item.app} key={item.app}>{item.app} · {formatDuration(item.total_ms)}</option>)}
            </select>}
        </div></header>
        {records.slice(0, limit).map(record => {
            const label = activityCalendar.activityLabel(record);
            const duration = record.end_ms - record.start_ms;
            const times = precisePeriod(record, data.date);
            return <button type="button" key={rowKey(record)}
            className={'journal-row ' + record.platform} aria-pressed={rowKey(record) === selectedId}
            onClick={event => onSelect(rowKey(record), event.currentTarget)}>
            <span className={'app-tile ' + record.platform} aria-hidden="true">{tileText(record.app)}</span>
            <span className="period" title={times.join(' – ')}>{duration < 60000
                ? <>{times[0].slice(0, 8)}<small>{activityCalendar.detailDuration(duration)}</small></>
                : times.join(' – ')}</span>
            <span className="record-title"><strong>{label.title}</strong><small>{label.subtitle || deviceName(record.platform)}</small></span>
            <span className="row-platform" title={deviceName(record.platform)}><Icon name={record.platform} /><span className="sr-only">{deviceName(record.platform)}</span></span>
        </button>; })}
        {records.length > limit && <Button className="more-activities" onClick={() => setLimit(n => n + 60)}>查看更早的记录</Button>}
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

function Breakdown({ data, devices = false }) {
    const rows = devices ? data.by_device : data.by_project;
    const max = rows.reduce((high, row) => Math.max(high, row.total_ms), 0);
    return <section className="breakdown">
        <h2>{devices ? '设备用时' : '项目与课程'}</h2>
        {rows.length ? rows.map(row => <div className="break-row" key={devices ? row.device_id : row.project}>
            <div><strong>{devices ? deviceName(row.platform) : row.project}</strong><b>{formatDuration(row.total_ms)}</b></div>
            {devices && <small className="device-id">{row.device_id}</small>}
            <div className="meter"><i className={devices ? row.platform : 'project'} style={{ width: row.total_ms / max * 100 + '%' }} /></div>
        </div>) : <p className="quiet">{devices ? '这一天没有设备活动。' : '这一天没有项目或课程用时。'}</p>}
    </section>;
}

function RuleForm({ record, refresh }) {
    const [editing, setEditing] = useState(false);
    const [contains, setContains] = useState(record.rule_contains || record.title);
    const [project, setProject] = useState(record.project || '');
    const [pending, setPending] = useState(false);
    const [error, setError] = useState('');
    async function write(remove) {
        setPending(true);
        setError('');
        try {
            if (remove) await api.del('/activity/rules/' + record.rule_id);
            else await api.post('/activity/rules', { platform: record.platform, app: record.app, contains: contains.trim(), project: project.trim() });
            refresh(remove ? '标题归属规则已撤回' : '标题归属规则已保存');
        } catch (err) {
            setError('归属规则更新失败。' + err.message);
            setPending(false);
        }
    }
    if (!record.title) return null;
    return <div className="rule-form">
        {editing ? <form onSubmit={event => { event.preventDefault(); write(false); }}>
            <label>标题包含<Input value={contains} onValueChange={setContains} required maxLength={1024} /></label>
            <label>项目或课程<Input value={project} onValueChange={setProject} required maxLength={256} /></label>
            <p className="quiet">规则适用于此设备平台和应用中匹配的历史及后续片段。</p>
            <div className="actions"><Button variant="filled" type="submit" loading={pending} disabled={!contains.trim() || !project.trim()}>保存规则</Button>
                <Button type="button" disabled={pending} onClick={() => setEditing(false)}>取消</Button></div>
        </form> : <div className="actions"><Button type="button" onClick={() => setEditing(true)} disabled={pending}>按标题归属</Button>
            {record.rule_id != null && <Button type="button" loading={pending} onClick={() => write(true)}>撤回此规则</Button>}</div>}
        {error && <p role="alert" className="error">{error}</p>}
    </div>;
}

function Details({ record, data, refresh }) {
    const label = activityCalendar.activityLabel(record);
    const entries = [
        ['project', '项目 / 课程', record.project || '未归属'], ['time', '时间', precisePeriod(record, data.date).join(' – ')],
        ['duration', '活动时长', activityCalendar.detailDuration(record.end_ms - record.start_ms)], ['overlap', '跨设备重叠', activityCalendar.detailDuration(overlapOf(record, data.timeline))],
        [record.platform, '设备', deviceName(record.platform)]
    ];
    return <div className="details-body">
        <div className="detail-app"><span className={'app-tile detail-tile ' + record.platform} aria-hidden="true">{tileText(record.app)}</span>
            <div><h3>{label.title}</h3><p>{label.subtitle || deviceName(record.platform)}</p></div></div>
        <dl>{entries.map(([icon, name, value]) => <div key={name}><dt><Icon name={icon} />{name}</dt><dd>{value}</dd></div>)}</dl>
        {label.identifier && <details className="system-identifier"><summary>系统页面标识</summary><code>{label.identifier}</code></details>}
        <p className="device-id">{record.device_id}</p>
        <RuleForm key={rowKey(record)} record={record} refresh={refresh} />
    </div>;
}

function App() {
    const [day, setDay] = useState(readDay);
    const [tab, setTab] = useState('timeline');
    const [revision, setRevision] = useState(0);
    const [result, setResult] = useState(null);
    const [selectedId, setSelectedId] = useState(undefined);
    const [app, setApp] = useState('');
    function selectApp(name) {
        setApp(name);
        setSelectedId(undefined);
        setTab('timeline');
    }
    const [mobile, setMobile] = useState(mobileSize.matches);
    const [notice, setNotice] = useState('');
    const lastTrigger = useRef(null);
    const panel = useRef(null);
    const today = activityCalendar.today();
    const valid = activityCalendar.isDay(day) && day >= '1970-01-01' && day <= today;
    const scope = tab === 'week' ? 'week' : 'day';
    const step = scope === 'week' ? 7 : 1;
    const currentMonday = activityCalendar.shift(today, -((new Date(today).getUTCDay() + 6) % 7));
    function selectDay(next, push = true) {
        if (push && next !== day) {
            const url = new URL(location.href);
            url.searchParams.set('date', next);
            history.pushState(null, '', url);
        }
        setDay(next);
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
                const data = await api.get('/activity/' + scope, { date: day });
                if (current) setResult({ day, scope, revision, data });
            } catch (error) {
                if (current) setResult(previous => background && previous?.day === day && previous.scope === scope && previous.data
                    ? { ...previous, updateError: error.message }
                    : { day, scope, revision, error: error.message });
            } finally {
                pending = false;
            }
        }
        read();
        const live = scope === 'week' ? day >= currentMonday : day === today;
        function updateVisible() {
            if (document.hidden) return;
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
    }, [day, scope, revision, valid, today, currentMonday]);
    const activeResult = result?.day === day && result?.scope === scope && result?.revision === revision ? result : null;
    const data = valid ? activeResult?.data : null;
    const records = React.useMemo(() => (data?.timeline || []).filter(record => !app || record.app === app).reverse(), [data, app]);
    const selected = tab === 'timeline' && (records.find(record => rowKey(record) === selectedId)
        || (!mobile && selectedId === undefined ? records[0] : null));
    function close() {
        setSelectedId(null);
        lastTrigger.current?.focus({ preventScroll: true });
    }
    useEffect(() => {
        if (!mobile || !selected) return;
        const onBack = event => { event.preventDefault(); close(); };
        window.addEventListener('campus-back', onBack);
        return () => window.removeEventListener('campus-back', onBack);
    }, [selected?.id, mobile]);
    useEffect(() => {
        if (!selected || mobile) return;
        if (selectedId != null) panel.current?.focus({ preventScroll: true });
        const key = event => { if (event.key === 'Escape') close(); };
        window.addEventListener('keydown', key);
        return () => window.removeEventListener('keydown', key);
    }, [selected?.id, selectedId, mobile]);
    const refresh = message => { setNotice(message); setRevision(value => value + 1); };
    const shownDay = valid ? new Date(day + 'T12:00:00+08:00') : null;
    const caption = shownDay ? dateLabel.format(shownDay) + ' · ' + weekdayLabel.format(shownDay) : '日期无效';
    const compactPicker = mobile && valid && tab !== 'week';
    return <main className={'pearl-shell' + (tab === 'timeline' && data?.timeline?.length ? ' split-day' : '') + (tab === 'week' ? ' showing-week' : '')}>
        <section className="date-head">{tab !== 'week' && <div><h1>{tab === 'timeline' ? (day === today ? '今日时间线' : '活动时间线') : tab === 'projects' ? '项目与课程' : '设备用时'}</h1>
            {compactPicker ? <label className="compact-date">{caption}<span aria-hidden="true">⌄</span>
                <input aria-label="选择日期" type="date" value={day} min="1970-01-01" max={today}
                    onChange={event => { if (activityCalendar.isDay(event.target.value)) selectDay(event.target.value); }} /></label>
                : <p title="北京时间">{caption}</p>}</div>}
            {!compactPicker && <div className="date-picker"><Button icon={<span>‹</span>} aria-label={step === 7 ? '上一周' : '前一天'} disabled={!valid || activityCalendar.shift(day, -step) < '1970-01-01'} onClick={() => selectDay(activityCalendar.shift(day, -step))} />
                <Input aria-label="选择日期" type="date" min="1970-01-01" max={today} value={valid ? day : ''} onValueChange={value => { if (activityCalendar.isDay(value)) selectDay(value); }} />
                <Button icon={<span>›</span>} aria-label={step === 7 ? '下一周' : '后一天'} disabled={!valid || day >= (step === 7 ? currentMonday : today)} onClick={() => { const next = activityCalendar.shift(day, step); selectDay(next > today ? today : next); }} />
                {day !== today && <Button className="jump-today" onClick={() => selectDay(today)}>今天</Button>}</div>}
            {compactPicker && day !== today && <Button className="jump-today" onClick={() => selectDay(today)}>今天</Button>}</section>
        <nav className="view-switch" aria-label="活动视图"><SegmentedControl items={tabs} value={tab} onValueChange={value => { setTab(value); setSelectedId(undefined); }} size="lg" aria-label="活动视图" /></nav>
        {notice && <p role="status" className="notice">{notice}</p>}
        {activeResult?.updateError && <p role="status" className="error">自动更新失败，当前显示上次读到的记录。{activeResult.updateError}</p>}
        {!valid ? <p role="alert" className="page-state">请选择今天或更早的有效日期。</p>
            : !data ? <div className="page-state" role="status">{activeResult?.error ? <><p>活动读取失败。{activeResult.error}</p><Button onClick={() => refresh('')}>重试</Button></> : '正在读取活动…'}</div>
            : <>{tab !== 'week' && <Totals data={data} />}
                {tab === 'week' ? <><WeeklyReport key={data.start_date} data={data} today={today} onDay={next => { setTab('timeline'); selectDay(next); }} />
                    <AppUsage key={data.start_date + '-apps'} rows={data.by_app} /></>
                    : tab !== 'timeline' ? <div className="standalone"><Breakdown data={data} devices={tab === 'devices'} />
                        {tab === 'devices' && <AppUsage key={day} rows={data.by_app} onApp={selectApp} />}</div>
                    : data.timeline.length ? <><div className="journal-column">{mobile
                        ? <details className="mobile-tracks"><summary>设备活动分布</summary><TimeTracks data={data} /></details>
                        : <TimeTracks data={data} />}
                        <ActivityList key={day + app} data={data} records={records} app={app} onApp={selectApp}
                            selectedId={selected ? rowKey(selected) : null} onSelect={(id, trigger) => { lastTrigger.current = trigger; setSelectedId(id); }} /></div>
                        {!mobile && <aside className="side-panel pearl-lens">{selected ? <section ref={panel} tabIndex={-1} aria-label="活动详情">
                            <header><h2>活动详情</h2><Button icon={<span>×</span>} onClick={close} aria-label="关闭详情" /></header>
                            <Details key={rowKey(selected)} record={selected} data={data} refresh={refresh} /></section> : <Breakdown data={data} />}</aside>}
                    </> : <div className="page-state"><h2>这一天还没有自动活动</h2><p>{day !== today ? '可以切换日期查看其他记录。'
                        : campusClient.session()?.recording ? '正在记录。切换应用或窗口后，已完成的活动会自动同步到这里。' : '点上方「开始记录」，本机活动同步后会出现在这里。'}</p>
                        <Button onClick={() => refresh('')}>刷新记录</Button></div>}
            </>}
        {mobile && selected && <Sheet open onOpenChange={open => { if (!open) close(); }} title="活动详情" closeButton handle>
            <Details key={rowKey(selected)} record={selected} data={data} refresh={refresh} /></Sheet>}
    </main>;
}

if (auth.requireLogin()) {
    createRoot(document.getElementById('activity-app')).render(<App />);
}
