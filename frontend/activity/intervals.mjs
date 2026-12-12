// Dates on the timeline are Beijing calendar dates, regardless of the client time zone.
const minute = 60_000;
export const midnight = day => Date.parse(day + 'T00:00:00+08:00');
export const dayAt = ms => new Date(ms + 28_800_000).toISOString().slice(0, 10);
const clockAt = ms => new Date(ms + 28_800_000).toISOString().slice(11, 16);
export const timeFields = (start, end) => ({
    start_date: dayAt(start), start_time: clockAt(start),
    end_date: dayAt(end), end_time: clockAt(end),
});

export function defaultRange(day, now = Date.now()) {
    const start = midnight(day);
    const end = Math.min(start + 18 * 3_600_000, Math.floor(now / minute) * minute);
    const earliest = end === start ? 0 : Math.max(start, 0);
    return timeFields(Math.max(earliest, end - 30 * minute), end);
}

// Input is the day API's chronological timeline. Nested events cannot shorten coverage.
export function gapsFor(day, timeline, now = Date.now()) {
    const gaps = [];
    const beginning = Math.max(0, midnight(day));
    const cutoff = Math.min(now, midnight(day) + 86_400_000);
    let cursor = beginning;
    function append(until, before) {
        const start = Math.ceil(cursor / minute) * minute;
        const end = Math.floor(Math.min(until, cutoff) / minute) * minute;
        if (end > start) gaps.push({ start, end, before });
    }
    for (const record of timeline) {
        append(record.start_ms, record);
        cursor = Math.max(cursor, record.end_ms);
    }
    append(cutoff, null);
    return gaps;
}

export function overlapOf(record, timeline) {
    let cursor = record.start_ms;
    let overlap = 0;
    for (const other of timeline) {
        if (other === record) continue;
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
