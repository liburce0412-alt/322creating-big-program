// Both clients use their native HTTP stack and the recorder's account.
const api = {
    async request(method, path, body = null) {
        const query = method === 'GET' && body ? new URLSearchParams(body).toString() : '';
        try {
            return await campusClient.call('request', {
                method, path: path + (query ? '?' + query : ''), body: method === 'GET' ? null : body,
            });
        } catch (error) {
            if (error.status === 401 && campusClient.session()?.user) {
                campusClient.save({ ...campusClient.session(), user: null });
                location.replace('login.html');
            }
            throw error;
        }
    },
    get(path, params) { return this.request('GET', path, params); },
    post(path, body) { return this.request('POST', path, body); },
    put(path, body) { return this.request('PUT', path, body); },
    del(path, body) { return this.request('DELETE', path, body); },
    getProfile() { return this.get('/user/profile'); },
    getAchievements() { return this.get('/user/achievements'); },
    getAllAchievements() { return this.get('/user/achievements/all'); },
    getTimeRecords(params) { return this.get('/time-records', params); },
    addTimeRecord(data) { return this.post('/time-records', data); },
    deleteTimeRecord(id) { return this.del('/time-records/' + id); },
    getTimeStats() { return this.get('/time-records/stats'); },
    completePomodoro(d) { return this.post('/pomodoro/complete', { duration_min: d }); },
    getPomodoroHistory(p, l) { return this.get('/pomodoro/history', { page: p, limit: l }); },
    getPomodoroStats() { return this.get('/pomodoro/stats'); },
    getAiModels() { return this.get('/ai/models'); },
    generateReport(model, apiKey) {
        const body = { model };
        if (apiKey) body.api_key = apiKey;
        return this.post('/ai/report', body);
    },
    getReports() { return this.get('/ai/reports'); },
    getReportDetail(id) { return this.get('/ai/reports/' + id); },
    getDailySettings(before) { return this.get('/ai/daily-settings', before ? { before } : null); },
    setDailySettings(enabled, model) { return this.put('/ai/daily-settings', { enabled, model }); },
    retryDailyReport(day) { return this.post('/ai/daily-reports/' + encodeURIComponent(day) + '/retry', {}); },
    getChatHistory() { return this.get('/ai/chat-history'); },
    sendChatMessage(model, message, apiKey) {
        const body = { model, message };
        if (apiKey) body.api_key = apiKey;
        return this.post('/ai/chat', body);
    },
    search(keyword) { return this.get('/search', { q: keyword }); },
    getAdminUsers() { return this.get('/admin/users'); },
    promoteAdmin(id) { return this.post('/admin/users/' + id + '/promote'); },
    demoteAdmin(id) { return this.post('/admin/users/' + id + '/demote'); },
    deleteUser(id) { return this.del('/admin/users/' + id); },
};
