# HANDOFF - CampusAI

> Historical notes for the retired website. See [the current README](../README.md) for the Android and Windows clients, HTTPS API, deployment and tests.

## State at the time of the original handoff
- Website http://campus3ai.xyz/ homepage returns 200
- Flask API returns 502 (c_bridge.py type hint issue) [DONE]
- Git repo merged and pushed
- brain/ dir created but files not fully written

## Next Steps
1. [DONE] Fix c_bridge.py: dict | list -> dict (Python 3.6)
2. Restart Flask: nohup gunicorn ... --daemon
3. Verify API endpoints (check /api/ routes)
4. Commit fixes and push to remote

## Unwritten Thoughts
- VNC can restart services too
- Nginx proxy_pass trailing slash issue for /api/ routes
