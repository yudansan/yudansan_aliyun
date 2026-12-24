from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from server.auth import hash_password

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "config.json"


def get_data_dir() -> Path:
    raw = os.environ.get("PORTAL_DATA_DIR", "").strip()
    if raw:
        return Path(raw)
    return ROOT_DIR / "data"


def get_db_path() -> Path:
    raw = os.environ.get("PORTAL_DB_PATH", "").strip()
    if raw:
        return Path(raw)
    return get_data_dir() / "portal.db"


def get_th_map_dir() -> Path:
    raw = os.environ.get("TH_MAP_DIR", "").strip()
    if raw:
        return Path(raw)
    return ROOT_DIR.parent / "th_map"


def get_th_map_data_dir() -> Path:
    raw = os.environ.get("TH_MAP_DATA_DIR", "").strip()
    if raw:
        return Path(raw)
    return get_data_dir() / "th_map"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('admin', 'member')),
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS site_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS modules (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                tag TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'reserved' CHECK (status IN ('active', 'reserved', 'disabled')),
                visibility TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'auth')),
                description TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                hint TEXT NOT NULL DEFAULT '',
                sort_order INTEGER NOT NULL DEFAULT 0
            );
            """
        )

        # Seed initial admin user if users table is empty
        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count == 0:
            admin_user = os.environ.get("PORTAL_ADMIN_USER", "admin").strip() or "admin"
            admin_pass = os.environ.get("PORTAL_ADMIN_PASSWORD", "Admin@123456").strip() or "Admin@123456"
            now = utc_now_iso()
            conn.execute(
                """
                INSERT INTO users (username, display_name, password_hash, role, is_active, created_at, updated_at)
                VALUES (?, ?, ?, 'admin', 1, ?, ?)
                """,
                (admin_user, "管理员", hash_password(admin_pass), now, now),
            )

        # Seed site_settings and modules from config.json if empty
        settings_count = conn.execute("SELECT COUNT(*) FROM site_settings").fetchone()[0]
        modules_count = conn.execute("SELECT COUNT(*) FROM modules").fetchone()[0]

        seed_cfg: dict = {}
        if DEFAULT_CONFIG_PATH.exists():
            try:
                seed_cfg = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
            except Exception:
                seed_cfg = {}

        if settings_count == 0:
            defaults = {
                "siteTitle": seed_cfg.get("siteTitle", "服务导航入口"),
                "brandName": seed_cfg.get("brandName", "Cloud Portal"),
                "headline": seed_cfg.get("headline", "欢迎访问外部服务入口"),
                "subtitle": seed_cfg.get(
                    "subtitle",
                    "统一入口门户，当前处于初始化阶段。后续新增的数据看板、业务工具与内部服务将陆续接入此处。",
                ),
                "footerNote": seed_cfg.get("footerNote", "Cloud Entry Portal · Ready for Docker / FastAPI"),
                "thMapDataBaseUrl": seed_cfg.get("thMapDataBaseUrl", "/th-map/data"),
            }
            for k, v in defaults.items():
                conn.execute(
                    "INSERT OR IGNORE INTO site_settings (key, value) VALUES (?, ?)",
                    (k, str(v)),
                )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO site_settings (key, value) VALUES (?, ?)",
                ("thMapDataBaseUrl", str(seed_cfg.get("thMapDataBaseUrl", "/th-map/data"))),
            )

        get_th_map_data_dir().mkdir(parents=True, exist_ok=True)

        if modules_count == 0:
            seed_modules = seed_cfg.get("modules", [])
            for idx, mod in enumerate(seed_modules):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO modules
                        (id, name, tag, status, visibility, description, url, hint, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(mod.get("id") or f"mod-{idx + 1}"),
                        str(mod.get("name") or "未命名模块"),
                        str(mod.get("tag") or "预留入口"),
                        str(mod.get("status") or "reserved"),
                        str(mod.get("visibility") or "public"),
                        str(mod.get("description") or ""),
                        str(mod.get("url") or ""),
                        str(mod.get("hint") or ""),
                        idx,
                    ),
                )
        else:
            conn.execute(
                """
                UPDATE modules
                SET tag = 'TH 生图监控',
                    status = 'active',
                    description = 'TH 合服后主服态势监控：本周 PvP 烈度、DAU 两周同比、服务器实力与全服活动排期。',
                    url = '/th-map/',
                    hint = '数据文件 servers.json / transfer_flows.json / activity_schedule.json 可定期上传至服务器 data/th_map 目录'
                WHERE id = 'mod-analytics' AND status = 'reserved' AND (url IS NULL OR url = '')
                """
            )
            conn.execute(
                """
                UPDATE modules
                SET name = '云服务器监控',
                    tag = '实时运维',
                    status = 'active',
                    description = '实时监控云主机 CPU、内存、磁盘、网络吞吐、核心负载与 Top 进程状态。',
                    url = '/monitor/',
                    hint = '内置采集器（psutil / procfs），可在管理后台切换公开或仅登录可见'
                WHERE id = 'mod-custom' AND status = 'reserved' AND (url IS NULL OR url = '')
                """
            )
