import React, { useState } from 'react';
import { dayAt, defaultRange, midnight, overlapOf, timeFields } from './intervals.mjs';
import ProjectField from './project-field.jsx';

export const categories = ['上课', '运动', '用餐', '睡眠', '学习', '读书', '编程', '娱乐', '社交', '工作', '其他'];
const duration = ms => activityCalendar.detailDuration(ms);

function RangeFields({ fields, change, update, data, record, start, end }) {
    const error = rangeError(start, end);
    const today = activityCalendar.today();
    const sameDay = !error && data?.date === fields.start_date && end <= midnight(data.date) + 86_400_000;
    const overlap = sameDay && overlapOf({ start_ms: start, end_ms: end },
        data.timeline.filter(row => row.platform !== 'manual' || row.id !== record?.id));

    function startDayChanged(event) {
        const day = event.target.value;
        if (day && fields.start_date === fields.end_date) update({ start_date: day, end_date: day });
        else change(event);
    }
    return <div className="entry-range">
        {['start', 'end'].map(key => {
            const label = key === 'start' ? '开始' : '结束';
            return <div className="entry-moment" key={key}>
                <span>{label}</span>
                <input type="date" aria-label={label + '日期'} name={key + '_date'} min="1970-01-01" max={today}
                    required value={fields[key + '_date']} onChange={key === 'start' ? startDayChanged : change} />
                <input type="time" aria-label={label + '时间'} name={key + '_time'} required step="60"
                    value={fields[key + '_time']} onChange={change} />
            </div>;
        })}
        <div className="entry-tools">
            <span>北京时间</span>
            {[15, 30, 60].map(minutes => {
                const nextEnd = start + minutes * 60_000;
                return <button key={minutes} type="button" disabled={!Number.isFinite(start) || nextEnd > Date.now()}
                    aria-pressed={nextEnd === end} onClick={() => update(timeFields(start, nextEnd))}>{minutes} 分</button>;
            })}
        </div>
        <p className={error ? 'error' : 'range-summary'} aria-live="polite">
            {error || <>共 {duration(end - start)}{overlap > 0 ? ' · 与其他记录重叠 ' + duration(overlap) + '，只计一次'
                : dayAt(end - 1) !== fields.start_date ? ' · 跨日分开统计' : ''}</>}
        </p>
    </div>;
}

function rangeError(start, end) {
    if (!Number.isFinite(start) || !Number.isFinite(end)) return '请填完整起止日期和时间。';
    if (start < 0) return '开始时间过早。';
    if (end <= start) return '结束时间要晚于开始。跨夜请调整结束日期。';
    if (end > Date.now()) return '结束时间不能晚于现在。';
    return '';
}

