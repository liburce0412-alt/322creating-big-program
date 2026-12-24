import React, { useEffect, useState } from 'react';
import { Sheet } from 'glisse';
import { categories, ManualEditor } from './entry-editor.jsx';
import { dayAt, timeFields } from './intervals.mjs';
import { useDirectory } from './projects.jsx';

function period(record) {
    if (record.start_ms == null) return '仅时长 · ' + record.logged_day + ' 登记';
    const fields = timeFields(record.start_ms, record.end_ms);
    return fields.start_date + ' ' + fields.start_time + ' – '
        + (fields.start_date === fields.end_date ? '' : fields.end_date + ' ') + fields.end_time;
}

const pageSize = 15;
export default function Records() {
    const [page, setPage] = useState(1);
    const [category, setCategory] = useState('');
    const [query, setQuery] = useState('');
    const [keyword, setKeyword] = useState('');
    const [editor, setEditor] = useState(null);
    const [revision, setRevision] = useState(0);
    const directory = useDirectory(!!editor, revision);
    const [result, setResult] = useState(null);
    const [notice, setNotice] = useState('');
    useEffect(() => {
        let current = true;
        async function load() {
            try {
                let records, total;
                if (keyword) {
                    const response = await api.search(keyword);
                    const matches = response.results.filter(row => !category || row.category === category);
                    records = matches.slice((page - 1) * pageSize, page * pageSize);
                    total = matches.length;
                } else {
                    ({ records, total } = await api.getTimeRecords({ page, limit: pageSize, category }));
                }
                if (!current) return;
                const pages = Math.max(1, Math.ceil(total / pageSize));
                if (page > pages) setPage(pages);
                else setResult({ records, pages });
            } catch (error) {
                if (current) setResult({ error: error.message });
            }
        }
        load();
        return () => { current = false; };
    }, [keyword, category, page, revision]);
    useEffect(() => {
        if (!editor) return;
        const onBack = event => {
            if (event.defaultPrevented) return;
            event.preventDefault();
            setEditor(null);
        };
        window.addEventListener('campus-back', onBack);
        return () => window.removeEventListener('campus-back', onBack);
    }, [editor]);

    function saved(message, record) {
        if (!editor.record) {
            setPage(1); setCategory(''); setKeyword(''); setQuery('');
        }
        setNotice({ message, day: record?.start_ms != null ? dayAt(record.start_ms) : '' });
        setEditor(null);
        setRevision(n => n + 1);
    }
    function filter(value) {
        setCategory(value); setNotice(null); setPage(1);
    }
    return <main className="pearl-shell archive">
        <header className="date-head"><div><h1>手工记录</h1><p>按登记顺序查看，点一条记录即可修改。</p></div>
            <button type="button" className="entry-primary" onClick={() => setEditor({})}>＋ 补记</button>
        </header>
        <form className="archive-search" onSubmit={event => { event.preventDefault(); filter(category); setKeyword(query.trim()); }}>
            <input type="search" aria-label="搜索手工记录" placeholder="搜索活动、项目或类别" value={query}
                onChange={event => { setQuery(event.target.value); if (!event.target.value) setKeyword(''); }} />
            <button type="submit">搜索</button>
            <select aria-label="按类别筛选" value={category} onChange={event => filter(event.target.value)}>
                <option value="">全部类别</option>
                {categories.map(name => <option key={name}>{name}</option>)}
            </select>
            <button type="button" onClick={() => setRevision(n => n + 1)}>刷新</button>
        </form>
        {notice && <p role="status" className="archive-note">{notice.message} {notice.day &&
            <a href={'activity.html?date=' + notice.day}>查看当日时间线 ›</a>}</p>}
        {!result ? <p role="status">正在读取…</p> : result.error ? <p role="alert">{result.error}</p>
            : !result.records.length ? <p className="page-state">{keyword || category ? '没有符合条件的记录。' : '暂无手工记录，点击「补记」记下第一段活动。'}</p>
            : result.records.map(row => {
                const record = { ...row, logged_day: dayAt(Date.parse(row.created_at.replace(' ', 'T') + 'Z')) };
                return <button type="button" key={row.id} className="journal-row archive-row" onClick={() => setEditor({ record })}>
                    <span className="app-tile manual" aria-hidden="true">{Array.from(row.category)[0]}</span>
                    <span className="record-title"><strong>{[row.category, row.description, row.project].filter(Boolean).join(' · ')}</strong><small>{period(record)}</small></span>
                    <span className="row-platform">{activityCalendar.duration(row.duration_min * 60_000)} ›</span>
                </button>;
            })}
        {result?.pages > 1 && <div className="actions pagination">
            <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button>
            <span>{page} / {result.pages}</span>
            <button type="button" disabled={page >= result.pages} onClick={() => setPage(page + 1)}>下一页</button>
        </div>}
        {editor && <Sheet open onOpenChange={value => { if (!value) setEditor(null); }} title={editor.record ? '编辑补记' : '补记活动'} closeButton handle>
            <ManualEditor record={editor.record} projectNames={directory.projects} onSave={saved} onCancel={() => setEditor(null)} /></Sheet>}
    </main>;
}
