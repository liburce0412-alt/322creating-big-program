"""
app.py —— 校园达人 CampusAI Flask 主入口

启动方式：
    python app.py
    或
    flask run --host=0.0.0.0 --port=5000
"""
import os
from flask import Flask, jsonify
from models import init_db

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024

# ---- 注册蓝图（Blueprint）----
from routes.auth_routes import auth_bp
from routes.time_routes import time_bp
from routes.pomodoro_routes import pomodoro_bp
from routes.achievement_routes import achievement_bp
from routes.ai_routes import ai_bp
from routes.activity_routes import activity_bp
from routes.search_routes import search_bp
from routes.admin_routes import admin_bp
from daily_reports import daily_bp, start_daily_worker

app.register_blueprint(auth_bp, url_prefix="/api")
app.register_blueprint(time_bp, url_prefix="/api")
app.register_blueprint(pomodoro_bp, url_prefix="/api")
app.register_blueprint(achievement_bp, url_prefix="/api")
app.register_blueprint(ai_bp, url_prefix="/api")
app.register_blueprint(activity_bp, url_prefix="/api")
app.register_blueprint(search_bp, url_prefix="/api")
app.register_blueprint(admin_bp, url_prefix="/api")
app.register_blueprint(daily_bp, url_prefix="/api")

# 初始化数据库（gunicorn 加载时自动执行）
init_db()


@app.route("/api/health")
def health_check():
    """健康检查接口"""
    return jsonify({"status": "ok", "message": "CampusAI API is running"})


@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": "接口不存在"}), 404


@app.errorhandler(413)
def too_large(e):
    return jsonify({"error": "请求超过 4 MB，请分批上传"}), 413


@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "服务器内部错误"}), 500


if __name__ == "__main__":
    # init_db() called at module level, not here
    print("🚀 CampusAI 后端启动中...")
    port = int(os.environ.get("CAMPUS_PORT", 5000))
    print(f"Windows 本机客户端的同步服务地址 http://127.0.0.1:{port}")
    start_daily_worker()
    app.run(host=os.environ.get("CAMPUS_HOST", "0.0.0.0"), port=port, use_reloader=False)
