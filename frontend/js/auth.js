const auth = {
    getUser() { return campusClient.session()?.user || null; },
    isLoggedIn() { return !!this.getUser(); },
    login(server, username, password) { return campusClient.connect(server, username, password, false); },
    register(server, username, password) { return campusClient.connect(server, username, password, true); },
    async logout() {
        await campusClient.logout();
        location.replace('login.html');
    },
    requireLogin() {
        if (this.isLoggedIn()) return true;
        location.replace('login.html');
        return false;
    },
    async refreshProfile(request = api.getProfile()) {
        const session = campusClient.session();
        try {
            const profile = await request;
            const current = campusClient.session();
            if (!current?.user || current.server !== session?.server || profile.user_id !== current.user.id) return this.getUser();
            const user = { ...current.user, ...profile, id: profile.user_id };
            campusClient.save({ ...current, user });
            document.dispatchEvent(new CustomEvent('campus-profile', { detail: user }));
            return user;
        } catch { return this.getUser(); }
    },
};
