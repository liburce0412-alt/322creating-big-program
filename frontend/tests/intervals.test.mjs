import test from 'node:test';
import assert from 'node:assert/strict';
import { defaultRange, gapsFor, midnight, overlapOf, timeFields } from '../activity/intervals.mjs';

const day = '2026-12-10';
const at = minutes => midnight(day) + minutes * 60000;
const row = (a, b) => ({ start_ms: at(a), end_ms: at(b) });

test('gaps skip nested rows, round inwards and stop at the current minute', () => {
    const short = row(61.75, 70);
    const records = [row(0, 40.25), row(15, 25), row(40, 57.5), short];
    assert.deepEqual(gapsFor(day, records, at(73.5)), [
        { start: at(58), end: at(61), before: short },
        { start: at(70), end: at(73), before: null },
    ]);
    assert.deepEqual(gapsFor(day, [row(0, 1440)], at(1500)), []);
});

test('overlap counts concurrent intervals once and excludes the selected record', () => {
    const selected = row(50, 80);
    const records = [row(10, 56), selected, row(51, 60), row(70, 90)];
    assert.equal(overlapOf(selected, records), 20 * 60000);
});

test('the day boundary is Beijing midnight even on a device in a different time zone', () => {
    const overnight = { start_date: '2026-12-09', start_time: '23:30', end_date: day, end_time: '00:00' };
    assert.deepEqual(timeFields(at(-30), at(0)), overnight);
    assert.deepEqual(defaultRange(day, at(0.5)), overnight);
    assert.deepEqual(defaultRange(day, at(10.5)), timeFields(at(0), at(10)));
    assert.deepEqual(defaultRange(day, at(1600)), timeFields(at(1050), at(1080)));
});
