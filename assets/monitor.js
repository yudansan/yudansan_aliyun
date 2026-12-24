const state = {
  timer: null,
  intervalMs: 5000,
  procSort: "cpu",
  latestData: null
};

function formatBytes(bytes, decimals = 1) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const k = 1024;
  const sizes = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(sizes.length - 1, Math.floor(Math.log(bytes) / Math.log(k)));
  return `${(bytes / Math.pow(k, i)).toFixed(decimals)} ${sizes[i]}`;
}

function formatRate(bps) {
  if (!Number.isFinite(bps) || bps <= 0) return "0 B/s";
  const k = 1024;
  const sizes = ["B/s", "KB/s", "MB/s", "GB/s"];
  const i = Math.min(sizes.length - 1, Math.floor(Math.log(bps) / Math.log(k)));
  return `${(bps / Math.pow(k, i)).toFixed(i === 0 ? 0 : 1)} ${sizes[i]}`;
}

function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "--";
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (d > 0) return `${d}天 ${h}小时 ${m}分`;
  if (h > 0) return `${h}小时 ${m}分`;
  if (m > 0) return `${m}分 ${s}秒`;
  return `${s}秒`;
}

function applyBarColor(el, percent) {
  if (!el) return;
  el.style.width = `${Math.max(0, Math.min(100, percent))}%`;
  el.classList.remove("is-warn", "is-danger");
  if (percent >= 85) {
    el.classList.add("is-danger");
  } else if (percent >= 70) {
    el.classList.add("is-warn");
  }
}

function setStatus(mode, text) {
  const pill = document.getElementById("monitor-status-pill");
  const label = document.getElementById("monitor-status-text");
  if (!pill || !label) return;
  pill.classList.remove("is-warn", "is-error");
  if (mode === "warn") pill.classList.add("is-warn");
  if (mode === "error") pill.classList.add("is-error");
  label.textContent = text;
}

function showBanner(title, desc) {
  const banner = document.getElementById("monitor-banner");
  const content = document.getElementById("monitor-content");
  if (banner) {
    document.getElementById("banner-title").textContent = title;
    document.getElementById("banner-desc").textContent = desc;
    banner.hidden = false;
  }
  if (content) content.hidden = true;
}

function hideBanner() {
  const banner = document.getElementById("monitor-banner");
  const content = document.getElementById("monitor-content");
  if (banner) banner.hidden = true;
  if (content) content.hidden = false;
}

