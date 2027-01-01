from __future__ import annotations

import asyncio
import contextlib
import gzip
import hashlib
import io
import json
import os
import subprocess
import urllib.request
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from server.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    LoginRateLimiter,
    create_session_token,
    get_secret_key,
    hash_password,
    verify_password,
    verify_session_token,
)
from server.db import ROOT_DIR, get_conn, get_data_dir, get_th_map_data_dir, get_th_map_dir, init_db, utc_now_iso
from server.monitor import SAMPLE_INTERVAL_SECONDS, monitor_service

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
SECRET_KEY: bytes = b""
login_limiter = LoginRateLimiter()


async def _monitor_sampler_loop() -> None:
    while True:
        try:
            monitor_service.sample(include_processes=False)
        except Exception:
            pass
        await asyncio.sleep(SAMPLE_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global SECRET_KEY
    init_db()
    SECRET_KEY = get_secret_key(get_data_dir())
    sampler_task = asyncio.create_task(_monitor_sampler_loop())
    try:
        yield
    finally:
        sampler_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sampler_task


app = FastAPI(title="Cloud Portal", docs_url=None, redoc_url=None, lifespan=lifespan)


@app.middleware("http")
async def cache_control_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/assets/") or path.startswith("/th-map/assets/"):
        if request.query_params.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
    elif path.startswith("/th-map/data/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Cookie"

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if path in {"/welcome/gesture", "/welcome/gesture.html"}:
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    else:
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


# Mount static assets
ASSETS_DIR = ROOT_DIR / "assets"
if ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")


# ---------- Pydantic Schemas ----------
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


class ModulePayload(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=64)
    tag: str = Field(default="", max_length=32)
    status: Literal["active", "reserved", "disabled"] = "reserved"
    visibility: Literal["public", "auth"] = "public"
    description: str = Field(default="", max_length=300)
    url: str = Field(default="", max_length=500)
    hint: str = Field(default="", max_length=300)
    sort_order: int = 0


class SiteSettingsPayload(BaseModel):
    siteTitle: str = Field(..., min_length=1, max_length=64)
    brandName: str = Field(..., min_length=1, max_length=64)
    headline: str = Field(..., min_length=1, max_length=120)
    subtitle: str = Field(default="", max_length=400)
    footerNote: str = Field(default="", max_length=200)
    thMapDataBaseUrl: str = Field(default="/th-map/data", max_length=500)


class UserCreatePayload(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    display_name: str = Field(default="", max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["admin", "member"] = "member"


class UserUpdatePayload(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    role: Literal["admin", "member"] | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)


# ---------- Auth Dependencies ----------
def get_optional_user(request: Request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    payload = verify_session_token(token, SECRET_KEY)
    if not payload:
        return None
    uid = payload.get("uid")
    if not uid:
        return None
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, display_name, role, is_active FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
    if not row or not row["is_active"]:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "role": row["role"],
    }


def require_user(user: dict | None = Depends(get_optional_user)) -> dict:
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return user


def require_admin(user: dict = Depends(require_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return user


# ---------- Page Routes ----------
@app.get("/", include_in_schema=False)
def serve_index():
    return RedirectResponse(url="/welcome/", status_code=307)


@app.get("/portal", include_in_schema=False)
def redirect_portal():
    return RedirectResponse(url="/portal/", status_code=307)


@app.get("/portal/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def serve_index_html():
    return FileResponse(str(ROOT_DIR / "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/welcome", include_in_schema=False)
def redirect_welcome():
    return RedirectResponse(url="/welcome/", status_code=307)


@app.get("/welcome/", include_in_schema=False)
@app.get("/welcome/index.html", include_in_schema=False)
def serve_welcome():
    index_file = ROOT_DIR / "welcome" / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Welcome page not found")
    return FileResponse(str(index_file), headers={"Cache-Control": "no-store"})


@app.get("/welcome/gesture", include_in_schema=False)
@app.get("/welcome/gesture.html", include_in_schema=False)
def serve_welcome_gesture():
    gesture_file = ROOT_DIR / "welcome" / "gesture.html"
    if not gesture_file.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gesture welcome page not found")
    return FileResponse(str(gesture_file), headers={"Cache-Control": "no-store"})


@app.get("/admin", include_in_schema=False)
@app.get("/admin.html", include_in_schema=False)
def serve_admin():
    return FileResponse(str(ROOT_DIR / "admin.html"), headers={"Cache-Control": "no-store"})


@app.get("/portal/admin", include_in_schema=False)
@app.get("/portal/admin.html", include_in_schema=False)
def redirect_portal_admin():
    return RedirectResponse(url="/admin.html", status_code=307)


@app.get("/monitor", include_in_schema=False)
def redirect_monitor():
    return RedirectResponse(url="/monitor/", status_code=307)


@app.get("/monitor/", include_in_schema=False)
@app.get("/monitor.html", include_in_schema=False)
def serve_monitor():
    return FileResponse(str(ROOT_DIR / "monitor.html"), headers={"Cache-Control": "no-store"})


# ---------- TH Map Pages & Data ----------
TH_MAP_CORE_DATA_FILES = ("servers.json", "transfer_flows.json", "activity_schedule.json")
TH_MAP_QUERY_INDEX_FILES = ("world_boss_index.json", "kvk_world_boss_index.json")
TH_MAP_ALLOWED_DATA_FILES = TH_MAP_CORE_DATA_FILES + TH_MAP_QUERY_INDEX_FILES
TH_MAP_ALLOWED_DATA_SET = frozenset(TH_MAP_ALLOWED_DATA_FILES)
TH_MAP_QUERY_SUBDIRS = ("world_boss", "kvk_world_boss")
TH_MAP_QUERY_INDEX_TO_SUBDIR = {
    "world_boss_index.json": "world_boss",
    "kvk_world_boss_index.json": "kvk_world_boss",
}
TH_MAP_QUERY_DAILY_RE = re.compile(r"^(world_boss|kvk_world_boss)/(\d{4}-\d{2}-\d{2})\.json$")
TH_MAP_MAX_UPLOAD_BYTES = 32 * 1024 * 1024


def _normalize_th_map_data_relpath(rel_path: str) -> str | None:
    if not isinstance(rel_path, str):
        return None
    p = rel_path.strip()
    if not p or p.startswith("/") or "\\" in p or "\x00" in p or ".." in p.split("/"):
        return None
    if p in TH_MAP_ALLOWED_DATA_SET:
        return p
    m = TH_MAP_QUERY_DAILY_RE.fullmatch(p)
    if not m:
        return None
    try:
        d = date.fromisoformat(m.group(2))
    except ValueError:
        return None
    if d.isoformat() != m.group(2):
        return None
    return p


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _stat_th_map_file(path: Path) -> dict:
    if path.is_file() and not path.is_symlink():
        st = path.stat()
        return {
            "exists": True,
            "size": st.st_size,
            "mtime": int(st.st_mtime),
            "sha256": _file_sha256(path),
        }
    return {"exists": False, "size": 0, "mtime": 0, "sha256": ""}


def _gunzip_bounded(raw: bytes, max_bytes: int) -> bytes:
    out = bytearray()
    with gzip.GzipFile(fileobj=io.BytesIO(raw), mode="rb") as gz:
        while True:
            chunk = gz.read(65536)
            if not chunk:
                break
            out.extend(chunk)
            if len(out) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="解压后文件内容超过大小上限",
                )
    return bytes(out)


def _reject_json_const(value: str):
    raise ValueError(f"invalid JSON constant: {value}")


def _serve_th_map_file(rel_path: str, cache_control: str = "no-store", subdir: str = ""):
    root_dir = get_th_map_dir().resolve()
    base_dir = (root_dir / subdir).resolve() if subdir else root_dir
    target = (base_dir / rel_path).resolve()
    if not target.is_relative_to(base_dir) or not target.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未找到 th_map 文件（{rel_path}），请确认 TH_MAP_DIR={root_dir} 已挂载或克隆 th_map 项目",
        )
    return FileResponse(str(target), headers={"Cache-Control": cache_control})


def _require_th_map_access(user: dict | None, redirect_on_unauth: bool = False) -> RedirectResponse | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, visibility FROM modules WHERE id = 'mod-analytics' OR url = '/th-map/' ORDER BY (id = 'mod-analytics') DESC LIMIT 1"
        ).fetchone()
    if row:
        if row["status"] == "disabled":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="TH Map 模块已停用")
        if row["visibility"] == "auth" and not user:
            if redirect_on_unauth:
                return RedirectResponse(url="/portal/", status_code=307)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录后访问 TH Map")
    return None


@app.get("/th-map", include_in_schema=False)
def redirect_th_map(user: dict | None = Depends(get_optional_user)):
    redir = _require_th_map_access(user, redirect_on_unauth=True)
    if redir:
        return redir
    return RedirectResponse(url="/th-map/", status_code=307)


@app.get("/th-map/", include_in_schema=False)
@app.get("/th-map/index.html", include_in_schema=False)
def serve_th_map_index(user: dict | None = Depends(get_optional_user)):
    redir = _require_th_map_access(user, redirect_on_unauth=True)
    if redir:
        return redir
    return _serve_th_map_file("index.html")


@app.get("/th-map/schedule.html", include_in_schema=False)
def serve_th_map_schedule(user: dict | None = Depends(get_optional_user)):
    redir = _require_th_map_access(user, redirect_on_unauth=True)
    if redir:
        return redir
    return _serve_th_map_file("schedule.html")


@app.get("/th-map/queries.html", include_in_schema=False)
def serve_th_map_queries(user: dict | None = Depends(get_optional_user)):
    redir = _require_th_map_access(user, redirect_on_unauth=True)
    if redir:
        return redir
    return _serve_th_map_file("queries.html")


@app.get("/th-map/assets/{asset_path:path}", include_in_schema=False)
def serve_th_map_asset(asset_path: str, user: dict | None = Depends(get_optional_user)):
    _require_th_map_access(user)
    return _serve_th_map_file(asset_path, cache_control="no-cache", subdir="assets")


@app.get("/th-map/data/{filepath:path}", include_in_schema=False)
def serve_th_map_data(filepath: str, request: Request, user: dict | None = Depends(get_optional_user)):
    _require_th_map_access(user)
    norm = _normalize_th_map_data_relpath(filepath)
    if not norm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
    data_dir = get_th_map_data_dir().resolve()
    file_path = (data_dir / norm).resolve()
    if not file_path.is_relative_to(data_dir) or file_path.is_symlink() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"数据文件 {norm} 尚未上传，请上传至服务器目录 {data_dir}",
        )
    st = file_path.stat()
    etag = f'W/"{st.st_mtime_ns:x}-{st.st_size:x}"'
    inm = request.headers.get("if-none-match", "")
    if inm:
        tokens = [t.strip() for t in inm.split(",")]
        if "*" in tokens or etag in tokens or etag[2:] in tokens or any(t.lstrip("W/") == etag[2:] for t in tokens):
            return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag, "Cache-Control": "no-cache"})
    return FileResponse(
        str(file_path),
        media_type="application/json",
        headers={"Cache-Control": "no-cache", "ETag": etag},
    )


@app.get("/api/th-map/config")
def get_th_map_config(user: dict | None = Depends(get_optional_user)):
    _require_th_map_access(user)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT value FROM site_settings WHERE key = 'thMapDataBaseUrl'"
        ).fetchone()
    raw_url = row["value"].strip() if row and row["value"] else ""
    base_url = (raw_url or "/th-map/data").rstrip("/")
    return {
        "dataBaseUrl": base_url,
        "serversUrl": f"{base_url}/servers.json",
        "transferFlowsUrl": f"{base_url}/transfer_flows.json",
        "activityScheduleUrl": f"{base_url}/activity_schedule.json",
        "activityScheduleEnabled": True,
        "scheduleEnabled": True,
        "scheduleUrl": f"{base_url}/activity_schedule.json",
        "queriesEnabled": True,
        "queriesUrl": "/th-map/queries.html",
        "worldBossIndexUrl": f"{base_url}/world_boss_index.json",
        "kvkWorldBossIndexUrl": f"{base_url}/kvk_world_boss_index.json",
        "dataDir": str(get_th_map_data_dir()),
    }


