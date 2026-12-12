// Shared navigation and the current device's recording control.
(() => {
    const host = document.getElementById('pearl-nav');
    if (!host) return;
    const page = location.pathname.split('/').pop();
    const guest = page === 'login.html' || page === 'register.html';
    const links = [
        ['activity.html', '时间线'],
        ['ai-report.html', 'AI 洞察'],
        ['achievements.html', '成就'],
    ];
    const secondary = [
        ['dashboard.html', '账号总览'], ['records.html', '手工记录'],
        ['stats.html', '手工统计'], ['pomodoro.html', '番茄钟'],
    ];
    function link(target, label) {
        const anchor = document.createElement('a');
        anchor.href = target;
        anchor.textContent = label;
        if (page === target) anchor.setAttribute('aria-current', 'page');
        return anchor;
    }
    const nav = document.createElement('nav');
    nav.className = 'pearl-nav-inner pearl-lens';
    nav.setAttribute('aria-label', '主导航');
    const brand = link(guest ? 'login.html' : 'activity.html', 'CampusAI');
    brand.className = 'pearl-brand';
    brand.removeAttribute('aria-current');
    brand.setAttribute('aria-label', guest ? 'CampusAI · 登录' : 'CampusAI · 活动时间线');
    const mark = document.createElement('i');
    mark.className = 'pearl-brand-mark';
    mark.setAttribute('aria-hidden', 'true');
    brand.prepend(mark);
    nav.append(brand);
    const top = document.createElement('div');
    top.className = 'pearl-links';
    nav.append(top);
    host.replaceChildren(nav);
    if (guest) {
        top.append(link('login.html', '登录'), link('register.html', '注册'));
        return;
    }
    links.forEach(([url, title]) => top.append(link(url, title)));
    const more = document.createElement('details');
    more.className = 'pearl-menu';
    const trigger = document.createElement('summary');
    trigger.textContent = '更多';
    if (secondary.some(([url]) => url === page) || page === 'admin.html') trigger.className = 'selected';
    const popup = document.createElement('div');
    popup.className = 'pearl-menu-sheet';
    for (const [url, title] of [links[0], links[2]]) {
        const item = link(url, title);
        item.className = 'pearl-mobile-link';
        popup.append(item);
    }
    const settings = document.createElement('button');
    settings.type = 'button';
    settings.textContent = '记录设置';
    settings.addEventListener('click', async () => {
        more.open = false;
        try { await campusClient.call('settings'); }
        catch (error) { window.alert(error.message); }
    });
    popup.append(settings);
    secondary.forEach(([url, title]) => popup.append(link(url, title)));
    const admin = link('admin.html', '管理后台');
    popup.append(admin);
    const account = document.createElement('small');
    popup.append(account);
    function update(profile) {
        admin.hidden = !profile?.is_admin;
        account.hidden = !profile?.username;
        account.textContent = profile?.username ?? '';
    }
    update(auth.getUser());
    document.addEventListener('campus-profile', event => update(event.detail));
    const logout = document.createElement('button');
    logout.type = 'button';
    logout.textContent = '退出账号';
    logout.addEventListener('click', async () => {
        try { await auth.logout(); }
        catch (error) { window.alert(error.message); }
    });
    popup.append(logout);
    more.append(trigger, popup);
    top.append(more);
    const recorder = document.createElement('button');
    recorder.type = 'button';
    recorder.className = 'pearl-recorder pearl-lens';
    const message = document.createElement('span');
    message.className = 'pearl-record-message';
    message.setAttribute('role', 'status');
    message.hidden = true;
    host.append(recorder, message);
    function showState(session) {
        const running = session?.recording === true;
        recorder.dataset.running = String(running);
        recorder.setAttribute('aria-pressed', String(running));
        recorder.textContent = running ? '暂停记录' : '开始记录';
        recorder.title = running ? '本机正在自动记录，点击暂停' : '开启本机自动记录';
    }
    showState(campusClient.session());
    window.addEventListener('campus-session', event => showState(event.detail));
    recorder.addEventListener('click', async () => {
        recorder.disabled = true;
        message.hidden = true;
        const enable = recorder.dataset.running !== 'true';
        try {
            const state = await campusClient.setRecording(enable);
            message.textContent = state.recording === enable
                ? (enable ? '本机已开始记录' : '本机记录已暂停')
                : '请在记录设置中完成授权。';
            window.dispatchEvent(new Event('campus-recording-changed'));
        } catch (error) {
            message.textContent = error.message;
        } finally {
            recorder.disabled = false;
            message.hidden = false;
            window.clearTimeout(message.hideTimer);
            message.hideTimer = window.setTimeout(() => { message.hidden = true; }, 4500);
        }
    });
    document.addEventListener('pointerdown', event => {
        if (more.open && !more.contains(event.target)) more.open = false;
    });
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && more.open) { more.open = false; trigger.focus(); }
    });
    window.addEventListener('campus-back', event => {
        const modal = document.querySelector('dialog[id][open]');
        if (modal) { event.preventDefault(); modal.close(); }
        else if (more.open) { event.preventDefault(); more.open = false; trigger.focus(); }
    });
})();
