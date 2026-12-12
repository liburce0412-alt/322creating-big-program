const pieStatus = document.getElementById('pie-status');
const categoryList = document.getElementById('category-list');
const dailyList = document.getElementById('daily-list');
const barStatus = document.getElementById('bar-status');

function renderTimeStats(stats) {
    document.getElementById('s1').textContent = stats.total_minutes ?? '—';
    document.getElementById('s2').textContent = stats.total_records ?? '—';

    const categories = stats.by_category;
    const total = categories.reduce((sum, item) => sum + item.total_min, 0);
    const chartData = categories.map(item => {
        const color = utils.categoryColor(item.category);
        const row = document.createElement('div');
        row.className = 'cat-item';
        row.innerHTML = '<div style="flex:1;"><strong></strong><div class="cat-bar"><div class="cat-bar-fill"></div></div></div>' +
            '<div style="margin-left:12px;text-align:right;"><span></span><div class="text-muted"></div></div>';
        row.querySelector('strong').textContent = item.category;
        row.querySelector('span').textContent = item.total_min + ' 分钟';
        row.querySelector('.text-muted').textContent = item.count + ' 次';
        const bar = row.querySelector('.cat-bar-fill');
        bar.style.width = (total ? item.total_min / total * 100 : 0) + '%';
        bar.style.background = color;
        categoryList.append(row);
        return { label: item.category, value: item.total_min, color };
    });
    document.getElementById('pie-chart').hidden = !chartData.length;
    pieStatus.hidden = chartData.length > 0;
    if (chartData.length) utils.drawPieChart('pie-chart', chartData);
    else pieStatus.textContent = '还没有时间记录';

    dailyList.replaceChildren();
    for (const day of stats.by_date) {
        const row = document.createElement('div');
        row.className = 'daily-item';
        const date = document.createElement('span');
        date.textContent = day.date;
        const minutes = document.createElement('span');
        minutes.textContent = day.total_min + ' 分钟';
        row.append(date, minutes);
        dailyList.append(row);
    }
    if (!stats.by_date.length) dailyList.textContent = '还没有时间记录';
}

function renderPomodoroStats(stats) {
    document.getElementById('s3').textContent = stats.total_sessions ?? '—';
    const weekly = stats.weekly_sessions.map(item => ({ label: item.date.slice(5), value: item.count }));
    const hasSessions = weekly.some(item => item.value > 0);
    document.getElementById('bar-chart').hidden = !hasSessions;
    barStatus.hidden = hasSessions;
    if (hasSessions) utils.drawBarChart('bar-chart', weekly);
    else barStatus.textContent = '近 7 天没有番茄钟记录';
}

function initStats() {
    if (!auth.requireLogin()) return;
    const profileRequest = api.getProfile();
    auth.refreshProfile(profileRequest);
    profileRequest.then(profile => {
        document.getElementById('s4').textContent = profile.level == null ? '—' : 'Lv.' + profile.level;
    }).catch(() => { document.getElementById('s4').textContent = '读取失败'; });

    api.getTimeStats().then(renderTimeStats).catch(error => {
        document.getElementById('s1').textContent = '—';
        document.getElementById('s2').textContent = '—';
        document.getElementById('pie-chart').hidden = true;
        categoryList.replaceChildren();
        pieStatus.hidden = false;
        pieStatus.textContent = '时间分配读取失败。' + error.message;
        dailyList.textContent = '每日记录读取失败。' + error.message;
    });
    api.getPomodoroStats().then(renderPomodoroStats).catch(error => {
        document.getElementById('s3').textContent = '—';
        document.getElementById('bar-chart').hidden = true;
        barStatus.hidden = false;
        barStatus.textContent = '番茄钟统计读取失败。' + error.message;
    });
}

document.addEventListener('DOMContentLoaded', initStats);