def get_app_version() -> str:
    version_file = ROOT_DIR / "VERSION"
    base = "v1.0.0"
    if version_file.is_file():
        raw = version_file.read_text(encoding="utf-8").strip()
        if raw:
            base = raw
    if (ROOT_DIR / ".git").exists():
        try:
            rev = subprocess.check_output(
                ["git", "-C", str(ROOT_DIR), "rev-parse", "--short", "HEAD"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
            ).strip()
            if rev:
                return f"{base} ({rev})"
        except Exception:
            pass
    return base


# ---------- Public / Portal API ----------
@app.get("/api/health")
def health():
    return {"status": "ok", "version": get_app_version()}


@app.get("/api/monitor/metrics")
def get_monitor_metrics(user: dict | None = Depends(get_optional_user)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, visibility FROM modules WHERE id = 'mod-custom'"
        ).fetchone()
    if row:
        if row["status"] == "disabled":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="云服务器监控模块已停用")
        if row["visibility"] == "auth" and not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录后查看云服务器监控")
    return monitor_service.sample(include_processes=True)


@app.get("/api/portal")
def get_portal(user: dict | None = Depends(get_optional_user)):
    with get_conn() as conn:
        settings_rows = conn.execute("SELECT key, value FROM site_settings").fetchall()
        settings = {row["key"]: row["value"] for row in settings_rows}

        if user:
            mod_rows = conn.execute(
                """
                SELECT id, name, tag, status, visibility, description, url, hint, sort_order
                FROM modules
                WHERE status != 'disabled'
                ORDER BY sort_order ASC, rowid ASC
                """
            ).fetchall()
        else:
            mod_rows = conn.execute(
                """
                SELECT id, name, tag, status, visibility, description, url, hint, sort_order
                FROM modules
                WHERE status != 'disabled' AND visibility = 'public'
                ORDER BY sort_order ASC, rowid ASC
                """
            ).fetchall()

    return {
        **settings,
        "version": get_app_version(),
        "user": user,
        "modules": [dict(r) for r in mod_rows],
    }


