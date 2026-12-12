// 每日分段色阶沿用 Caesar 的 240 分钟目标，周一为一周的第一行。
function initHeatmap() {
    const today = activityCalendar.today();
    const latestYear = Number(today.slice(0, 4));
    let year = latestYear;
    let request = 0;
    const weeks = document.getElementById('calendar-weeks');
    const summary = document.getElementById('calendar-summary');
    const content = document.getElementById('calendar-data');
    const retry = document.getElementById('heat-retry');
    const next = document.getElementById('year-next');
    const previous = document.getElementById('year-prev');

    async function load() {
        const version = ++request;
        const start = year + '-01-01';
        const end = year === latestYear ? today : year + '-12-31';
        const days = Math.round((Date.parse(end) - Date.parse(start)) / 86400000) + 1;
        next.disabled = year >= latestYear;
        previous.disabled = year <= 1970;
        document.getElementById('heat-year').textContent = year;
        summary.textContent = '正在读取每日用时…';
        content.hidden = true;
        retry.hidden = true;
        weeks.replaceChildren();
        try {
            const data = await api.get('/activity/heatmap', { end, days });
            if (request !== version) return;
            const values = new Map(data.days.map(day => [day.date, day.total_ms]));
            const active = data.days.filter(day => day.total_ms > 0);
            const total = active.reduce((sum, day) => sum + day.total_ms, 0);
            const leading = (new Date(start + 'T00:00:00Z').getUTCDay() + 6) % 7;
            let column;
            for (let i = -leading; ; i++) {
                const day = activityCalendar.shift(start, i);
                if (day > year + '-12-31') break;
                if ((i + leading) % 7 === 0) {
                    column = document.createElement('div');
                    column.className = 'calendar-week';
                    const month = document.createElement('span');
                    month.className = 'month-label';
                    column.append(month);
                    weeks.append(column);
                }
                if (i >= 0 && day.endsWith('-01')) column.firstChild.textContent = Number(day.slice(5, 7)) + '月';
                const known = values.has(day) && day <= today;
                const cell = document.createElement(known ? 'a' : 'span');
                cell.className = 'day-cell';
                if (i < 0) cell.classList.add('outside');
                else if (known) {
                    const ms = values.get(day);
                    const minutes = ms / 60000;
                    cell.dataset.level = !ms ? '0' : minutes < 60 ? '1' : minutes < 120 ? '2' : minutes < 240 ? '3' : '4';
                    cell.dataset.date = day;
                    cell.href = 'activity.html?date=' + day;
                    cell.title = day + ' · ' + activityCalendar.duration(ms);
                    cell.setAttribute('aria-label', cell.title);
                    cell.tabIndex = day === end ? 0 : -1;
                    if (day === today) cell.setAttribute('aria-current', 'date');
                } else {
                    cell.classList.add('future');
                    cell.title = day > today ? '未来日期' : '当日数据未返回';
                }
                column.append(cell);
            }
            summary.textContent = active.length ? '活跃 ' + active.length + ' 天 · 去重用时 ' + activityCalendar.duration(total) : '本年度还没有带起止时间的活动';
            content.hidden = false;
            const scroll = document.getElementById('calendar-scroll');
            const focus = weeks.querySelector('[tabindex="0"]');
            scroll.scrollLeft = year === latestYear && focus ? Math.max(0, focus.parentElement.offsetLeft - scroll.clientWidth + 38) : 0;
        } catch (error) {
            if (request !== version) return;
            summary.textContent = '热力图读取失败。' + error.message;
            retry.hidden = false;
        }
    }

    weeks.addEventListener('focusin', event => {
        if (!event.target.dataset.date) return;
        const old = weeks.querySelector('[tabindex="0"]');
        if (old) old.tabIndex = -1;
        event.target.tabIndex = 0;
    });
    weeks.addEventListener('keydown', event => {
        const jumps = { ArrowLeft: -7, ArrowRight: 7, ArrowUp: -1, ArrowDown: 1 };
        if (!(event.key in jumps) || !event.target.dataset.date) return;
        event.preventDefault();
        const target = activityCalendar.shift(event.target.dataset.date, jumps[event.key]);
        weeks.querySelector('[data-date="' + target + '"]')?.focus();
    });
    next.onclick = () => { year++; load(); };
    previous.onclick = () => { year--; load(); };
    retry.onclick = load;
    load();
}

