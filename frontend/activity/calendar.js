// 日键按北京时间生成；用 UTC 日期做加减，避免依赖浏览器时区。
const activityCalendar = {
    today() {
        return new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10);
    },
    isDay(day) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return false;
        const date = new Date(day + 'T00:00:00Z');
        return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === day;
    },
    shift(day, offset) {
        const date = new Date(day + 'T00:00:00Z');
        date.setUTCDate(date.getUTCDate() + offset);
        return date.toISOString().slice(0, 10);
    },
    duration(ms) {
        if (ms === 0) return '0 分钟';
        if (ms < 1000) return ms + ' 毫秒';
        if (ms < 60000) return Math.floor(ms / 1000) + ' 秒';
        const minutes = Math.floor(ms / 60000);
        if (minutes < 60) return minutes + ' 分钟';
        const rest = minutes % 60;
        return Math.floor(minutes / 60) + ' 小时' + (rest ? ' ' + rest + ' 分钟' : '');
    },
    summaryDuration(ms) {
        if (ms > 0 && ms < 1000) return '不足 1 秒';
        return ms >= 60000 && ms < 3600000 ? this.detailDuration(ms) : this.duration(ms);
    },
    detailDuration(ms) {
        if (ms < 1000) return this.duration(ms);
        if (ms < 60000) return (ms / 1000) + ' 秒';
        const seconds = Math.floor(ms % 60000 / 1000);
        return this.duration(ms) + (seconds ? ' ' + seconds + ' 秒' : '');
    },
    activityLabel({ app, platform, title }) {
        // Android usage events may supply a class name when no visible heading is available.
        const identifier = platform === 'android' &&
            /^(?:(?:[a-zA-Z_]\w*\.)+[A-Z][\w$]*|[A-Z][\w$]*(?:Activity|Fragment)|WebAppCommonViewer|Launcher)$/.test(title || '');
        if (identifier) return { title: app, subtitle: '', identifier: title };
        return { title: title || app, subtitle: title && title !== app ? app : '', identifier: '' };
    },
};