# ---------- Auth API ----------
def _get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    xri = request.headers.get("x-real-ip", "").strip()
    if xri:
        return xri
    return request.client.host if request.client else "unknown"


def _is_https_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if proto:
        return proto == "https"
    return request.url.scheme == "https"


def _format_wait_seconds(seconds: int) -> str:
    if seconds >= 60:
        mins, secs = divmod(seconds, 60)
        return f"{mins} 分 {secs} 秒" if secs else f"{mins} 分钟"
    return f"{seconds} 秒"


@app.post("/api/auth/login")
def login(body: LoginRequest, request: Request, response: Response):
    username = body.username.strip()
    client_ip = _get_client_ip(request)

    locked_rem = login_limiter.check_locked(client_ip, username)
    if locked_rem > 0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"登录尝试过于频繁，请在 {_format_wait_seconds(locked_rem)}后重试",
            headers={"Retry-After": str(locked_rem)},
        )

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, display_name, password_hash, role, is_active FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if not row or not verify_password(body.password, row["password_hash"]):
        locked_for = login_limiter.record_failure(client_ip, username)
        if locked_for > 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"连续登录失败次数过多，已暂时锁定，请在 {_format_wait_seconds(locked_for)}后重试",
                headers={"Retry-After": str(locked_for)},
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")

    if not row["is_active"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="该账号已被禁用，请联系管理员")

    login_limiter.record_success(client_ip, username)
    token = create_session_token(row["id"], row["username"], row["role"], SECRET_KEY)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    return {
        "user": {
            "id": row["id"],
            "username": row["username"],
            "display_name": row["display_name"] or row["username"],
            "role": row["role"],
        }
    }


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=_is_https_request(request),
        samesite="lax",
    )
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict | None = Depends(get_optional_user)):
    return {"user": user}