export function ManualEditor({ record, gap, data, onSave, onCancel, projectNames }) {
    const [fields, setFields] = useState(() => {
        const start = record?.record_start_ms ?? record?.start_ms ?? gap?.start;
        const end = record?.record_end_ms ?? record?.end_ms ?? gap?.end;
        const day = data?.date || record?.logged_day || activityCalendar.today();
        return {
            ...(start != null ? timeFields(start, end) : defaultRange(day)),
            category: record?.category || '', description: record?.description || '',
            project: record?.project || '', duration_min: record?.duration_min || '',
        };
    });
    const [timed, setTimed] = useState(!record || record.start_ms != null);
    const [deleting, setDeleting] = useState(false);
    const [pending, setPending] = useState(false);
    const [error, setError] = useState('');
    function update(values) {
        setFields(old => ({ ...old, ...values }));
        setError('');
        setDeleting(false);
    }
    const change = event => update({ [event.target.name]: event.target.value });
    const start = Date.parse(fields.start_date + 'T' + fields.start_time + ':00+08:00');
    const end = Date.parse(fields.end_date + 'T' + fields.end_time + ':00+08:00');
    const valid = fields.category.trim() && (timed ? !rangeError(start, end) : Number(fields.duration_min) > 0);
    async function write(remove) {
        if (pending || (!remove && (!valid || deleting))) return;
        setPending(true);
        setError('');
        try {
            if (remove) {
                await api.deleteTimeRecord(record.id);
                onSave('补记已删除');
            } else {
                const values = { category: fields.category.trim(), description: fields.description.trim(), project: fields.project.trim(),
                    ...(timed ? { start_ms: start, end_ms: end } : { duration_min: Number(fields.duration_min) }) };
                const saved = record ? await api.put('/time-records/' + record.id, values) : await api.addTimeRecord(values);
                onSave(record ? '补记已更新' : '补记已保存', saved);
            }
        } catch (err) {
            setError((remove ? '删除失败。' : '保存失败。') + err.message);
            setPending(false);
        }
    }
    return <form className="entry-form" onSubmit={event => { event.preventDefault(); write(false); }}>
        <label>活动类别<input name="category" value={fields.category} onChange={change} placeholder="选择常用类别或自行输入" maxLength={256} required /></label>
        <div className="entry-tools">{categories.slice(0, 5).map(item =>
            <button key={item} type="button" aria-pressed={fields.category === item} onClick={() => update({ category: item })}>{item}</button>)}</div>
        {(!data && record?.start_ms == null) && <label className="timed-choice">
            <input type="checkbox" checked={timed} onChange={event => { setTimed(event.target.checked); setDeleting(false); }} />
            填写起止时间，加入时间线</label>}
        {timed ? <RangeFields {...{ fields, change, update, data, record, start, end }} /> : <>
            <label>时长（分钟）<input type="number" name="duration_min" min="1" step="1" required value={fields.duration_min} onChange={change} /></label>
            <p className="quiet">只记时长的条目保留在手工统计中，不占用时间线。</p></>}
        <label>做了什么<input name="description" value={fields.description} onChange={change} maxLength={4096} placeholder="选填，如小组讨论" /></label>
        <ProjectField value={fields.project} onChange={project => update({ project })} names={projectNames}
            app={fields.category} title={fields.description} />
        {error && <p role="alert" className="error">{error}</p>}
        {deleting ? <div className="delete-choice">
            <p>确定删除这条「{record.category}」补记？删除后无法恢复。</p>
            <div className="actions"><button type="button" className="entry-primary" disabled={pending} onClick={() => write(true)}>确认删除</button>
                <button type="button" disabled={pending} onClick={() => setDeleting(false)}>保留</button></div>
        </div> : <div className="actions">
            <button type="submit" className="entry-primary" disabled={pending || !valid}>{pending ? '保存中…' : '保存补记'}</button>
            <button type="button" disabled={pending} onClick={onCancel}>取消</button>
            {record && <button type="button" className="delete-link" disabled={pending} onClick={() => setDeleting(true)}>删除补记</button>}
        </div>}
    </form>;
}

export function CorrectionEditor({ record, onSave, onCancel, projectNames }) {
    const [title, setTitle] = useState(record.title || '');
    const [project, setProject] = useState(record.project || '');
    const [pending, setPending] = useState(false);
    const [error, setError] = useState('');
    async function submit(event) {
        event.preventDefault();
        if (pending) return;
        setPending(true);
        try {
            await api.post('/activity/corrections', { device_id: record.device_id, event_ids: record.event_ids,
                title: title.trim(), project: project.trim() });
            onSave('这段记录已修正');
        } catch (err) {
            setError('修正失败。' + err.message);
            setPending(false);
        }
    }
    return <form className="entry-form" onSubmit={submit}>
        <p className="quiet">{record.app} · {duration(record.end_ms - record.start_ms)}<br />仅修改所选活动的标题和归属，保留采集时间。</p>
        <label>活动标题<input name="title" value={title} placeholder={record.app} maxLength={1024} onChange={event => setTitle(event.target.value)} /></label>
        <ProjectField value={project} onChange={setProject} names={projectNames} app={record.app} title={title} />
        {error && <p role="alert" className="error">{error}</p>}
        <div className="actions"><button type="submit" className="entry-primary" disabled={pending}>保存修正</button>
            <button type="button" disabled={pending} onClick={onCancel}>取消</button></div>
    </form>;
}