function renderTrendChart(svgId, axisId, history, seriesConfigs, maxValueFixed = null, unitFormatter = (v) => `${v}`) {
  const svg = document.getElementById(svgId);
  const axisEl = document.getElementById(axisId);
  if (!svg) return;

  const width = 600;
  const height = 200;
  const pad = { top: 14, right: 12, bottom: 16, left: 46 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  if (!Array.isArray(history) || history.length === 0) {
    svg.innerHTML = `<text x="300" y="105" text-anchor="middle" fill="#94a3b8" font-size="13">等待采样数据…</text>`;
    if (axisEl) axisEl.innerHTML = "";
    return;
  }

  let maxVal = maxValueFixed;
  if (maxVal === null) {
    let peak = 0;
    history.forEach((pt) => {
      seriesConfigs.forEach((s) => {
        const val = Number(pt[s.key] || 0);
        if (val > peak) peak = val;
      });
    });
    maxVal = peak > 0 ? peak * 1.18 : 1024;
  }

  const gridLines = [0, 0.25, 0.5, 0.75, 1].map((ratio) => {
    const y = pad.top + plotH * (1 - ratio);
    const valLabel = unitFormatter(maxVal * ratio);
    return `
      <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}"
        stroke="hsl(214, 24%, 92%)" stroke-width="1" />
      <text x="${pad.left - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end"
        fill="hsl(215, 14%, 58%)" font-size="10">${valLabel}</text>
    `;
  });

  const n = history.length;
  const paths = seriesConfigs.map((s) => {
    const pts = history.map((pt, idx) => {
      const x = n === 1 ? pad.left + plotW : pad.left + (idx / (n - 1)) * plotW;
      const val = Math.max(0, Math.min(maxVal, Number(pt[s.key] || 0)));
      const y = pad.top + plotH * (1 - val / maxVal);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const linePath = `M ${pts.join(" L ")}`;
    const firstX = n === 1 ? pad.left + plotW : pad.left;
    const lastX = pad.left + plotW;
    const baseY = (pad.top + plotH).toFixed(1);
    const areaPath = `${linePath} L ${lastX.toFixed(1)},${baseY} L ${firstX.toFixed(1)},${baseY} Z`;
    return `
      <path d="${areaPath}" fill="${s.fill}" />
      <path d="${linePath}" fill="none" stroke="${s.stroke}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
    `;
  });

  svg.innerHTML = `${gridLines.join("")}${paths.join("")}`;

  if (axisEl) {
    const first = history[0]?.time || "";
    const mid = history[Math.floor(history.length / 2)]?.time || "";
    const last = history[history.length - 1]?.time || "";
    axisEl.innerHTML = `<span>${first}</span><span>${mid}</span><span>${last}</span>`;
  }
}

function renderSystemKv(data) {
  const container = document.getElementById("system-kv-list");
  if (!container) return;
  const sys = data.system || {};
  const portal = data.portal || {};
  const th = portal.th_map_files || {};

  const thSummary = ["servers.json", "transfer_flows.json", "activity_schedule.json"]
    .map((f) => `${f.replace(".json", "")}: ${th[f]?.exists ? formatBytes(th[f].size) : "未上传"}`)
    .join(" · ");

  const items = [
    ["主机名", sys.hostname || "--"],
    ["操作系统", `${sys.os || "--"} (${sys.arch || "--"})`],
    ["服务器时间", sys.server_time || "--"],
    ["Python 版本", sys.python || "--"],
    ["Portal 运行时长", formatDuration(portal.app_uptime_seconds)],
    ["Portal 内存占用", portal.app_memory_bytes ? formatBytes(portal.app_memory_bytes) : "--"],
    ["SQLite 数据库", formatBytes(portal.db_size_bytes || 0)],
    ["TH Map 数据状态", thSummary]
  ];

  container.innerHTML = items
    .map(
      ([k, v]) => `
      <div class="kv-item">
        <dt>${k}</dt>
        <dd>${v}</dd>
      </div>`
    )
    .join("");
}

function renderDisksAndCores(data) {
  const disksEl = document.getElementById("disks-list");
  const coresEl = document.getElementById("cores-grid");

  if (disksEl) {
    const disks = Array.isArray(data.disks) ? data.disks : [];
    if (disks.length === 0) {
      disksEl.innerHTML = `<div class="table-empty">未检测到可用磁盘分区</div>`;
    } else {
      disksEl.innerHTML = disks
        .map((d) => {
          const barCls = d.percent >= 85 ? "is-danger" : d.percent >= 70 ? "is-warn" : "";
          return `
            <div class="disk-row">
              <div class="disk-row-top">
                <div>
                  <span class="disk-mount">${d.mount}</span>
                  <span class="disk-fs">${d.fstype}</span>
                </div>
                <span class="disk-size">${formatBytes(d.used)} / ${formatBytes(d.total)} (${d.percent}%)</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill ${barCls}" style="width: ${Math.min(100, d.percent)}%"></div>
              </div>
            </div>`;
        })
        .join("");
    }
  }

  if (coresEl) {
    const cores = Array.isArray(data.cpu?.per_core) ? data.cpu.per_core : [];
    if (cores.length === 0) {
      coresEl.innerHTML = `<span class="kpi-delta">暂无核心数据</span>`;
    } else {
      coresEl.innerHTML = cores
        .map((pct, idx) => {
          const barCls = pct >= 85 ? "is-danger" : pct >= 70 ? "is-warn" : "";
          return `
            <div class="core-chip">
              <div class="core-chip-top">
                <span>CPU ${idx}</span>
                <strong>${pct}%</strong>
              </div>
              <div class="progress-track">
                <div class="progress-fill ${barCls}" style="width: ${Math.min(100, pct)}%"></div>
              </div>
            </div>`;
        })
        .join("");
    }
  }
}

function renderProcesses(data) {
  const tbody = document.getElementById("processes-tbody");
  const desc = document.getElementById("processes-desc");
  if (!tbody) return;

  const procsObj = data.processes;
  if (!procsObj) {
    tbody.innerHTML = `<tr><td colspan="6" class="table-empty">当前采集器未提供进程列表</td></tr>`;
    return;
  }

  const list = state.procSort === "memory" ? procsObj.by_memory : procsObj.by_cpu;
  if (!Array.isArray(list) || list.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="table-empty">未安装 psutil 或无权读取进程列表</td></tr>`;
    if (desc) desc.textContent = "在 Docker/安装 psutil 环境下可展示 Top 进程";
    return;
  }

  if (desc) desc.textContent = `展示占用前 ${list.length} 个活跃进程`;
  tbody.innerHTML = list
    .map(
      (p) => `
      <tr>
        <td>${p.pid ?? "--"}</td>
        <td><strong>${p.name}</strong></td>
        <td>${p.status || "--"}</td>
        <td>${Number(p.cpu_percent || 0).toFixed(1)}%</td>
        <td>${Number(p.memory_percent || 0).toFixed(1)}%</td>
        <td>${formatBytes(p.memory_bytes || 0)}</td>
      </tr>`
    )
    .join("");
}

function renderMetrics(data) {
  state.latestData = data;
  hideBanner();

  const sys = data.system || {};
  const cpu = data.cpu || {};
  const mem = data.memory || {};
  const net = data.network || {};
  const disks = Array.isArray(data.disks) ? data.disks : [];
  const rootDisk = disks.find((d) => d.mount === "/") || disks[0];

  document.getElementById("host-title").textContent = `${sys.hostname || "云服务器"} · 运行态势`;
  document.getElementById("host-subtitle").textContent = `${sys.os || ""} · ${sys.arch || ""} · ${cpu.logical_cores || 1} 逻辑核心`;
  document.getElementById("badge-collector").textContent = data.collector || "--";
  document.getElementById("badge-uptime").textContent = formatDuration(sys.uptime_seconds);
  document.getElementById("badge-updated").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false });

  // KPI: CPU
  document.getElementById("kpi-cpu-val").textContent = `${Number(cpu.percent || 0).toFixed(1)}%`;
  document.getElementById("kpi-cpu-cores").textContent = `${cpu.physical_cores || 1}P / ${cpu.logical_cores || 1}L 核`;
  const load = cpu.load_avg || {};
  document.getElementById("kpi-cpu-load").textContent = `负载 ${load["1m"] ?? 0} / ${load["5m"] ?? 0} / ${load["15m"] ?? 0}`;
  applyBarColor(document.getElementById("kpi-cpu-bar"), Number(cpu.percent || 0));

  // KPI: Memory
  document.getElementById("kpi-mem-val").textContent = `${Number(mem.percent || 0).toFixed(1)}%`;
  document.getElementById("kpi-mem-detail").textContent = `${formatBytes(mem.used)} / ${formatBytes(mem.total)}`;
  document.getElementById("kpi-mem-swap").textContent =
    mem.swap_total > 0 ? `Swap ${mem.swap_percent}%` : "未启用 Swap";
  applyBarColor(document.getElementById("kpi-mem-bar"), Number(mem.percent || 0));

  // KPI: Disk
  if (rootDisk) {
    document.getElementById("kpi-disk-mount").textContent = rootDisk.mount;
    document.getElementById("kpi-disk-val").textContent = `${Number(rootDisk.percent || 0).toFixed(1)}%`;
    document.getElementById("kpi-disk-detail").textContent = `${formatBytes(rootDisk.used)} / ${formatBytes(rootDisk.total)}`;
    applyBarColor(document.getElementById("kpi-disk-bar"), Number(rootDisk.percent || 0));
  }

  // KPI: Network
  document.getElementById("kpi-net-rx").textContent = `↓ ${formatRate(net.rx_bps || 0)}`;
  document.getElementById("kpi-net-tx").textContent = `↑ ${formatRate(net.tx_bps || 0)}`;
  document.getElementById("kpi-net-total").textContent = `累计 ↓${formatBytes(net.rx_bytes_total)} / ↑${formatBytes(net.tx_bytes_total)}`;
  const ifaces = Array.isArray(net.interfaces) ? net.interfaces.map((i) => i.name) : [];
  document.getElementById("kpi-net-ifaces").textContent = `活跃网卡: ${ifaces.length ? ifaces.join(", ") : "无外部网卡"}`;

  // Charts
  const history = Array.isArray(data.history) ? data.history : [];
  renderTrendChart(
    "chart-compute",
    "axis-compute",
    history,
    [
      { key: "cpu_percent", stroke: "hsl(221, 83%, 53%)", fill: "hsla(221, 83%, 53%, 0.10)" },
      { key: "mem_percent", stroke: "hsl(152, 69%, 38%)", fill: "hsla(152, 69%, 38%, 0.08)" }
    ],
    100,
    (v) => `${Math.round(v)}%`
  );

  renderTrendChart(
    "chart-network",
    "axis-network",
    history,
    [
      { key: "rx_bps", stroke: "hsl(221, 83%, 53%)", fill: "hsla(221, 83%, 53%, 0.10)" },
      { key: "tx_bps", stroke: "hsl(152, 69%, 38%)", fill: "hsla(152, 69%, 38%, 0.08)" }
    ],
    null,
    (v) => formatRate(v).replace("/s", "")
  );

  renderSystemKv(data);
  renderDisksAndCores(data);
  renderProcesses(data);
}

async function fetchMetrics() {
  try {
    const res = await fetch(`/api/monitor/metrics?_t=${Date.now()}`, {
      cache: "no-store",
      credentials: "same-origin"
    });
    if (res.status === 401) {
      setStatus("warn", "需要登录");
      showBanner("需要登录后查看", "当前云服务器监控设置为「仅登录可见」，请返回入口首页登录后再访问。");
      stopAutoRefresh();
      return;
    }
    if (res.status === 403) {
      setStatus("error", "模块已停用");
      showBanner("监控模块已停用", "管理员已在后台停用该模块。");
      stopAutoRefresh();
      return;
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    setStatus("ok", state.intervalMs > 0 ? "实时采集中" : "已暂停自动刷新");
    renderMetrics(data);
  } catch (err) {
    setStatus("error", "连接异常");
    console.error("Monitor fetch failed:", err);
  }
}

function stopAutoRefresh() {
  if (state.timer) {
    clearInterval(state.timer);
    state.timer = null;
  }
}

function restartAutoRefresh() {
  stopAutoRefresh();
  if (state.intervalMs > 0) {
    state.timer = setInterval(fetchMetrics, state.intervalMs);
    setStatus("ok", "实时采集中");
  } else {
    setStatus("warn", "已暂停自动刷新");
  }
}

function init() {
  const select = document.getElementById("refresh-interval");
  const refreshBtn = document.getElementById("refresh-now-btn");

  select?.addEventListener("change", (e) => {
    state.intervalMs = Number(e.target.value || 0);
    restartAutoRefresh();
  });

  refreshBtn?.addEventListener("click", () => {
    fetchMetrics();
  });

  document.querySelectorAll("[data-proc-sort]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.procSort = btn.getAttribute("data-proc-sort") || "cpu";
      document.querySelectorAll("[data-proc-sort]").forEach((b) => b.classList.remove("is-active"));
      btn.classList.add("is-active");
      if (state.latestData) renderProcesses(state.latestData);
    });
  });

  fetchMetrics();
  restartAutoRefresh();
}

document.addEventListener("DOMContentLoaded", init);