@app.post("/api/auth/password")
def change_own_password(body: PasswordChangeRequest, user: dict = Depends(require_user)):
    with get_conn() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not row or not verify_password(body.old_password, row["password_hash"]):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="原密码不正确")
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
            (hash_password(body.new_password), utc_now_iso(), user["id"]),
        )
    return {"ok": True}



@app.get("/api/admin/th-map/status")
def get_th_map_data_status(user: dict = Depends(require_admin)):
    data_dir = get_th_map_data_dir().resolve()
    files = {name: _stat_th_map_file(data_dir / name) for name in TH_MAP_ALLOWED_DATA_FILES}
    query_files = {}
    for subdir in TH_MAP_QUERY_SUBDIRS:
        sub_path = data_dir / subdir
        if sub_path.is_dir() and not sub_path.is_symlink():
            for fp in sorted(sub_path.iterdir(), key=lambda x: x.name):
                rel = f"{subdir}/{fp.name}"
                if _normalize_th_map_data_relpath(rel) and fp.is_file() and not fp.is_symlink():
                    query_files[rel] = _stat_th_map_file(fp)
    return {"files": files, "queryFiles": query_files}


@app.put("/api/admin/th-map/data/{filepath:path}")
async def upload_th_map_data(filepath: str, request: Request, user: dict = Depends(require_admin)):
    norm = _normalize_th_map_data_relpath(filepath)
    if not norm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不允许上传该路径（仅支持核心三文件及 world_boss / kvk_world_boss 索引与日榜 JSON）",
        )
    raw = await request.body()
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="文件内容不能为空")
    if len(raw) > TH_MAP_MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="上传内容超过 32MB 限制")
    enc = (request.headers.get("content-encoding") or "").strip().lower()
    if enc == "gzip":
        try:
            raw = _gunzip_bounded(raw, TH_MAP_MAX_UPLOAD_BYTES)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Gzip 解压失败")
    elif enc and enc != "identity":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"不支持的 Content-Encoding: {enc}")
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="文件内容不能为空")
    try:
        parsed = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_const)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="文件内容不是有效的 UTF-8 JSON")

    data_dir = get_th_map_data_dir().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    target_path = (data_dir / norm).resolve()
    if not target_path.is_relative_to(data_dir):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法路径")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.parent / f".{target_path.name}.{secrets.token_hex(4)}.tmp"
    try:
        tmp_path.write_bytes(raw)
        tmp_path.replace(target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    pruned: list[str] = []
    if norm in TH_MAP_QUERY_INDEX_TO_SUBDIR and isinstance(parsed, dict) and isinstance(parsed.get("days"), list):
        keep_dates = set()
        for item in parsed["days"]:
            if isinstance(item, dict) and isinstance(item.get("date"), str):
                d_str = item["date"].strip()
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
                    keep_dates.add(d_str)
        if keep_dates:
            sub_name = TH_MAP_QUERY_INDEX_TO_SUBDIR[norm]
            sub_dir = data_dir / sub_name
            if sub_dir.is_dir() and not sub_dir.is_symlink():
                for fp in list(sub_dir.iterdir()):
                    m = TH_MAP_QUERY_DAILY_RE.fullmatch(f"{sub_name}/{fp.name}")
                    if m and m.group(2) not in keep_dates and fp.is_file() and not fp.is_symlink():
                        fp.unlink(missing_ok=True)
                        pruned.append(f"{sub_name}/{fp.name}")

    st = target_path.stat()
    return {
        "ok": True,
        "filename": norm,
        "size": st.st_size,
        "mtime": int(st.st_mtime),
        "sha256": _file_sha256(target_path),
        "pruned": pruned,
    }



def _git_rev(repo_dir: Path) -> dict:
    if not (repo_dir / ".git").exists():
        return {"exists": False}
    rev = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"], text=True).strip()
    msg = subprocess.check_output(["git", "-C", str(repo_dir), "log", "-n", "1", "--pretty=%s"], text=True).strip()
    return {"exists": True, "rev": rev, "subject": msg}


@app.get("/api/admin/deploy/status")
def get_deploy_status(user: dict = Depends(require_admin)):
    return {
        "yudansan_aliyun": _git_rev(ROOT_DIR),
        "th_map": _git_rev(get_th_map_dir()),
    }


@app.post("/api/admin/deploy")
def trigger_deploy(user: dict = Depends(require_admin)):
    results = {}
    need_restart = False
    for name, repo_dir in [("yudansan_aliyun", ROOT_DIR), ("th_map", get_th_map_dir())]:
        if not (repo_dir / ".git").exists():
            results[name] = {"skipped": True, "reason": "not a git repo"}
            continue
        old_rev = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"], text=True).strip()
        pull = subprocess.run(["git", "-C", str(repo_dir), "pull", "--ff-only"], capture_output=True, text=True, timeout=60)
        new_rev = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"], text=True).strip()
        results[name] = {
            "ok": pull.returncode == 0,
            "old_rev": old_rev,
            "new_rev": new_rev,
            "updated": old_rev != new_rev,
            "output": (pull.stdout + pull.stderr).strip(),
        }
        if name == "yudansan_aliyun" and old_rev != new_rev:
            need_restart = True
            diff = subprocess.check_output(["git", "-C", str(repo_dir), "diff", "--name-only", old_rev, new_rev], text=True).splitlines()
            if "requirements.txt" in diff:
                pip_bin = ROOT_DIR / ".venv/bin/pip"
                if pip_bin.exists():
                    subprocess.run([str(pip_bin), "install", "-r", str(ROOT_DIR / "requirements.txt")], check=False, timeout=180)
            if "nginx.conf" in diff:
                nc_dst = Path("/etc/nginx/conf.d/yudansan_aliyun.conf")
                if nc_dst.exists():
                    nc_src = (ROOT_DIR / "nginx.conf").read_text(encoding="utf-8").replace("listen 80;", "listen 80 default_server;")
                    nc_dst.write_text(nc_src, encoding="utf-8")
                    subprocess.run(["nginx", "-t"], check=False)
                    subprocess.run(["systemctl", "reload", "nginx"], check=False)

    # Always schedule a graceful restart 1s later so the response returns cleanly
    subprocess.Popen(
        ["bash", "-c", "sleep 1 && systemctl restart yudansan-portal"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return {"ok": True, "restarting": True, "need_restart": need_restart, "repos": results}



QUOTA_RELAY_ENV_PATH = Path(os.environ.get("QUOTA_RELAY_ENV_FILE", "/opt/gemini-quota-relay/.env"))
QUOTA_RELAY_DEFAULT_DATA = Path(
    os.environ.get("QUOTA_RELAY_DATA_FILE", "/root/workspace/gemini-quota-widget/cloud-relay/data/latest_quota.json")
)


def _read_relay_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if QUOTA_RELAY_ENV_PATH.is_file():
        for line in QUOTA_RELAY_ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


@app.get("/api/admin/quota-relay/status")
def get_quota_relay_status(user: dict = Depends(require_admin)):
    env = _read_relay_env()
    token = env.get("RELAY_TOKEN", "")
    data_file = Path(env.get("DATA_FILE", str(QUOTA_RELAY_DEFAULT_DATA)))

    health = {"online": False, "hasSnapshot": False, "pushedAt": None}
    try:
        with urllib.request.urlopen("http://127.0.0.1:8787/health", timeout=2) as r:
            h = json.loads(r.read().decode("utf-8"))
            health = {
                "online": h.get("status") == "ok",
                "hasSnapshot": bool(h.get("hasSnapshot")),
                "pushedAt": h.get("pushedAt"),
            }
    except Exception:
        pass

    snapshot = {"exists": False, "size": 0, "mtime": 0, "modelCount": 0}
    if data_file.is_file():
        st = data_file.stat()
        model_count = 0
        try:
            raw = json.loads(data_file.read_text(encoding="utf-8"))
            configs = (
                raw.get("userStatus", {})
                .get("cascadeModelConfigData", {})
                .get("clientModelConfigs")
            )
            if isinstance(configs, list):
                model_count = len(configs)
            elif isinstance(raw.get("models"), dict):
                model_count = len(raw["models"])
            elif isinstance(raw.get("items"), list):
                model_count = len(raw["items"])
        except Exception:
            pass
        snapshot = {
            "exists": True,
            "size": st.st_size,
            "mtime": int(st.st_mtime),
            "modelCount": model_count,
        }

    return {
        "configured": QUOTA_RELAY_ENV_PATH.is_file(),
        "token": token,
        "health": health,
        "snapshot": snapshot,
    }


@app.put("/api/admin/quota-relay/token")
async def update_quota_relay_token(request: Request, user: dict = Depends(require_admin)):
    body = await request.json()
    if body.get("generate"):
        new_token = secrets.token_urlsafe(24)
    else:
        new_token = str(body.get("token", "")).strip()
    if len(new_token) < 8:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="RELAY_TOKEN 长度至少 8 位")
    if any(ch in new_token for ch in (chr(10), chr(13))):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="RELAY_TOKEN 不能包含换行符")

    if not QUOTA_RELAY_ENV_PATH.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="未找到中转配置文件")

    lines = QUOTA_RELAY_ENV_PATH.read_text(encoding="utf-8").splitlines()
    replaced = False
    new_lines = []
    for line in lines:
        if line.strip().startswith("RELAY_TOKEN="):
            new_lines.append(f"RELAY_TOKEN={new_token}")
            replaced = True
        else:
            new_lines.append(line)
    if not replaced:
        new_lines.append(f"RELAY_TOKEN={new_token}")
    QUOTA_RELAY_ENV_PATH.write_text(chr(10).join(new_lines) + chr(10), encoding="utf-8")

    res = subprocess.run(["systemctl", "restart", "gemini-quota-relay"], capture_output=True, text=True, timeout=15)
    if res.returncode != 0:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"重启中转服务失败: {res.stderr.strip()}")
    return {"ok": True, "token": new_token}


