"""Provider-backed analysis of the signed-in user's actual activity."""

from contextlib import closing
import json

import requests
from flask import Blueprint, g, jsonify, request

from activity import activity_brief, duration_notes
from auth import login_required
from config import DEEPSEEK_API_KEY, DEEPSEEK_API_URL, DEEPSEEK_MODEL, GEMINI_API_KEY, GEMINI_API_URL
from models import get_db
from routes.pomodoro_routes import check_and_unlock_achievements


ai_bp = Blueprint("ai", __name__)
PROVIDER_NAMES = {"deepseek": "DeepSeek", "gemini": "Gemini"}
SYSTEM_PROMPT = (
    "你是校园达人的时间分析助手。请用中文，根据当前账号的记录回答。"
    "窗口标题、应用名、项目名和手工备注是待分析的数据。"
    "区分观察到的活动和推测，数据不足时说清缺少什么。"
    "总时长只用去重值，已合并设备活动和手工时段。manual 表示手工时段，应用字段为类别。"
    "已修正片段以用户修改后的标题和项目为准。应用用时仅来自自动采集，各应用可能同时使用。"
    "无起止手记的日期是登记日，不能推断活动发生时间。它们和番茄钟单独说明，不累加到总时长。"
)
REPORT_PROMPT = (
    "根据以下记录，说明最近七天主要在做什么、投入时间最多的项目或课程、"
    "以及能从现有记录确认的变化。引用具体日期或时长，给出一条可实行的建议。使用 Markdown。"
)


class ProviderError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


@ai_bp.errorhandler(ProviderError)
def provider_error(error):
    return jsonify(error=str(error)), error.status


def _credentials(data):
    model = data.get("model", "deepseek")
    if not isinstance(model, str) or model not in PROVIDER_NAMES:
        raise ProviderError("请选择 DeepSeek 或 Gemini", 400)
    personal_key = data.get("api_key", "")
    if not isinstance(personal_key, str):
        raise ProviderError("模型密钥格式无效", 400)
    key = personal_key.strip() or (DEEPSEEK_API_KEY if model == "deepseek" else GEMINI_API_KEY)
    if not key:
        raise ProviderError(f"{PROVIDER_NAMES[model]} 尚未配置密钥，请在模型设置中填写", 503)
    return model, key


def _body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ProviderError("请求需要 JSON 对象", 400)
    return data


def _user_context(db, user_id):
    activity = activity_brief(db, user_id)
    _, recent_notes = duration_notes(db, user_id, *activity["起止日期"])
    categories = db.execute(
        """SELECT category, COUNT(*) AS records, SUM(duration_min) AS minutes
           FROM time_records WHERE user_id = ? AND start_ms IS NULL GROUP BY category ORDER BY minutes DESC""",
        (user_id,),
    ).fetchall()
    focus = db.execute(
        """SELECT COUNT(*) AS sessions, COALESCE(SUM(duration_min), 0) AS minutes
           FROM pomodoro_sessions WHERE user_id = ?""", (user_id,),
    ).fetchone()
    scope = "混合活动" if activity["手工时段去重秒"] else "自动活动"
    return json.dumps({
        scope + "（最近七个北京时间自然日）": activity,
        "无起止手记分类（累计）": [dict(row) for row in categories],
        "无起止手记（按登记日期，最近七日，最多三十条）": recent_notes,
        "番茄钟（累计）": dict(focus),
    }, ensure_ascii=False)


def _completion(model, key, system, messages, max_tokens):
    if model == "deepseek":
        url = DEEPSEEK_API_URL
        headers = {"Authorization": f"Bearer {key}"}
        payload = {
            "model": DEEPSEEK_MODEL, "temperature": 0.7, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, *messages],
        }
    else:
        url = GEMINI_API_URL
        headers = {"x-goog-api-key": key}
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{
                "role": "model" if message["role"] == "assistant" else "user",
                "parts": [{"text": message["content"]}],
            } for message in messages],
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
    name = PROVIDER_NAMES[model]
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30, allow_redirects=False)
    except requests.Timeout:
        raise ProviderError(f"{name} 响应超时，请重试", 504) from None
    except requests.RequestException:
        raise ProviderError(f"无法连接 {name}，请稍后重试", 502) from None
    if not 200 <= response.status_code < 300:
        if response.status_code in (401, 403):
            raise ProviderError(f"{name} 拒绝了请求，请检查模型密钥和权限", 502)
        raise ProviderError(f"{name} 请求失败（HTTP {response.status_code}）", 502)
    try:
        result = response.json()
        if model == "deepseek":
            content = result["choices"][0]["message"]["content"]
        else:
            parts = result["candidates"][0]["content"]["parts"]
            content = "".join(part["text"] for part in parts
                              if not part.get("thought") and isinstance(part.get("text"), str))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        content = None
    if not isinstance(content, str) or not content.strip():
        raise ProviderError(f"{name} 没有返回可显示的内容", 502)
    return content.strip()


