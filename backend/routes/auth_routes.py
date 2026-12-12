"""账号注册、登录与设备会话撤销。"""
from contextlib import closing

from flask import Blueprint, request, jsonify, g

from auth import check_password, generate_token, hash_password, login_required, new_client_session
from models import get_db

auth_bp = Blueprint("auth", __name__)


def _credentials():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return "", "", False
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return "", "", False
    return username.strip(), password.strip(), data.get("client_session") is True


def _signed_in(db, user, native):
    token = (new_client_session(db, user["id"]) if native
             else generate_token(user["id"], user["username"]))
    return jsonify(token=token, user={k: user[k] for k in ("id", "username", "level", "exp", "is_admin")})


@auth_bp.post("/register")
def register():
    username, password, native = _credentials()
    if not username or not password:
        return jsonify(error="用户名和密码不能为空"), 400
    if not 2 <= len(username) <= 32:
        return jsonify(error="用户名长度需在 2-32 个字符之间"), 400
    if len(password) < 6:
        return jsonify(error="密码长度至少 6 位"), 400

    with closing(get_db()) as db, db:
        cursor = db.execute("""
            INSERT INTO users (username, password_hash) VALUES (?, ?)
            ON CONFLICT(username) DO NOTHING
        """, (username, hash_password(password)))
        if not cursor.rowcount:
            return jsonify(error="用户名已被注册"), 409
        user = db.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _signed_in(db, user, native), 201


@auth_bp.post("/login")
def login():
    username, password, native = _credentials()
    if not username or not password:
        return jsonify(error="用户名和密码不能为空"), 400
    with closing(get_db()) as db, db:
        user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if not user or not check_password(db, user, password):
            return jsonify(error="用户名或密码错误"), 401
        return _signed_in(db, user, native)


@auth_bp.post("/logout")
@login_required
def logout():
    with closing(get_db()) as db, db:
        db.execute("DELETE FROM client_sessions WHERE user_id = ? AND token_hash = ?",
                   (g.user_id, g.token_digest))
    return jsonify(ok=True)