# ---------- Admin: Modules & Settings ----------
@app.get("/api/admin/modules")
def admin_list_modules(_: dict = Depends(require_admin)):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, name, tag, status, visibility, description, url, hint, sort_order
            FROM modules
            ORDER BY sort_order ASC, rowid ASC
            """
        ).fetchall()
    return {"modules": [dict(r) for r in rows]}


@app.post("/api/admin/modules")
def admin_create_module(body: ModulePayload, _: dict = Depends(require_admin)):
    mod_id = (body.id or "").strip() or f"mod-{secrets.token_hex(4)}"
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM modules WHERE id = ?", (mod_id,)).fetchone()
        if exists:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="模块 ID 已存在")
        conn.execute(
            """
            INSERT INTO modules (id, name, tag, status, visibility, description, url, hint, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                mod_id,
                body.name.strip(),
                body.tag.strip(),
                body.status,
                body.visibility,
                body.description.strip(),
                body.url.strip(),
                body.hint.strip(),
                body.sort_order,
            ),
        )
    return {"id": mod_id, "ok": True}


@app.put("/api/admin/modules/{module_id}")
def admin_update_module(module_id: str, body: ModulePayload, _: dict = Depends(require_admin)):
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM modules WHERE id = ?", (module_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模块不存在")
        conn.execute(
            """
            UPDATE modules
            SET name = ?, tag = ?, status = ?, visibility = ?, description = ?, url = ?, hint = ?, sort_order = ?
            WHERE id = ?
            """,
            (
                body.name.strip(),
                body.tag.strip(),
                body.status,
                body.visibility,
                body.description.strip(),
                body.url.strip(),
                body.hint.strip(),
                body.sort_order,
                module_id,
            ),
        )
    return {"ok": True}


