"""
models.py —— SQLite 数据库模型定义 & 初始化
"""
import sqlite3
import os
from config import DATABASE


def get_db():
    """获取数据库连接（开启 WAL 模式 + 外键约束）"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row      # 查询结果可用 dict-like 访问
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """初始化数据库：创建所有表（如果不存在）"""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE IF NOT EXISTS instance_keys (name TEXT PRIMARY KEY, value TEXT NOT NULL)")
    cursor.execute("INSERT OR IGNORE INTO instance_keys VALUES ('jwt', lower(hex(randomblob(32))))")

    # ========== 用户表 ==========
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT    UNIQUE NOT NULL,
            password_hash TEXT   NOT NULL,
            level       INTEGER DEFAULT 1,
            exp         INTEGER DEFAULT 0,
            is_admin    INTEGER DEFAULT 0,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS client_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_client_expiry ON client_sessions(expires_at)")

    # ========== 时间记录表 ==========
    # 柳比歇夫时间统计法的核心数据
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS time_records (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            category    TEXT    NOT NULL,
            description TEXT,
            duration_min INTEGER NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # ========== 番茄钟完成记录表 ==========
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS pomodoro_sessions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            duration_min INTEGER NOT NULL,
            completed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            exp_gained  INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # ========== 成就/勋章表 ==========
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS achievements (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            badge_id    TEXT    NOT NULL,
            unlocked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            UNIQUE(user_id, badge_id)
        )
    """)

    # 当前账号的对话记录
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_history (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            role        TEXT    NOT NULL,
            content     TEXT    NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # ========== AI 分析报告表 ==========
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_reports (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            report_content TEXT NOT NULL,
            model       TEXT    DEFAULT 'deepseek',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # Old builds could award ai_first for a canned report. Keep its row for history
    # and show the badge only once the account has a provider-backed report.
    cursor.execute("""
        CREATE VIEW IF NOT EXISTS earned_achievements AS
        SELECT a.* FROM achievements a WHERE a.badge_id <> 'ai_first' OR EXISTS (
            SELECT 1 FROM ai_reports r WHERE r.user_id = a.user_id AND r.model IS NOT 'mock'
        )
    """)
    # 创建索引
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_time_records_user ON time_records(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_time_records_category ON time_records(user_id, category)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_time_records_date ON time_records(user_id, created_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_pomodoro_user ON pomodoro_sessions(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_achievements_user ON achievements(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_chat_history_user ON chat_history(user_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS activity_intervals (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            device_id TEXT NOT NULL,
            id TEXT NOT NULL,
            platform TEXT NOT NULL,
            app TEXT NOT NULL,
            title TEXT NOT NULL,
            project TEXT NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL CHECK (end_ms > start_ms),
            PRIMARY KEY (user_id, device_id, id)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_activity_range ON activity_intervals(user_id, end_ms, start_ms)")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS activity_rules (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            platform TEXT NOT NULL,
            app TEXT NOT NULL,
            needle TEXT NOT NULL,
            project TEXT NOT NULL,
            UNIQUE(user_id, platform, app, needle)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS daily_report_settings (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
            model TEXT NOT NULL CHECK(model IN ('deepseek', 'gemini')),
            start_day TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS daily_report_jobs (
            user_id INTEGER NOT NULL REFERENCES daily_report_settings(user_id) ON DELETE CASCADE,
            day TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('pending', 'running', 'complete', 'failed')),
            sample_count INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0,
            lease_token TEXT,
            lease_until INTEGER NOT NULL DEFAULT 0,
            report_id INTEGER UNIQUE REFERENCES ai_reports(id) ON DELETE SET NULL,
            error TEXT NOT NULL DEFAULT '',
            updated_at INTEGER NOT NULL,
            PRIMARY KEY(user_id, day)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ Database initialized successfully.")


if __name__ == "__main__":
    # 直接运行则初始化数据库
    init_db()
