// Caesar's GLES2 material uses the same scene behind the page and inside the lens.
// The WebGL canvas covers only the orb. DOM text and controls remain interactive.
(() => {
    const canvas = document.querySelector('canvas.caesar-orb');
    if (!canvas) return;
    const assets = new URL('../assets/', document.currentScript.src);
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const scene = new Image();
    scene.src = new URL('pearl-scene.webp', assets);

    async function mount() {
        const [response] = await Promise.all([
            fetch(new URL('caesar-orb.frag', assets)),
            scene.decode(),
        ]);
        if (!response.ok) throw new Error('无法加载玻璃球材质');
        const fragment = await response.text();
        const gl = canvas.getContext('webgl', { alpha: true, premultipliedAlpha: false, depth: false, antialias: false });
        if (!gl) return;
        const program = gl.createProgram();
        function attach(type, source) {
            const shader = gl.createShader(type);
            gl.shaderSource(shader, source);
            gl.compileShader(shader);
            gl.attachShader(program, shader);
            gl.deleteShader(shader);
        }
        attach(gl.VERTEX_SHADER, 'attribute vec2 aPosition; void main(){gl_Position=vec4(aPosition,0.,1.);}');
        attach(gl.FRAGMENT_SHADER, fragment);
        gl.linkProgram(program);
        if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return;
        gl.useProgram(program);
        const buffer = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1, 1,-1, -1,1, 1,1]), gl.STATIC_DRAW);
        const position = gl.getAttribLocation(program, 'aPosition');
        gl.enableVertexAttribArray(position);
        gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
        const texture = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, texture);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, scene);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        const uniforms = {};
        for (const name of ['uTime', 'uActivity', 'uRegion', 'uHero', 'uCanvasOrigin', 'uSurfaceSize']) {
            uniforms[name] = gl.getUniformLocation(program, name);
        }
        const targets = { thinking: 0.6, responding: 0.8, speaking: 1 };
        let activity = 0, seconds = 0, previous = 0, frame = 0, visible = false;

        function draw(now) {
            frame = 0;
            if (!visible || document.hidden || gl.isContextLost()) return;
            const rect = canvas.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) return;
            const ratio = Math.min(2, window.devicePixelRatio || 1);
            const width = Math.max(1, Math.round(rect.width * ratio));
            const height = Math.max(1, Math.round(rect.height * ratio));
            if (width !== canvas.width || height !== canvas.height) {
                canvas.width = width;
                canvas.height = height;
            }
            const delta = previous ? Math.min((now - previous) / 1000, 0.1) : 0;
            previous = now;
            if (!motion.matches) seconds += delta;
            activity += ((targets[canvas.dataset.mode] || 0) - activity) * (1 - Math.exp(-delta * 9));
            const vw = window.innerWidth, vh = window.innerHeight, bottom = vh - rect.bottom;
            gl.viewport(0, 0, width, height);
            gl.uniform2f(uniforms.uSurfaceSize, vw * ratio, vh * ratio);
            gl.uniform2f(uniforms.uCanvasOrigin, rect.left * ratio, bottom * ratio);
            gl.uniform4f(uniforms.uRegion, rect.left / vw, bottom / vh, rect.width / vw, rect.height / vh);
            gl.uniform1f(uniforms.uHero, rect.width > 120 ? 1 : 0);
            gl.uniform1f(uniforms.uTime, seconds);
            gl.uniform1f(uniforms.uActivity, motion.matches ? 0 : activity);
            gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
            canvas.dataset.rendered = 'true';
            if (!motion.matches) frame = requestAnimationFrame(draw);
        }
        function refresh() {
            cancelAnimationFrame(frame);
            previous = 0;
            frame = requestAnimationFrame(draw);
        }
        new ResizeObserver(refresh).observe(canvas);
        new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; refresh(); }).observe(canvas);
        motion.addEventListener('change', refresh);
        document.addEventListener('visibilitychange', refresh);
        canvas.addEventListener('webglcontextlost', () => {
            cancelAnimationFrame(frame);
            delete canvas.dataset.rendered;
        });
    }
    mount().catch(() => { delete canvas.dataset.rendered; });
})();
