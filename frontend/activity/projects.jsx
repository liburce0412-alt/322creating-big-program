import React, { useEffect, useMemo, useState } from 'react';
import { distribution, displayProject, pendingGroups, purposeOf, rowKey, sourceName } from './project-model.mjs';
import ProjectField from './project-field.jsx';
import AppTile from './app-tile.jsx';

const duration = ms => ms > 0 && ms < 1000 ? '不足 1 秒' : activityCalendar.duration(ms);
const clock = ms => new Date(ms + 28_800_000).toISOString().slice(11, 19);
const systemNames = ['未归属', '多项目并行'];

export function useDirectory(enabled, revision) {
    const [result, setResult] = useState({ projects: [], rules: [] });
    useEffect(() => {
        if (!enabled) return;
        let current = true;
        api.get('/activity/rules').then(data => {
            if (current) setResult(data);
        }).catch(error => {
            if (current) setResult({ projects: [], rules: [], error: error.message });
        });
        return () => { current = false; };
    }, [enabled, revision]);
    return result;
}

function titleExamples(records) {
    const choices = new Set();
    for (const record of records) {
        if (!record.title || record.title === record.app || activityCalendar.activityLabel(record).identifier) continue;
        choices.add(record.title);
        if (choices.size === 5) break;
    }
    return [...choices];
}

const describe = scope => scope === 'app' ? '应用默认' : scope === 'title' ? '按标题' : '只改一段';

