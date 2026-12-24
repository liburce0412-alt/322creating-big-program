// These are broad usage labels. Only the user's rules or explicit activity
// metadata may assign a named project or course.
const purposes = new Map();
for (const [label, names] of [
    ['课程学习', ['学习通', '超星学习通', 'com.chaoxing.mobile', '中国大学MOOC', '雨课堂', '智慧树', '知到', 'U校园', '微助教', '课堂派', '慕课', '学习', '上课']],
    ['编程开发', ['Code', 'Visual Studio Code', 'VS Code', 'Cursor', 'IntelliJ IDEA', 'idea64', 'PyCharm', 'pycharm64', 'Android Studio', 'studio64', 'WebStorm', 'Visual Studio', 'devenv', 'GitHub Desktop', '编程']],
    ['文档办公', ['WPS', 'WPS Office', 'Word', 'WINWORD', 'PowerPoint', 'POWERPNT', 'Excel', 'OneNote', '腾讯文档', '飞书文档', '工作']],
    ['阅读笔记', ['微信读书', '掌阅', 'Adobe Acrobat', 'Obsidian', 'Notion', 'Kindle', '读书', '阅读']],
    ['沟通协作', ['微信', 'WeChat', 'Weixin', 'QQ', '钉钉', '飞书', '企业微信', '腾讯会议', 'Teams', '社交']],
    ['影音娱乐', ['哔哩哔哩', '抖音', '快手', '网易云音乐', 'QQ音乐', '腾讯视频', '优酷', '娱乐']],
    ['内容社区', ['爱发电', '知乎', '微博', '小红书', '豆瓣']],
    ['日程管理', ['CampusAI', '滴答清单', '日历', 'Microsoft To Do']],
    ['网页浏览', ['Chrome', 'Microsoft Edge', 'msedge', 'Firefox', '浏览器']],
]) {
    for (const name of names) purposes.set(name.toLowerCase(), label);
}

export const purposeOf = app => purposes.get(app.toLowerCase().replace(/\.exe$/, '')) || '';
export const rowKey = record => JSON.stringify([record.device_id, record.id]);
export const sourceName = platform => ({ windows: '电脑', android: '手机', manual: '补记' })[platform];
export const displayProject = name => name === '未归属' ? '待归类' : name;

// Partition the server's non-overlapping slices, so the bars add up to the day
// even when an app runs on two devices or overlaps an offline activity.
export function distribution(spans, byType) {
    const groups = new Map();
    for (const span of spans) {
        let name = span.project;
        if (byType) {
            const types = new Set(span.activities.map(({ app }) => purposeOf(app) || app));
            name = types.size > 1 ? '多类并行' : types.values().next().value;
        }
        if (!groups.has(name)) groups.set(name, { name, ms: 0, spans: [] });
        const group = groups.get(name);
        group.ms += span.end_ms - span.start_ms;
        group.spans.push(span);
    }
    return [...groups.values()].sort((a, b) => b.ms - a.ms);
}

// Same-app records offer one default per platform. Manual entries and explicit
// overrides are always individual. The day endpoint returns chronological rows.
export function pendingGroups(timeline) {
    const groups = new Map();
    for (const row of timeline) {
        if (row.project) continue;
        const single = row.platform === 'manual' || !!row.corrected;
        const key = single ? 'one:' + rowKey(row) : 'app:' + JSON.stringify([row.platform, row.app]);
        if (!groups.has(key)) groups.set(key, { key, single, records: [], ms: 0, end: 0 });
        const group = groups.get(key);
        group.records.push(row);
        group.ms += Math.max(0, row.end_ms - Math.max(group.end, row.start_ms));
        group.end = Math.max(group.end, row.end_ms);
    }
    return [...groups.values()].sort((a, b) => b.ms - a.ms);
}

export function suggestedNames(projects, app, title = '') {
    const text = title.toLowerCase();
    const matches = projects.filter(name => text.includes(name.toLowerCase())).sort((a, b) => b.length - a.length);
    return [...new Set([...matches, purposeOf(app), ...projects].filter(Boolean))];
}

// Compact only anonymous Android page transitions. Keep each original record
// selectable, and never add an unobserved gap to the displayed usage time.
export function journalGroups(rows, labelOf) {
    const groups = [];
    for (const row of rows) {
        const compact = row.platform === 'android' && !row.corrected &&
            (!row.title || row.title === row.app || labelOf(row).identifier);
        const group = groups[groups.length - 1];
        const last = group?.records[group.records.length - 1];
        if (compact && group?.compact && row.device_id === last.device_id && row.app === last.app &&
            row.project === last.project && row.start_ms >= last.end_ms && row.start_ms - last.end_ms <= 1000) {
            group.records.push(row);
            group.ms += row.end_ms - row.start_ms;
        } else {
            groups.push({ compact: !!compact, records: [row], ms: row.end_ms - row.start_ms });
        }
    }
    return groups.reverse();
}