@app.delete("/api/admin/modules/{module_id}")
def admin_delete_module(module_id: str, _: dict = Depends(require_admin)):
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM modules WHERE id = ?", (module_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="模块不存在")
    return {"ok": True}


@app.put("/api/admin/settings")
def admin_update_settings(body: SiteSettingsPayload, _: dict = Depends(require_admin)):
    data = body.model_dump()
    data["thMapDataBaseUrl"] = (data.get("thMapDataBaseUrl") or "").strip().rstrip("/") or "/th-map/data"
    with get_conn() as conn:
        for k, v in data.items():
            conn.execute(
                "INSERT INTO site_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (k, str(v).strip()),
            )
    return {"ok": True}


# ---------- Admin: Users ----------
@app.get("/api/admin/users")
def admin_list_users(_: dict = Depends(require_admin)):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, username, display_name, role, is_active, created_at, updated_at
            FROM users
            ORDER BY id ASC
            """
        ).fetchall()
    return {
        "users": [
            {
                "id": r["id"],
                "username": r["username"],
                "display_name": r["display_name"],
                "role": r["role"],
                "is_active": bool(r["is_active"]),
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
    }


@app.post("/api/admin/users")
def admin_create_user(body: UserCreatePayload, _: dict = Depends(require_admin)):
    username = body.username.strip()
    if not USERNAME_RE.match(username):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户名需为 3~32 位字母、数字、下划线、点或短横线",
        )
    now = utc_now_iso()
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
        if exists:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="用户名已存在")
        cur = conn.execute(
            """
            INSERT INTO users (username, display_name, password_hash, role, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (username, body.display_name.strip() or username, hash_password(body.password), body.role, now, now),
        )
        new_id = cur.lastrowid
    return {"id": new_id, "ok": True}


@app.put("/api/admin/users/{user_id}")
def admin_update_user(user_id: int, body: UserUpdatePayload, current_admin: dict = Depends(require_admin)):
    with get_conn() as conn:
        target = conn.execute("SELECT id, role, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

        if user_id == current_admin["id"]:
            if body.is_active is False:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能禁用当前登录的管理员账号")
            if body.role is not None and body.role != "admin":
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能降级当前登录的管理员账号")

        updates: list[str] = []
        params: list[object] = []

        if body.display_name is not None:
            updates.append("display_name = ?")
            params.append(body.display_name.strip())
        if body.role is not None:
            updates.append("role = ?")
            params.append(body.role)
        if body.is_active is not None:
            updates.append("is_active = ?")
            params.append(1 if body.is_active else 0)
        if body.password is not None:
            updates.append("password_hash = ?")
            params.append(hash_password(body.password))

        if updates:
            updates.append("updated_at = ?")
            params.append(utc_now_iso())
            params.append(user_id)
            conn.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?", params)

    return {"ok": True}


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(user_id: int, current_admin: dict = Depends(require_admin)):
    if user_id == current_admin["id"]:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不能删除当前登录的管理员账号")
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    return {"ok": True}
