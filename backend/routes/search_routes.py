"""
search_routes.py —— 关键词搜索 API
👤 李恩琪+余欣泽 负责填充

接口：
  GET /api/search  — 按描述、项目或类别搜索当前用户的时间记录
"""
from flask import Blueprint, request, jsonify, g
from auth import login_required
from models import get_db

search_bp = Blueprint("search", __name__)


@search_bp.route("/search", methods=["GET"])
@login_required
def search_records():
    """
    关键词搜索时间记录

    查询参数：
        ?q=高数

    返回：
        { "keyword": "高数", "count": 3, "results": [...] }
    """
    keyword = (request.args.get("q") or "").strip()

    if not keyword:
        return jsonify({"error": "搜索关键词不能为空"}), 400

    db = get_db()
    try:
        matched = db.execute(
            """SELECT id, category, description, project, start_ms, end_ms, duration_min, created_at
               FROM time_records
               WHERE user_id = ?
                 AND (instr(lower(description), lower(?)) > 0
                      OR instr(lower(category), lower(?)) > 0
                      OR instr(lower(project), lower(?)) > 0)
               ORDER BY created_at DESC, id DESC""",
            (g.user_id, keyword, keyword, keyword)
        ).fetchall()
    finally:
        db.close()

    return jsonify({
        "keyword": keyword,
        "count": len(matched),
        "results": [dict(r) for r in matched],
        "source": "sqlite"
    })