export function Assignment({ records, directory, onSave, onCancel, rule = null, fromDetails = false, titleFor = null }) {
    const [first] = records;
    const { app, platform } = titleFor || rule || first;
    const examples = useMemo(() => titleExamples(records), [records]);
    const [scope, setScope] = useState(() => {
        if (titleFor) return 'title';
        if (rule) return rule.scope;
        if (platform === 'manual' || first.corrected) return 'single';
        if (fromDetails && (first.rule_contains || (!first.rule_id && examples.length))) return 'title';
        return 'app';
    });
    const [contains, setContains] = useState(() => rule?.contains ?? (fromDetails && first?.rule_contains || examples[0] || ''));
    const [project, setProject] = useState(() => rule?.project ?? (fromDetails && first?.project || ''));
    const [choice, setChoice] = useState('');
    const [pending, setPending] = useState(false);
    const [error, setError] = useState('');
    const row = records.find(item => rowKey(item) === choice) || records[records.length - 1];
    const keyword = scope === 'title' ? contains.trim() : '';
    const existing = scope !== 'single' && directory.rules.find(item => item.platform === platform && item.app === app
        && item.contains === keyword.toLowerCase());
    const scopes = rule || titleFor || platform === 'manual' || first.corrected ? []
        : fromDetails ? ['app', 'title'] : ['app', 'title', 'single'];

    async function save(event) {
        event.preventDefault();
        if (pending) return;
        const name = project.trim();
        if (!name || (scope === 'title' && !keyword)) return;
        setPending(true);
        setError('');
        try {
            if (scope === 'single') {
                if (platform === 'manual') await api.put('/time-records/' + row.id, { project: name });
                else await api.post('/activity/corrections', {
                    device_id: row.device_id, event_ids: row.event_ids, project: name, title: row.title,
                });
            } else {
                await api.post('/activity/rules', { app, platform, scope, contains: keyword, project: name });
            }
            onSave(scope === 'single' ? '已归入「' + name + '」' : '已保存「' + name + '」的归类规则');
        } catch (err) {
            setError(err.message);
            setPending(false);
        }
    }

    return <form className="entry-form assignment" onSubmit={save}>
        {scopes.length > 0 && <div className="assignment-scope" role="group" aria-label="归类范围">
            {scopes.map(mode => <button type="button" key={mode} aria-pressed={scope === mode}
                disabled={pending} onClick={() => { setScope(mode); setError(''); }}>{describe(mode)}</button>)}
        </div>}
        {scope === 'single' && records.length > 1 && <label>选择活动
            <select value={rowKey(row)} onChange={event => setChoice(event.target.value)}>
                {records.map(item => <option key={rowKey(item)} value={rowKey(item)}>
                    {clock(item.start_ms)} · {activityCalendar.activityLabel(item).title} · {duration(item.end_ms - item.start_ms)}
                </option>)}
            </select></label>}
        {scope === 'title' && !rule && <label>标题包含<input value={contains} onChange={event => setContains(event.target.value)}
            maxLength={1024} required placeholder="输入能区分课程的关键词" /></label>}
        {scope === 'title' && !rule && examples.length > 1 && <div className="entry-tools project-options">
            {examples.map(text => <button type="button" key={text} title={text} aria-pressed={contains === text}
                onClick={() => setContains(text)}><span>{text}</span></button>)}
        </div>}
        {scope === 'title' && !rule && !examples.length && platform === 'android' && <p className="quiet">
            当天没有可用的页面标题。可在「记录设置」中为该应用开启标题读取。
        </p>}
        <ProjectField value={project} onChange={setProject} names={directory.projects} app={app} required
            title={scope === 'single' ? row.title : keyword || examples[0]} />
        <p className="quiet">{scope === 'app' ? '用于同一平台上该应用过去和今后未归类的活动。保留已识别的项目、标题规则和单条修正。'
            : scope === 'title' ? '用于同一平台、同一应用中标题匹配的历史和后续活动。较长的关键词优先，单条修正保留。'
                : '仅修改所选记录的归属，原有标题和时间保持不变。'}</p>
        {existing && !rule && existing.project !== project.trim() &&
            <p className="quiet">保存后将替换原规则「{existing.project}」。</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions">
            <button type="submit" className="entry-primary" disabled={pending || !project.trim() || (scope === 'title' && !keyword)}>
                {pending ? '保存中…' : scope === 'single' ? '保存归属' : '保存规则'}
            </button>
            <button type="button" onClick={onCancel} disabled={pending}>取消</button>
        </div>
    </form>;
}

export function RevokeRule({ id, onSave }) {
    const [confirm, setConfirm] = useState(false);
    const [pending, setPending] = useState(false);
    const [error, setError] = useState('');
    async function revoke() {
        setPending(true);
        try {
            await api.del('/activity/rules/' + id);
            onSave('已撤回归类规则');
        } catch (err) {
            setPending(false);
            setError(err.message);
        }
    }
    if (!confirm) return <button type="button" onClick={() => setConfirm(true)}>撤回规则</button>;
    return <div className="revoke-rule">
        <p className="quiet">历史和后续记录将重新归类。单条修正会保留。</p>
        <div className="actions">
            <button type="button" disabled={pending} onClick={revoke}>确认撤回</button>
            <button type="button" disabled={pending} onClick={() => { setConfirm(false); setError(''); }}>保留</button>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
    </div>;
}

function RuleManager({ directory, timeline, onSave }) {
    const [edit, setEdit] = useState(null);
    return <section className="project-rules">
        <h2>归类规则</h2>
        {!directory.rules.length && !directory.error && <p className="quiet">
            在待归类列表或活动详情中保存规则后，可以在这里修改或撤回。
        </p>}
        {directory.rules.map(rule => <div key={rule.id} className="project-rule">
            <h3>{rule.app} <span>›</span> {rule.project}</h3>
            <p className="quiet">{sourceName(rule.platform)} · {rule.contains ? '标题含「' + rule.contains + '」' : '应用默认'}</p>
            {edit?.id === rule.id
                ? <Assignment directory={directory} rule={edit.add ? null : rule} titleFor={edit.add ? rule : null}
                    records={timeline.filter(row => row.platform === rule.platform && row.app === rule.app && !row.corrected)}
                    onSave={message => { setEdit(null); onSave(message); }} onCancel={() => setEdit(null)} />
                : <div className="actions">
                    <button type="button" onClick={() => setEdit({ id: rule.id })}>修改归属</button>
                    {rule.scope === 'app' && <button type="button" onClick={() => setEdit({ id: rule.id, add: true })}>新增标题规则</button>}
                    <RevokeRule id={rule.id} onSave={onSave} />
                </div>}
        </div>)}
    </section>;
}

// Each span is attributed once by the server, including concurrent projects.
function Portions({ group, byType }) {
    const [limit, setLimit] = useState(5);
    return <div className="portion-detail">
        {group.spans.slice(0, limit).map(span => {
            const labels = span.activities.map(activity => {
                const label = activityCalendar.activityLabel(activity);
                return label.subtitle ? label.subtitle + ' · ' + label.title : label.title;
            });
            return <div key={span.start_ms}>
                <time>{clock(span.start_ms)}</time>
                <span>{[...new Set(labels)].join(' / ')}
                    {byType && span.project !== '未归属' && <small>{span.project}</small>}</span>
                <span>{duration(span.end_ms - span.start_ms)}</span>
            </div>;
        })}
        {group.spans.length > limit && <button className="more-portions" type="button"
            onClick={() => setLimit(limit + 10)}>展开更多时段</button>}
    </div>;
}

const colors = ['#b4624c', '#c69b5c', '#a47385', '#80766c', '#ca8062', '#967a51'];

function Distribution({ spans, total, assigned }) {
    const [mode, setMode] = useState(null);
    const [open, setOpen] = useState('');
    const [expanded, setExpanded] = useState(false);
    const byType = mode ? mode === 'type' : !assigned;
    const groups = useMemo(() => distribution(spans, byType), [spans, byType]);
    const color = (group, index) => !byType && group.name === '未归属' ? '#c8bcb0' : colors[index % colors.length];
    function change(next) {
        setMode(next);
        setOpen('');
        setExpanded(false);
    }
    return <section className="project-distribution">
        <div className="board-heading">
            <h2>用时分布</h2>
            <div role="group" aria-label="用时分类方式" className="group-mode">
                <button type="button" aria-pressed={!byType} onClick={() => change('project')}>按项目</button>
                <button type="button" aria-pressed={byType} onClick={() => change('type')}>按用途</button>
            </div>
        </div>
        {!byType && !assigned ? <p className="no-projects">还没有指定项目或课程。选择下方的活动，给它一个归属。</p>
        : <>
            <div className="portion-meter" aria-hidden="true">{groups.map((group, i) =>
                <i key={group.name} style={{ width: group.ms / total * 100 + '%', background: color(group, i) }} />)}</div>
            {groups.slice(0, expanded ? groups.length : 6).map((group, i) => <div className="portion" key={group.name}>
                <button type="button" aria-expanded={open === group.name} onClick={() => setOpen(open === group.name ? '' : group.name)}>
                    <i style={{ background: color(group, i) }} />
                    <strong>{byType ? group.name : displayProject(group.name)}</strong>
                    <span>{duration(group.ms)}</span><span className="portion-arrow" aria-hidden="true">›</span>
                </button>
                {open === group.name && <Portions group={group} byType={byType} />}
            </div>)}
            {groups.length > 6 && <button type="button" className="more-portions" aria-expanded={expanded}
                onClick={() => setExpanded(!expanded)}>{expanded ? '收起' : '查看全部 ' + groups.length + ' 项'}</button>}
            <p className="quiet">{byType ? '用途按应用或补记类别自动整理，未识别的保留原名。'
                : '每个时段只计一次。不同项目同时进行的时间单独列出。'}</p>
        </>}
    </section>;
}

function Pending({ groups, directory, onSave, selected, onSelect }) {
    const [limit, setLimit] = useState(8);
    const panel = React.useRef(null);
    useEffect(() => {
        if (selected) panel.current?.scrollIntoView({ block: 'nearest' });
    }, [selected]);
    return <section className="pending-projects pearl-lens">
        <div className="board-heading"><h2>待归类</h2><span>{groups.length} 项</span></div>
        {!groups.length && <p className="quiet">当天的活动都已归类。可以在活动详情中单独修正。</p>}
        {groups.slice(0, limit).map(group => {
            const record = group.records[0];
            const { platform, app } = record;
            const label = group.single ? activityCalendar.activityLabel(record).title : app;
            const expanded = selected === group.key;
            const subtitle = [sourceName(platform), group.single ? clock(record.start_ms) : group.records.length + ' 段',
                group.single ? app !== label && app : purposeOf(app)].filter(Boolean).join(' · ');
            return <div className="pending-group" key={group.key} ref={expanded ? panel : null}>
                <button type="button" className="pending-row" aria-expanded={expanded}
                    onClick={() => onSelect(expanded ? '' : group.key)}>
                    <AppTile record={record} />
                    <span className="record-title"><strong>{label}</strong><small>{subtitle}</small></span>
                    <span className="pending-duration">{duration(group.ms)}</span>
                    <span className="assign-action">{expanded ? '收起' : '归类'}</span>
                </button>
                {expanded && <Assignment records={group.records} directory={directory}
                    onSave={message => { onSelect(''); onSave(message); }} onCancel={() => onSelect('')} />}
            </div>;
        })}
        {groups.length > limit && <button className="more-portions" type="button" onClick={() => setLimit(limit + 12)}>查看其余活动</button>}
        {groups.length > 0 && <p className="quiet">同一应用可统一归类。跨应用的重叠时间只在总计中去重。</p>}
    </section>;
}

export default function Projects({ data, directory, refresh, onTimeline }) {
    const [managing, setManaging] = useState(false);
    const [selected, setSelected] = useState('');
    const groups = useMemo(() => pendingGroups(data.timeline), [data.timeline]);
    const assigned = data.by_project.some(row => row.project !== '未归属');
    useEffect(() => {
        if (!managing && !selected) return;
        function back(event) {
            if (event.defaultPrevented || (event.type === 'keydown' && event.key !== 'Escape')) return;
            event.preventDefault();
            if (selected) setSelected('');
            else setManaging(false);
        }
        window.addEventListener('campus-back', back);
        window.addEventListener('keydown', back);
        return () => {
            window.removeEventListener('campus-back', back);
            window.removeEventListener('keydown', back);
        };
    }, [managing, selected]);
    const apps = data.by_app.length;
    const count = data.by_project.filter(row => !systemNames.includes(row.project)).length;
    const status = [apps && apps + ' 个应用', data.manual_ms && '含补记', count && count + ' 个项目或课程'].filter(Boolean);
    return <div className="project-board">
        <header className="board-heading board-summary">
            <div>{data.total_ms > 0 && <>
                <strong>{activityCalendar.summaryDuration(data.total_ms).split(/(\d+)/).map((text, i) =>
                    i % 2 ? <b key={i}>{text}</b> : text)}</strong>
                <small>去重用时 · {status.join(' · ')}</small>
            </>}</div>
            <button type="button" className="rule-toggle" aria-expanded={managing} onClick={() => { setSelected(''); setManaging(!managing); }}>
                {managing ? '返回分布' : '归类规则' + (directory.rules.length ? ' ' + directory.rules.length : '')}
            </button>
        </header>
        {directory.error && <div className="error" role="alert">归类规则读取失败。{directory.error}
            <button className="more-portions" type="button" onClick={() => refresh('')}>重试</button></div>}
        {managing ? <RuleManager directory={directory} timeline={data.timeline} onSave={refresh} />
            : !data.total_ms ? <div className="page-state">
                <h2>当天还没有可归类的活动</h2><p>记录应用或补记课程后，就能在这里查看用时。</p>
                <button type="button" className="entry-primary" onClick={onTimeline}>打开时间线</button>
            </div>
            : <div className="board-columns">
                {data.project_timeline
                    ? <Distribution spans={data.project_timeline} total={data.total_ms} assigned={assigned} />
                    : <p className="quiet" role="status">正在读取用时分布…</p>}
                <Pending groups={groups} directory={directory} onSave={refresh} selected={selected} onSelect={setSelected} />
            </div>}
    </div>;
}
