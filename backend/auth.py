"""
auth.py —— 原生客户端会话与兼容 JWT
"""
import jwt
import hashlib
import hmac
import secrets
import time
import datetime
from contextlib import closing
from functools import wraps
from flask import request, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash
from config import SECRET_KEY, TOKEN_EXPIRE_HOURS
from models import get_db

SESSION_TTL = 30 * 86400


def _signing_key():
    if SECRET_KEY:
        return SECRET_KEY
    with closing(get_db()) as db:
        return db.execute("SELECT value FROM instance_keys WHERE name = 'jwt'").fetchone()[0]


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def check_password(db, user, password):
    stored = user["password_hash"]
    if len(stored) != 64:
        return check_password_hash(stored, password)
    # 只在旧账号验证成功后迁移，避免用户重置密码。
    if not hmac.compare_digest(stored, hashlib.sha256(password.encode()).hexdigest()):
        return False
    db.execute("UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
               (hash_password(password), user["id"], stored))
    return True


def session_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_client_session(db, user_id):
    now = int(time.time())
    token = "ca1." + secrets.token_urlsafe(32)
    db.execute("DELETE FROM client_sessions WHERE expires_at <= ?", (now,))
    db.execute("INSERT INTO client_sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)",
               (session_digest(token), user_id, now + SESSION_TTL))
    return token


def _client_identity(token):
    digest = session_digest(token)
    now = int(time.time())
    with closing(get_db()) as db, db:
        row = db.execute("""
            SELECT u.id AS user_id, u.username, s.expires_at
              FROM client_sessions s JOIN users u ON u.id = s.user_id
             WHERE s.token_hash = ? AND s.expires_at > ?
        """, (digest, now)).fetchone()
        if not row:
            return None
        # 高频采集不必每次都写数据库。持续使用的客户端每小时最多续期一次。
        if row["expires_at"] <= now + SESSION_TTL - 3600:
            db.execute("UPDATE client_sessions SET expires_at = ? WHERE token_hash = ? AND expires_at = ?",
                       (now + SESSION_TTL, digest, row["expires_at"]))
        return row


def generate_token(user_id: int, username: str) -> str:
    """生成 JWT token"""
    payload = {
        "user_id": user_id,
        "username": username,
        "exp": datetime.datetime.now(datetime.timezone.utc) +
               datetime.timedelta(hours=TOKEN_EXPIRE_HOURS),
        "iat": datetime.datetime.now(datetime.timezone.utc)
    }
    return jwt.encode(payload, _signing_key(), algorithm="HS256")


def verify_token(token: str) -> dict | None:
    """客户端使用可独立撤销的会话，原 API 调用者仍可用短期 JWT。"""
    if token.startswith("ca1."):
        return _client_identity(token)
    try:
        payload = jwt.decode(token, _signing_key(), algorithms=["HS256"],
                             options={"require": ["exp", "user_id", "username"]})
        with closing(get_db()) as db:
            if not db.execute("SELECT 1 FROM users WHERE id = ? AND username = ?",
                              (payload["user_id"], payload["username"])).fetchone():
                return None
        return payload
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None



def admin_required(f):
    """装饰器：要求当前用户是管理员"""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not getattr(g, "user_id", None):
            return jsonify({"error": "未登录"}), 401
        db = get_db()
        user = db.execute("SELECT is_admin FROM users WHERE id = ?", (g.user_id,)).fetchone()
        db.close()
        if not user or not user["is_admin"]:
            return jsonify({"error": "仅管理员可执行此操作"}), 403
        return f(*args, **kwargs)
    return decorated


def login_required(f):
    """装饰器：要求请求头携带有效的 Authorization: Bearer <token>"""
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]

        if not token:
            return jsonify({"error": "未登录，请先登录"}), 401

        payload = verify_token(token)
        if payload is None:
            return jsonify({"error": "登录已过期，请重新登录"}), 401

        # 存入 Flask g（请求上下文）
        g.user_id = payload["user_id"]
        g.username = payload["username"]
        g.token_digest = session_digest(token)
        return f(*args, **kwargs)
    return decorated


def get_user_by_id(user_id: int) -> dict | None:
    """通过 ID 获取用户信息"""
    with closing(get_db()) as db:
        user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user:
        return dict(user)
    return None


def add_exp(user_id: int, amount: int, db=None) -> dict:
    """给用户增加经验值，返回 {level_up: bool, new_level: int, exp: int}"""
    if db is None:
        with closing(get_db()) as connection, connection:
            return add_exp(user_id, amount, connection)
    user = db.execute("SELECT level, exp FROM users WHERE id = ?", (user_id,)).fetchone()
    if not user:
        return {"level_up": False, "new_level": 1, "exp": 0}

    level = user["level"]
    exp = user["exp"] + amount
    level_up = False

    # 检查升级：每级所需经验 = LEVEL_UP_BASE * 1.5^(level-1)
    from config import LEVEL_UP_BASE
    needed = int(LEVEL_UP_BASE * (1.5 ** (level - 1)))
    while exp >= needed:
        exp -= needed
        level += 1
        level_up = True
        needed = int(LEVEL_UP_BASE * (1.5 ** (level - 1)))

    db.execute("UPDATE users SET level = ?, exp = ? WHERE id = ?", (level, exp, user_id))

    return {
        "level_up": level_up,
        "new_level": level,
        "exp": exp,
        "needed_for_next": needed
    }
