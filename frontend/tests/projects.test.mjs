import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
import { distribution, journalGroups, pendingGroups, suggestedNames } from '../activity/project-model.mjs';

const calendar = runInNewContext(readFileSync(new URL('../activity/calendar.js', import.meta.url), 'utf8') + '\nactivityCalendar');
const row = (id, start_ms, end_ms, fields = {}) => ({
    id, platform: 'android', device_id: 'phone', app: '学习通', title: 'com.course.MainActivity',
    project: '', start_ms, end_ms, ...fields,
});

test('Android class names are available only on inspection, visible headings remain intact', () => {
    for (const title of ['MainActivity', 'com.course.CourseChatActivity', 'ClientActivity', 'WebAppCommonViewer']) {
        const label = calendar.activityLabel(row('a', 0, 1, { title }));
        assert.equal(label.identifier, title);
        assert.equal(label.subtitle, '');
        assert.equal(label.title, '学习通');
    }
    for (const title of ['算法课', '第 1 章 · Android Activity', 'CampusAI', 'Data Structures']) {
        assert.equal(calendar.activityLabel(row('b', 1, 2, { title })).title, title);
    }
    assert.equal(calendar.summaryDuration(62_135), '1 分钟 2 秒');
    assert.equal(calendar.detailDuration(876), '876 毫秒');
});

test('grouping preserves source rows, does not charge gaps, and never hides a corrected title', () => {
    const rows = [row('a', 0, 876), row('b', 881, 1290, { title: 'CourseChatActivity' }),
        row('c', 1290, 1300, { corrected: true }), row('d', 1300, 1320, { title: '微积分' }),
        row('e', 1320, 1400), row('f', 3000, 3200), row('g', 3200, 3300, { device_id: 'tablet' }),
        row('h', 3300, 3400, { device_id: 'tablet', project: '高数' })];
    const groups = journalGroups(rows, calendar.activityLabel);
    assert.equal(groups.length, 7);
    assert.deepEqual(groups.at(-1).records, rows.slice(0, 2));
    assert.equal(groups.at(-1).ms, 1285);
    assert.equal(groups[0].records[0].id, 'h');
});

test('unclassified inbox distinguishes platforms, preserves single overrides and merges overlapping usage', () => {
    const groups = pendingGroups([row('a', 0, 100), row('b', 10, 25, { device_id: 'tablet' }),
        row('c', 30, 110, { platform: 'windows' }), row('d', 50, 51, { corrected: true }),
        row('e', 80, 160, { project: '算法' }), row('f', 90, 92, { platform: 'manual' })]);
    assert.equal(groups.length, 4);
    assert.deepEqual(groups.map(g => g.ms), [100, 80, 2, 1]);
    assert.deepEqual(groups.map(g => g.single), [false, false, true, true]);
    assert.deepEqual(groups[0].records.map(r => r.id), ['a', 'b']);
});

test('type and project views count each slice once, and keep simultaneous activities visible', () => {
    const study = { app: '学习通' }, coding = { app: 'Code.exe' };
    const spans = [
        { start_ms: 0, end_ms: 60, project: '算法', activities: [study, { app: '课堂派' }] },
        { start_ms: 60, end_ms: 75, project: '多项目并行', activities: [study, coding] },
        { start_ms: 75, end_ms: 122, project: '未归属', activities: [coding] },
    ];
    assert.deepEqual(distribution(spans, true).map(g => [g.name, g.ms]), [['课程学习', 60], ['编程开发', 47], ['多类并行', 15]]);
    assert.deepEqual(distribution(spans, false).map(g => [g.name, g.ms]), [['算法', 60], ['未归属', 47], ['多项目并行', 15]]);
    assert.deepEqual(suggestedNames(['网络', '计算机网络', '编程开发'], 'Code.exe', '计算机网络作业'), ['计算机网络', '网络', '编程开发']);
    assert.deepEqual(suggestedNames([], '未识别应用'), []);
});
