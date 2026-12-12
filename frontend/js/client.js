// The native client owns authentication and sends API requests. Views keep only public session data.
(() => {
    const sessionKey = 'campus-client-session';
    const pending = new Map();
    const pageId = crypto.getRandomValues(new Uint32Array(2)).join('-');
    let sequence = 0;

    function receive(reply) {
        const request = pending.get(reply?.id);
        if (!request) return;
        pending.delete(reply.id);
        clearTimeout(request.timer);
        if (reply.ok) request.resolve(reply.data);
        else {
            const error = new Error(reply.error || '客户端请求失败');
            error.status = Number(reply.status) || 0;
            request.reject(error);
        }
    }
    window.campusNativeReceive = receive;
    window.chrome?.webview?.addEventListener('message', event => receive(event.data));

    function call(action, args = {}) {
        const transport = window.CampusAndroid || window.chrome?.webview;
        if (!transport) return Promise.reject(new Error('请在 CampusAI 客户端打开。'));
        const id = pageId + '-' + ++sequence;
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                pending.delete(id);
                reject(new Error('客户端请求超时，请检查服务连接后重试。'));
            }, 65000);
            pending.set(id, { resolve, reject, timer });
            try { transport.postMessage(JSON.stringify({ id, action, args })); }
            catch (error) {
                clearTimeout(timer);
                pending.delete(id);
                reject(error);
            }
        });
    }

    function session() {
        const saved = sessionStorage.getItem(sessionKey);
        return saved ? JSON.parse(saved) : null;
    }
    function save(result) {
        const previous = session();
        const sameAccount = result.user && previous?.user?.id === result.user.id && previous.server === result.server;
        const state = { platform: result.platform, server: result.server || '',
            user: sameAccount ? { ...previous.user, ...result.user } : result.user || null,
            recording: result.recording === true };
        sessionStorage.setItem(sessionKey, JSON.stringify(state));
        window.dispatchEvent(new CustomEvent('campus-session', { detail: state }));
        return state;
    }
    async function connect(server, username, password, register) {
        // URI fields on some Chinese keyboards emit full-width dots and colons.
        const address = server.trim().replace(/^(https?)[:：]\/\/([^/?#]+)/i, (_, scheme, authority) =>
            scheme + '://' + authority.replace(/[。．]/g, '.').replace(/：/g, ':'));
        return save(await call('connect', { server: address, username, password, register }));
    }
    window.campusClient = { call, session, save, connect,
        defaultServer: 'https://campusai.campus3ai.xyz/pearl',
        refresh: async () => save(await call('session')),
        setRecording: async enabled => save(await call('setRecording', { enabled })),
        logout: async () => save(await call('logout')),
    };
    window.addEventListener('campus-resume', () => {
        const previous = session();
        window.campusClient.refresh().then(current => {
            if (previous && (previous.user?.id !== current.user?.id || previous.server !== current.server)) {
                location.replace(current.user ? 'activity.html' : 'login.html');
            }
        }).catch(() => {});
    });
})();
