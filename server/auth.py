from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

PBKDF2_ITERATIONS = 120_000
SESSION_TTL_SECONDS = 7 * 24 * 3600
SESSION_COOKIE_NAME = "portal_session"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt, digest_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(dk.hex(), digest_hex)
    except Exception:
        return False


def get_secret_key(data_dir: Path) -> bytes:
    env_key = os.environ.get("PORTAL_SECRET_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")

    secret_file = data_dir / ".secret_key"
    if secret_file.exists():
        raw = secret_file.read_text(encoding="utf-8").strip()
        if raw:
            return raw.encode("utf-8")

    data_dir.mkdir(parents=True, exist_ok=True)
    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    return generated.encode("utf-8")


def create_session_token(user_id: int, username: str, role: str, secret_key: bytes) -> str:
    payload = {
        "uid": user_id,
        "usr": username,
        "role": role,
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret_key, b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_session_token(token: str, secret_key: bytes) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.split(".", 1)
        expected_sig = hmac.new(secret_key, b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padding = "=" * (-len(b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode((b64 + padding).encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


import threading


class LoginRateLimiter:
    """基于滑动窗口与冷却锁定的内存级防暴力破解限流器。"""

    def __init__(
        self,
        window_seconds: int = 300,
        lock_seconds: int = 600,
        max_acct_attempts: int = 5,
        max_user_attempts: int = 10,
        max_ip_attempts: int = 15,
    ) -> None:
        self.window_seconds = window_seconds
        self.lock_seconds = lock_seconds
        self.max_acct_attempts = max_acct_attempts
        self.max_user_attempts = max_user_attempts
        self.max_ip_attempts = max_ip_attempts
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def _keys(self, ip: str, username: str) -> tuple[str, str, str]:
        norm_user = username.strip().lower()
        return (
            f"acct:{ip}:{norm_user}",
            f"user:{norm_user}",
            f"ip:{ip}",
        )

    def _prune(self, key: str, now: float) -> list[float]:
        cutoff = now - self.window_seconds
        items = [t for t in self._failures.get(key, []) if t > cutoff]
        if items:
            self._failures[key] = items
        else:
            self._failures.pop(key, None)
        return items

    def check_locked(self, ip: str, username: str) -> int:
        now = time.time()
        with self._lock:
            max_rem = 0
            for key in self._keys(ip, username):
                until = self._locked_until.get(key, 0.0)
                if until > now:
                    max_rem = max(max_rem, int(until - now) + 1)
                elif key in self._locked_until:
                    self._locked_until.pop(key, None)
            return max_rem

    def record_failure(self, ip: str, username: str) -> int:
        now = time.time()
        limits = (
            (self._keys(ip, username)[0], self.max_acct_attempts),
            (self._keys(ip, username)[1], self.max_user_attempts),
            (self._keys(ip, username)[2], self.max_ip_attempts),
        )
        with self._lock:
            locked_for = 0
            for key, limit in limits:
                items = self._prune(key, now)
                items.append(now)
                self._failures[key] = items
                if len(items) >= limit:
                    self._locked_until[key] = now + self.lock_seconds
                    self._failures.pop(key, None)
                    locked_for = self.lock_seconds
            return locked_for

    def record_success(self, ip: str, username: str) -> None:
        acct_key, user_key, _ = self._keys(ip, username)
        with self._lock:
            for key in (acct_key, user_key):
                self._failures.pop(key, None)
                self._locked_until.pop(key, None)