const badgePaths = {
    eco: 'M5 17C3 8 10 4 20 4c0 9-4 15-12 14M4 21c2-5 6-9 11-12',
    rocket_launch: 'M9 14C10 8 15 4 21 3c-1 6-5 11-11 13Zm-2-2-4 1 3-5 5-1m1 10-1 4 5-3 1-5M7 17l-3 3',
    local_fire_department: 'M14 3c1 5-4 6-3 11-2-1-3-3-3-5-4 4-4 10 1 12 7 3 13-2 12-8-1-3-4-5-4-7 0 3-1 4-2 5',
    public: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-18 0h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18Z',
    architecture: 'M5 21 12 4l7 17M8 15c4 2 7 2 10 0M12 3v3',
    palette: 'M21 12a9 9 0 1 0-9 9c3 0 2-2 2-3-1-2 1-3 3-3 2 0 4-1 4-3ZM7 10h.1m4-4h.1m5 2h.1',
    diamond: 'M3 9 7 4h10l4 5-9 12L3 9Zm0 0h18M9 5l-2 4 5 12 5-12-2-4',
    landscape: 'm2 20 8-12 5 8 3-5 5 9Zm5-7 3 2 2-3',
    star: 'm12 3 2.8 5.8 6.4.9-4.6 4.5 1.1 6.4-5.7-3-5.7 3 1.1-6.4L3 9.7l6.2-.9Z',
    flight: 'M12 2c1 0 1 2 1 3v4l8 5v2l-8-3v5l3 2v1l-4-1-4 1v-1l3-2v-5l-8 3v-2l8-5V5c0-1 0-3 1-3Z',
    waves: 'M2 7c4-4 6 4 10 0s6 4 10 0M2 12c4-4 6 4 10 0s6 4 10 0M2 17c4-4 6 4 10 0s6 4 10 0',
    edit_note: 'M3 6h14M3 11h9M3 16h6m3 3 2-5 5-5 3 3-5 5-5 2Z',
    explore: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Zm-5-5-3 6-6 4 3-7Z',
    dark_mode: 'M19 16A8 8 0 0 1 9 4a9 9 0 1 0 10 12Z',
    calendar_month: 'M4 6h16v15H4zM4 10h16M8 3v5m8-5v5m-8 6h2m3 0h2m-7 3h2',
    emoji_events: 'M7 4h10v5a5 5 0 0 1-10 0V4Zm0 2H3v2c0 3 2 4 5 4m9-6h4v2c0 3-2 4-5 4m-4 2v5m-4 2h8'
};

function renderMilestones(badges) {
    const grid = document.getElementById('milestone-grid');
    grid.replaceChildren();
    if (!badges.length) { grid.textContent = '暂无时间成就定义'; return; }
    document.getElementById('milestone-summary').textContent = '已解锁 ' + badges.filter(b => b.unlocked).length + ' / ' + badges.length;
    for (const badge of badges) {
        const card = document.createElement('article');
        card.className = 'milestone' + (badge.unlocked ? ' unlocked' : '');
        card.style.setProperty('--first', badge.colors[0]);
        card.style.setProperty('--second', badge.colors[1]);
        card.innerHTML = '<span class="medal" aria-hidden="true"><svg viewBox="0 0 24 24"><path></path></svg></span>' +
            '<div><h3></h3><p></p><span class="badge-progress"></span></div>';
        card.querySelector('.medal').dataset.sides = badge.sides;
        card.querySelector('path').setAttribute('d', badgePaths[badge.icon] || badgePaths.star);
        card.querySelector('h3').textContent = badge.name;
        card.querySelector('p').textContent = badge.description;
        card.querySelector('.badge-progress').textContent = badge.unlocked ? '✓ 已解锁' : Math.min(badge.progress, badge.target) + ' / ' + badge.target + ' ' + badge.unit;
        grid.append(card);
    }
}
