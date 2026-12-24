"""
models.py —— SQLite 数据库模型定义 & 初始化
"""
from contextlib import closing
import sqlite3
from config import DATABASE


def get_db():
    """获取数据库连接（开启 WAL 模式 + 外键约束）"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row      # 查询结果可用 dict-like 访问
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """启动和升级共用，先取得写锁，避免多个 WSGI 进程重复添加同一列。"""
    with closing(get_db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        _create_schema(conn.cursor())
    print("✅ Database initialized successfully.")


def _add_columns(cursor, table, definitions):
    existing = {r["name"] for r in cursor.execute(f"PRAGMA table_info({table})")}
    for name, definition in definitions.items():
        if name not in existing:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def _ensure_view(cursor, name, query):
    """Upgrade existing views inside the schema transaction without rewriting them at each startup."""
    sql = f"CREATE VIEW {name} AS {query.strip()}"
    previous = cursor.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name=?", (name,)).fetchone()
    if previous:
        if previous["sql"] == sql:
            return
        cursor.execute(f"DROP VIEW {name}")
    cursor.execute(sql)


def _create_schema(cursor):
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

    _add_columns(cursor, "users", {"is_admin": "INTEGER DEFAULT 0"})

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

    # 旧手记只有时长。两个空值明确表示未知时段，不能拿创建时间反推。
    _add_columns(cursor, "time_records", {
        "start_ms": "INTEGER", "end_ms": "INTEGER", "project": "TEXT NOT NULL DEFAULT ''",
    })
    cursor.execute("""CREATE INDEX IF NOT EXISTS idx_time_records_range
                      ON time_records(user_id, end_ms, start_ms) WHERE start_ms IS NOT NULL""")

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
        CREATE TABLE IF NOT EXISTS activity_corrections (
            user_id INTEGER NOT NULL,
            device_id TEXT NOT NULL,
            id TEXT NOT NULL,
            title TEXT NOT NULL,
            project TEXT NOT NULL,
            PRIMARY KEY (user_id, device_id, id),
            FOREIGN KEY (user_id, device_id, id)
                REFERENCES activity_intervals(user_id, device_id, id) ON DELETE CASCADE
        )
    """)
    # Exclude only known Android placeholders and home screens at read time. The
    # original events remain available for replay checks and explicit corrections.
    _ensure_view(cursor, "visible_activity_intervals", """
        SELECT i.* FROM activity_intervals i
        WHERE i.platform <> 'android' OR i.project <> '' OR (
            i.app NOT IN (
                'Android 系统屏幕', '系统桌面', '系统启动器', 'System Launcher', 'MIUI Launcher',
                'com.miui.home', 'com.android.launcher', 'com.android.launcher3',
                'com.google.android.apps.nexuslauncher', 'com.huawei.android.launcher', 'com.sec.android.app.launcher'
            ) AND i.title NOT IN (
                'com.miui.home.launcher.Launcher', 'com.android.launcher.Launcher',
                'com.android.launcher3.Launcher', 'com.google.android.apps.nexuslauncher.NexusLauncherActivity'
            )
        ) OR EXISTS (
            SELECT 1 FROM activity_corrections c
            WHERE c.user_id = i.user_id AND c.device_id = i.device_id AND c.id = i.id
        )
    """)
    _ensure_view(cursor, "activity_ranges", """
        SELECT user_id, start_ms, end_ms FROM visible_activity_intervals
        UNION ALL
        SELECT user_id, start_ms, end_ms FROM time_records WHERE start_ms IS NOT NULL
    """)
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
    # Removing the last entry archives its daily report without deleting its history.
    cursor.execute("""
        CREATE VIEW IF NOT EXISTS visible_ai_reports AS
        SELECT r.* FROM ai_reports AS r WHERE r.model IS NOT 'mock' AND NOT EXISTS (
            SELECT 1 FROM daily_report_jobs j WHERE j.report_id = r.id AND j.sample_count = 0
        )
    """)


if __name__ == "__main__":
    # 直接运行则初始化数据库
    init_db()