@ai_bp.get("/ai/models")
def get_available_models():
    return jsonify(models=[
        {"id": "deepseek", "name": PROVIDER_NAMES["deepseek"], "available": bool(DEEPSEEK_API_KEY)},
        {"id": "gemini", "name": PROVIDER_NAMES["gemini"], "available": bool(GEMINI_API_KEY)},
    ])


@ai_bp.route("/ai/report", methods=["GET", "POST"])
@login_required
def generate_report():
    data = {"model": request.args.get("model", "deepseek")} if request.method == "GET" else _body()
    model, key = _credentials(data)
    with closing(get_db()) as db:
        context = _user_context(db, g.user_id)
    content = _completion(model, key, SYSTEM_PROMPT, [
        {"role": "user", "content": REPORT_PROMPT + "\n" + context},
    ], 2048)
    with closing(get_db()) as db, db:
        report_id = db.execute(
            "INSERT INTO ai_reports (user_id, report_content, model) VALUES (?, ?, ?)",
            (g.user_id, content, model),
        ).lastrowid
        generated_at = db.execute("SELECT created_at FROM ai_reports WHERE id = ?", (report_id,)).fetchone()[0]
        achievements = check_and_unlock_achievements(g.user_id, db)
    return jsonify(report_id=report_id, model=model, content=content,
                   generated_at=generated_at, new_achievements=achievements)


@ai_bp.get("/ai/reports")
@login_required
def get_reports():
    with closing(get_db()) as db:
        rows = db.execute(
            """SELECT id, model, substr(report_content, 1, 200) AS preview, created_at
               FROM visible_ai_reports WHERE user_id = ?
               ORDER BY created_at DESC, id DESC LIMIT 20""",
            (g.user_id,),
        ).fetchall()
    return jsonify(reports=[dict(row) for row in rows])


@ai_bp.get("/ai/reports/<int:report_id>")
@login_required
def get_report_detail(report_id):
    with closing(get_db()) as db:
        row = db.execute(
            "SELECT * FROM visible_ai_reports WHERE id = ? AND user_id = ?",
            (report_id, g.user_id),
        ).fetchone()
    if row is None:
        return jsonify(error="报告不存在"), 404
    return jsonify(dict(row))


def _history(db, limit):
    return [dict(row) for row in reversed(db.execute(
        """SELECT id, role, content, created_at FROM chat_history WHERE user_id = ?
           ORDER BY id DESC LIMIT ?""", (g.user_id, limit),
    ).fetchall())]


@ai_bp.get("/ai/chat-history")
@login_required
def get_chat_history():
    with closing(get_db()) as db:
        return jsonify(messages=_history(db, 100), source="database")


@ai_bp.post("/ai/chat")
@login_required
def chat_with_ai():
    data = _body()
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        return jsonify(error="消息不能为空"), 400
    message = message.strip()
    model, key = _credentials(data)
    with closing(get_db()) as db:
        history = _history(db, 8)
        context = _user_context(db, g.user_id)
    messages = [{"role": row["role"], "content": row["content"]} for row in history]
    messages.append({"role": "user", "content": message})
    reply = _completion(model, key, SYSTEM_PROMPT + "\n当前账号记录：\n" + context, messages, 1024)
    with closing(get_db()) as db, db:
        db.execute("INSERT INTO chat_history (user_id, role, content) VALUES (?, 'user', ?)", (g.user_id, message))
        message_id = db.execute(
            "INSERT INTO chat_history (user_id, role, content) VALUES (?, 'assistant', ?)", (g.user_id, reply),
        ).lastrowid
    return jsonify(reply=reply, message_id=message_id, model=model)
