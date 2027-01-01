from __future__ import annotations

import os
import platform
import shutil
import socket
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

try:
    import psutil  # type: ignore
except ImportError:  # pragma: no cover - fallback when psutil is unavailable
    psutil = None

from server.db import get_db_path, get_th_map_data_dir

HISTORY_MAX_POINTS = 180  # 15 minutes at 5s interval
SAMPLE_INTERVAL_SECONDS = 5


@dataclass
class _NetSample:
    ts: float
    rx_bytes: int
    tx_bytes: int


@dataclass
class _CpuTimes:
    total: int
    idle: int


class ServerMonitor:
    def __init__(self) -> None:
        self._lock = Lock()
        self._history: deque[dict[str, Any]] = deque(maxlen=HISTORY_MAX_POINTS)
        self._last_net: _NetSample | None = None
        self._last_cpu_total: _CpuTimes | None = None
        self._last_cpu_cores: dict[str, _CpuTimes] = {}
        self._process_start_ts = time.time()

        # Prime initial baseline so the first API call has valid deltas
        if psutil is not None:
            try:
                psutil.cpu_percent(interval=None, percpu=True)
            except Exception:
                pass
        else:
            self._read_proc_cpu_usage()
        self._read_net_totals()

    def _read_proc_cpu_usage(self) -> tuple[float, list[float]]:
        total_pct = 0.0
        core_pcts: list[float] = []
        try:
            lines = Path("/proc/stat").read_text(encoding="utf-8").splitlines()
        except Exception:
            return total_pct, core_pcts

        for line in lines:
            if not line.startswith("cpu"):
                continue
            parts = line.split()
            label = parts[0]
            nums = [int(x) for x in parts[1:] if x.isdigit()]
            if len(nums) < 4:
                continue
            idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
            total = sum(nums)

            if label == "cpu":
                prev = self._last_cpu_total
                self._last_cpu_total = _CpuTimes(total=total, idle=idle)
                if prev is not None and total > prev.total:
                    dt = total - prev.total
                    di = idle - prev.idle
                    total_pct = round(max(0.0, min(100.0, (1.0 - di / dt) * 100.0)), 1)
            else:
                prev_core = self._last_cpu_cores.get(label)
                self._last_cpu_cores[label] = _CpuTimes(total=total, idle=idle)
                if prev_core is not None and total > prev_core.total:
                    dt = total - prev_core.total
                    di = idle - prev_core.idle
                    core_pcts.append(round(max(0.0, min(100.0, (1.0 - di / dt) * 100.0)), 1))
                else:
                    core_pcts.append(0.0)
        return total_pct, core_pcts

    def _read_net_totals(self) -> tuple[int, int, list[dict[str, Any]]]:
        interfaces: list[dict[str, Any]] = []
        rx_total = 0
        tx_total = 0

        if psutil is not None:
            try:
                per_nic = psutil.net_io_counters(pernic=True)
                for name, stats in sorted(per_nic.items()):
                    if name == "lo" or name.startswith("veth"):
                        continue
                    rx_total += stats.bytes_recv
                    tx_total += stats.bytes_sent
                    interfaces.append(
                        {
                            "name": name,
                            "rx_bytes": stats.bytes_recv,
                            "tx_bytes": stats.bytes_sent,
                            "rx_packets": stats.packets_recv,
                            "tx_packets": stats.packets_sent,
                        }
                    )
                return rx_total, tx_total, interfaces
            except Exception:
                pass

        try:
            lines = Path("/proc/net/dev").read_text(encoding="utf-8").splitlines()[2:]
            for line in lines:
                if ":" not in line:
                    continue
                name, rest = line.split(":", 1)
                name = name.strip()
                if name == "lo" or name.startswith("veth"):
                    continue
                cols = rest.split()
                if len(cols) < 10:
                    continue
                rx_b = int(cols[0])
                rx_p = int(cols[1])
                tx_b = int(cols[8])
                tx_p = int(cols[9])
                rx_total += rx_b
                tx_total += tx_b
                interfaces.append(
                    {
                        "name": name,
                        "rx_bytes": rx_b,
                        "tx_bytes": tx_b,
                        "rx_packets": rx_p,
                        "tx_packets": tx_p,
                    }
                )
        except Exception:
            pass
        return rx_total, tx_total, interfaces

    def _get_cpu_info(self) -> dict[str, Any]:
        logical = os.cpu_count() or 1
        physical = logical
        load_1, load_5, load_15 = (0.0, 0.0, 0.0)
        try:
            load_1, load_5, load_15 = os.getloadavg()
        except (AttributeError, OSError):
            pass

        if psutil is not None:
            try:
                per_cpu = psutil.cpu_percent(interval=None, percpu=True)
                total_pct = round(sum(per_cpu) / len(per_cpu), 1) if per_cpu else round(psutil.cpu_percent(interval=None), 1)
                physical = psutil.cpu_count(logical=False) or logical
                logical = psutil.cpu_count(logical=True) or logical
            except Exception:
                total_pct, per_cpu = self._read_proc_cpu_usage()
        else:
            total_pct, per_cpu = self._read_proc_cpu_usage()

        return {
            "percent": total_pct,
            "per_core": per_cpu,
            "logical_cores": logical,
            "physical_cores": physical,
            "load_avg": {
                "1m": round(load_1, 2),
                "5m": round(load_5, 2),
                "15m": round(load_15, 2),
            },
        }

    def _get_memory_info(self) -> dict[str, Any]:
        if psutil is not None:
            try:
                vm = psutil.virtual_memory()
                sw = psutil.swap_memory()
                return {
                    "total": vm.total,
                    "used": vm.used,
                    "available": vm.available,
                    "percent": round(vm.percent, 1),
                    "swap_total": sw.total,
                    "swap_used": sw.used,
                    "swap_percent": round(sw.percent, 1),
                }
            except Exception:
                pass

        meminfo: dict[str, int] = {}
        try:
            for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
                if ":" not in line:
                    continue
                key, val = line.split(":", 1)
                num = val.strip().split()[0]
                if num.isdigit():
                    meminfo[key] = int(num) * 1024
        except Exception:
            pass

        total = meminfo.get("MemTotal", 0)
        avail = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        used = max(0, total - avail)
        pct = round((used / total) * 100.0, 1) if total > 0 else 0.0
        swap_total = meminfo.get("SwapTotal", 0)
        swap_free = meminfo.get("SwapFree", 0)
        swap_used = max(0, swap_total - swap_free)
        swap_pct = round((swap_used / swap_total) * 100.0, 1) if swap_total > 0 else 0.0
        return {
            "total": total,
            "used": used,
            "available": avail,
            "percent": pct,
            "swap_total": swap_total,
            "swap_used": swap_used,
            "swap_percent": swap_pct,
        }

    def _get_disks_info(self) -> list[dict[str, Any]]:
        disks: list[dict[str, Any]] = []
        seen_mounts: set[str] = set()

        if psutil is not None:
            try:
                ignore_fs = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs", "cgroup", "cgroup2"}
                for part in psutil.disk_partitions(all=False):
                    if part.fstype in ignore_fs:
                        continue
                    if part.mountpoint in seen_mounts:
                        continue
                    try:
                        usage = psutil.disk_usage(part.mountpoint)
                    except PermissionError:
                        continue
                    seen_mounts.add(part.mountpoint)
                    disks.append(
                        {
                            "mount": part.mountpoint,
                            "device": part.device,
                            "fstype": part.fstype,
                            "total": usage.total,
                            "used": usage.used,
                            "free": usage.free,
                            "percent": round(usage.percent, 1),
                        }
                    )
            except Exception:
                pass

        if not disks:
            for candidate in ("/", "/app/data"):
                p = Path(candidate)
                if p.exists() and candidate not in seen_mounts:
                    try:
                        du = shutil.disk_usage(p)
                        seen_mounts.add(candidate)
                        pct = round((du.used / du.total) * 100.0, 1) if du.total > 0 else 0.0
                        disks.append(
                            {
                                "mount": candidate,
                                "device": "rootfs",
                                "fstype": "ext4",
                                "total": du.total,
                                "used": du.used,
                                "free": du.free,
                                "percent": pct,
                            }
                        )
                    except OSError:
                        pass
        return disks

    def _get_uptime_seconds(self) -> int:
        if psutil is not None:
            try:
                return max(0, int(time.time() - psutil.boot_time()))
            except Exception:
                pass
        try:
            raw = Path("/proc/uptime").read_text(encoding="utf-8").split()[0]
            return max(0, int(float(raw)))
        except Exception:
            return max(0, int(time.time() - self._process_start_ts))

    def _get_top_processes(self, limit: int = 8) -> dict[str, list[dict[str, Any]]]:
        if psutil is None:
            return {"by_cpu": [], "by_memory": []}

        procs: list[dict[str, Any]] = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "memory_info", "status"]):
            try:
                info = p.info
                mem_info = info.get("memory_info")
                rss = mem_info.rss if mem_info else 0
                procs.append(
                    {
                        "pid": info.get("pid"),
                        "name": info.get("name") or "unknown",
                        "cpu_percent": round(float(info.get("cpu_percent") or 0.0), 1),
                        "memory_percent": round(float(info.get("memory_percent") or 0.0), 1),
                        "memory_bytes": rss,
                        "status": info.get("status") or "",
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        by_cpu = sorted(procs, key=lambda x: (x["cpu_percent"], x["memory_bytes"]), reverse=True)[:limit]
        by_memory = sorted(procs, key=lambda x: (x["memory_bytes"], x["cpu_percent"]), reverse=True)[:limit]
        return {"by_cpu": by_cpu, "by_memory": by_memory}

    def _get_portal_status(self) -> dict[str, Any]:
        db_path = get_db_path()
        db_size = db_path.stat().st_size if db_path.is_file() else 0

        th_dir = get_th_map_data_dir()
        th_files = {}
        for name in ("servers.json", "transfer_flows.json", "activity_schedule.json", "world_boss_index.json", "kvk_world_boss_index.json"):
            fp = th_dir / name
            th_files[name] = {
                "exists": fp.is_file(),
                "size": fp.stat().st_size if fp.is_file() else 0,
            }

        proc_rss = 0
        if psutil is not None:
            try:
                proc_rss = psutil.Process(os.getpid()).memory_info().rss
            except Exception:
                proc_rss = 0

        return {
            "app_uptime_seconds": max(0, int(time.time() - self._process_start_ts)),
            "app_memory_bytes": proc_rss,
            "db_size_bytes": db_size,
            "th_map_files": th_files,
        }

    def sample(self, include_processes: bool = False) -> dict[str, Any]:
        with self._lock:
            now = time.time()
            now_iso = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            cpu = self._get_cpu_info()
            memory = self._get_memory_info()
            disks = self._get_disks_info()
            rx_total, tx_total, interfaces = self._read_net_totals()

            rx_rate = 0.0
            tx_rate = 0.0
            if self._last_net is not None:
                dt = now - self._last_net.ts
                if dt > 0.2:
                    rx_rate = max(0.0, (rx_total - self._last_net.rx_bytes) / dt)
                    tx_rate = max(0.0, (tx_total - self._last_net.tx_bytes) / dt)
            self._last_net = _NetSample(ts=now, rx_bytes=rx_total, tx_bytes=tx_total)

            point = {
                "ts": int(now),
                "time": datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S"),
                "cpu_percent": cpu["percent"],
                "mem_percent": memory["percent"],
                "rx_bps": round(rx_rate, 1),
                "tx_bps": round(tx_rate, 1),
            }
            self._history.append(point)

            uptime_sec = self._get_uptime_seconds()
            uname = platform.uname()

            payload: dict[str, Any] = {
                "timestamp": now_iso,
                "collector": "psutil" if psutil is not None else "procfs",
                "system": {
                    "hostname": socket.gethostname(),
                    "os": f"{uname.system} {uname.release}",
                    "arch": uname.machine,
                    "python": platform.python_version(),
                    "uptime_seconds": uptime_sec,
                    "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
                "cpu": cpu,
                "memory": memory,
                "disks": disks,
                "network": {
                    "rx_bytes_total": rx_total,
                    "tx_bytes_total": tx_total,
                    "rx_bps": round(rx_rate, 1),
                    "tx_bps": round(tx_rate, 1),
                    "interfaces": interfaces,
                },
                "portal": self._get_portal_status(),
                "history": list(self._history),
            }

            if include_processes:
                payload["processes"] = self._get_top_processes()

            return payload


monitor_service = ServerMonitor()
