let currentUser = null;
let cachedModules = [];
let cachedUsers = [];

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    cache: "no-store",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `请求失败 (${res.status})`);
  }
  return data;
}

function setMsg(el, text) {
  if (!el) return;
  if (!text) {
    el.hidden = true;
    el.textContent = "";
  } else {
    el.textContent = text;
    el.hidden = false;
  }
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.tab === tabName);
  });
  ["modules", "users", "settings", "password"].forEach((name) => {
    const panel = document.getElementById(`panel-${name}`);
    if (panel) panel.hidden = name !== tabName;
  });
}

function renderAuthBar() {
  const container = document.getElementById("admin-auth-actions");
  if (!container) return;
  container.innerHTML = "";
  if (!currentUser) return;

  const chip = document.createElement("span");
  chip.className = "user-chip";
  chip.textContent = `${currentUser.display_name || currentUser.username} (${currentUser.role === "admin" ? "管理员" : "成员"})`;
  container.appendChild(chip);

  const logoutBtn = document.createElement("button");
  logoutBtn.type = "button";
  logoutBtn.className = "btn-header-ghost";
  logoutBtn.id = "admin-logout-btn";
  logoutBtn.textContent = "退出";
  logoutBtn.addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    await bootstrap();
  });
  container.appendChild(logoutBtn);
}

function statusPill(status) {
  if (status === "active") return '<span class="pill pill-ok">已启用</span>';
  if (status === "disabled") return '<span class="pill pill-danger">已停用</span>';
  return '<span class="pill">预留入口</span>';
}

function visibilityPill(vis) {
  return vis === "auth"
    ? '<span class="pill pill-accent">仅登录</span>'
    : '<span class="pill">公开</span>';
}

function renderModulesTable() {
  const tbody = document.getElementById("modules-tbody");
  if (!tbody) return;
  tbody.innerHTML = "";

  cachedModules.forEach((mod) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${escapeHtml(mod.name)}</strong><br><small style="color:var(--text-muted)">${escapeHtml(mod.tag || "")}</small></td>
      <td>${statusPill(mod.status)}</td>
      <td>${visibilityPill(mod.visibility)}</td>
      <td><code>${escapeHtml(mod.url || "—")}</code></td>
      <td>${Number(mod.sort_order || 0)}</td>
      <td>
        <div class="row-actions">
          <button type="button" class="btn-sm" data-edit-mod="${escapeHtml(mod.id)}">编辑</button>
          <button type="button" class="btn-danger-sm" data-del-mod="${escapeHtml(mod.id)}">删除</button>
        </div>
      </td>
    `;
    tbody.appendChild(tr);
  });

  tbody.querySelectorAll("[data-edit-mod]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mod = cachedModules.find((m) => m.id === btn.dataset.editMod);
      if (mod) openModuleModal(mod);
    });
  });

  tbody.querySelectorAll("[data-del-mod]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.delMod;
      if (!confirm("确定要删除这个模块吗？")) return;
      try {
        await apiJson(`/api/admin/modules/${encodeURIComponent(id)}`, { method: "DELETE" });
        await loadAdminData();
      } catch (err) {
        alert(err.message);
      }
    });
  });
}

function renderUsersTable() {
  const tbody = document.getElementById("users-tbody");
  if (!tbody) return;
  tbody.innerHTML = "";

  cachedUsers.forEach((u) => {
    const isSelf = currentUser && u.id === currentUser.id;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><strong>${escapeHtml(u.username)}</strong>${isSelf ? ' <span class="pill">当前</span>' : ""}</td>
      <td>${escapeHtml(u.display_name || "")}</td>
      <td>${u.role === "admin" ? '<span class="pill pill-accent">管理员</span>' : '<span class="pill">成员</span>'}</td>
      <td>${u.is_active ? '<span class="pill pill-ok">正常</span>' : '<span class="pill pill-danger">已禁用</span>'}</td>
      <td>
        <div class="row-actions">
          <button type="button" class="btn-sm" data-edit-user="${u.id}">编辑</button>
          ${isSelf ? "" : `<button type="button" class="btn-sm" data-toggle-user="${u.id}">${u.is_active ? "禁用" : "启用"}</button>`}
          ${isSelf ? "" : `<button type="button" class="btn-danger-sm" data-del-user="${u.id}">删除</button>`}
        </div>
      </td>
    `;
    tbody.appendChild(tr);
  });

  tbody.querySelectorAll("[data-edit-user]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const u = cachedUsers.find((item) => item.id === Number(btn.dataset.editUser));
      if (u) openUserModal(u);
    });
  });

  tbody.querySelectorAll("[data-toggle-user]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const u = cachedUsers.find((item) => item.id === Number(btn.dataset.toggleUser));
      if (!u) return;
      try {
        await apiJson(`/api/admin/users/${u.id}`, {
          method: "PUT",
          body: JSON.stringify({ is_active: !u.is_active })
        });
        await loadAdminData();
      } catch (err) {
        alert(err.message);
      }
    });
  });

  tbody.querySelectorAll("[data-del-user]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = Number(btn.dataset.delUser);
      if (!confirm("确定要删除该账号吗？")) return;
      try {
        await apiJson(`/api/admin/users/${id}`, { method: "DELETE" });
        await loadAdminData();
      } catch (err) {
        alert(err.message);
      }
    });
  });
}

function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function openModuleModal(mod = null) {
  setMsg(document.getElementById("module-form-error"), "");
  document.getElementById("module-modal-title").textContent = mod ? "编辑模块" : "新增模块";
  document.getElementById("mod-edit-id").value = mod ? mod.id : "";
  document.getElementById("mod-name").value = mod ? mod.name : "";
  document.getElementById("mod-tag").value = mod ? mod.tag : "";
  document.getElementById("mod-status").value = mod ? mod.status : "active";
  document.getElementById("mod-visibility").value = mod ? mod.visibility : "public";
  document.getElementById("mod-url").value = mod ? mod.url : "";
  document.getElementById("mod-sort").value = mod ? mod.sort_order : cachedModules.length;
  document.getElementById("mod-desc").value = mod ? mod.description : "";
  document.getElementById("mod-hint").value = mod ? mod.hint : "";
  document.getElementById("module-modal").hidden = false;
}

function closeModuleModal() {
  document.getElementById("module-modal").hidden = true;
}

function openUserModal(user = null) {
  setMsg(document.getElementById("user-form-error"), "");
  document.getElementById("user-modal-title").textContent = user ? "编辑账号" : "新建账号";
  document.getElementById("user-edit-id").value = user ? String(user.id) : "";
  const unameInput = document.getElementById("user-username");
  unameInput.value = user ? user.username : "";
  unameInput.disabled = Boolean(user);
  document.getElementById("user-display").value = user ? user.display_name : "";
  document.getElementById("user-role").value = user ? user.role : "member";

  const pwdInput = document.getElementById("user-password");
  const pwdLabel = document.getElementById("user-password-label");
  pwdInput.value = "";
  pwdInput.required = !user;
  pwdLabel.textContent = user ? "重置密码（留空则不修改）" : "初始密码（至少 6 位）";

  document.getElementById("user-modal").hidden = false;
}

function closeUserModal() {
  document.getElementById("user-modal").hidden = true;
}


function fmtFileStatus(info) {
  if (!info || !info.exists) return "未上传";
  const kb = (info.size / 1024).toFixed(1);
  const dt = new Date(info.mtime * 1000).toLocaleString("zh-CN", { hour12: false });
  return `已上传 · ${kb} KB · ${dt}`;
}

async function refreshThMapStatus() {
  try {
    const res = await apiJson("/api/admin/th-map/status");
    const sEl = document.getElementById("thmap-status-servers");
    const tEl = document.getElementById("thmap-status-transfers");
    const aEl = document.getElementById("thmap-status-schedule");
    if (sEl) sEl.textContent = fmtFileStatus(res.files?.["servers.json"]);
    if (tEl) tEl.textContent = fmtFileStatus(res.files?.["transfer_flows.json"]);
    if (aEl) aEl.textContent = fmtFileStatus(res.files?.["activity_schedule.json"]);
  } catch (_) {}
}


function fmtRepoRev(info) {
  if (!info || !info.exists) return "未克隆";
  return `${info.rev} (${info.subject || ""})`;
}

async function refreshDeployStatus() {
  try {
    const res = await apiJson("/api/admin/deploy/status");
    const pEl = document.getElementById("deploy-rev-portal");
    const tEl = document.getElementById("deploy-rev-thmap");
    if (pEl) pEl.textContent = fmtRepoRev(res.yudansan_aliyun);
    if (tEl) tEl.textContent = fmtRepoRev(res.th_map);
  } catch (_) {}
}


function updateRelayCmd(token) {
  const pushUrl = `${window.location.origin}/quota-relay/push`;
  const pullUrl = `${window.location.origin}/quota-relay/quota`;
  const pushEl = document.getElementById("relay-push-url");
  const pullEl = document.getElementById("relay-pull-url");
  const cmdEl = document.getElementById("relay-install-cmd");
  if (pushEl) pushEl.value = pushUrl;
  if (pullEl) pullEl.value = pullUrl;
  if (cmdEl) {
    cmdEl.value = `.\\pc-bridge\\install_windows_task.ps1 -RelayUrl "${pushUrl}" -RelayToken "${token || ""}"`;
  }
}

async function refreshQuotaRelayStatus() {
  try {
    const res = await apiJson("/api/admin/quota-relay/status");
    const hEl = document.getElementById("relay-health-text");
    const sEl = document.getElementById("relay-snapshot-text");
    const tEl = document.getElementById("relay-token-input");
    if (hEl) {
      hEl.textContent = res.health?.online ? "运行中（127.0.0.1:8787）" : "未连接或已停止";
    }
    if (sEl) {
      const snap = res.snapshot || {};
      if (!snap.exists) {
        sEl.textContent = "尚未推送快照";
      } else {
        const kb = (snap.size / 1024).toFixed(1);
        const dt = new Date(snap.mtime * 1000).toLocaleString("zh-CN", { hour12: false });
        const mc = snap.modelCount ? ` · ${snap.modelCount} 个模型` : "";
        sEl.textContent = `已缓存 · ${kb} KB${mc} · ${dt}`;
      }
    }
    if (tEl) tEl.value = res.token || "";
    updateRelayCmd(res.token || "");
  } catch (_) {}
}

async function loadAdminData() {
  const portal = await apiJson("/api/portal");
  document.getElementById("set-siteTitle").value = portal.siteTitle || "";
  document.getElementById("set-brandName").value = portal.brandName || "";
  document.getElementById("set-headline").value = portal.headline || "";
  document.getElementById("set-subtitle").value = portal.subtitle || "";
  document.getElementById("set-footerNote").value = portal.footerNote || "";
  const thMapInput = document.getElementById("set-thMapDataBaseUrl");
  if (thMapInput) thMapInput.value = portal.thMapDataBaseUrl || "/th-map/data";

  if (currentUser && currentUser.role === "admin") {
    const [modRes, usrRes] = await Promise.all([
      apiJson("/api/admin/modules"),
      apiJson("/api/admin/users")
    ]);
    cachedModules = modRes.modules || [];
    cachedUsers = usrRes.users || [];
    renderModulesTable();
    renderUsersTable();
    document.getElementById("panel-thmap-data").hidden = false;
    document.getElementById("panel-deploy").hidden = false;
    document.getElementById("panel-quota-relay").hidden = false;
    await Promise.all([refreshThMapStatus(), refreshDeployStatus(), refreshQuotaRelayStatus()]);
  }
}

async function bootstrap() {
  const loginSection = document.getElementById("admin-login-section");
  const workspace = document.getElementById("admin-workspace");

  try {
    const [me, health] = await Promise.all([
      apiJson("/api/auth/me"),
      apiJson("/api/health").catch(() => null)
    ]);
    currentUser = me.user;
    const verEl = document.getElementById("admin-version");
    if (verEl && health && health.version) verEl.textContent = health.version;
  } catch {
    currentUser = null;
  }

  renderAuthBar();

  if (!currentUser) {
    loginSection.hidden = false;
    workspace.hidden = true;
    return;
  }

  loginSection.hidden = true;
  workspace.hidden = false;

  const isAdmin = currentUser.role === "admin";
  document.getElementById("tab-modules").hidden = !isAdmin;
  document.getElementById("tab-users").hidden = !isAdmin;
  document.getElementById("tab-settings").hidden = !isAdmin;

  if (isAdmin) {
    switchTab("modules");
    await loadAdminData();
  } else {
    switchTab("password");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("admin-login-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("admin-login-error");
    setMsg(errEl, "");
    try {
      await apiJson("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          username: document.getElementById("admin-login-username").value.trim(),
          password: document.getElementById("admin-login-password").value
        })
      });
      document.getElementById("admin-login-password").value = "";
      await bootstrap();
    } catch (err) {
      setMsg(errEl, err.message);
    }
  });

  document.getElementById("add-module-btn")?.addEventListener("click", () => openModuleModal(null));
  document.getElementById("module-modal-close")?.addEventListener("click", closeModuleModal);
  document.getElementById("module-modal-cancel")?.addEventListener("click", closeModuleModal);

  document.getElementById("module-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("module-form-error");
    setMsg(errEl, "");
    const editId = document.getElementById("mod-edit-id").value;
    const payload = {
      name: document.getElementById("mod-name").value.trim(),
      tag: document.getElementById("mod-tag").value.trim(),
      status: document.getElementById("mod-status").value,
      visibility: document.getElementById("mod-visibility").value,
      url: document.getElementById("mod-url").value.trim(),
      sort_order: Number(document.getElementById("mod-sort").value || 0),
      description: document.getElementById("mod-desc").value.trim(),
      hint: document.getElementById("mod-hint").value.trim()
    };
    try {
      if (editId) {
        await apiJson(`/api/admin/modules/${encodeURIComponent(editId)}`, {
          method: "PUT",
          body: JSON.stringify(payload)
        });
      } else {
        await apiJson("/api/admin/modules", {
          method: "POST",
          body: JSON.stringify(payload)
        });
      }
      closeModuleModal();
      await loadAdminData();
    } catch (err) {
      setMsg(errEl, err.message);
    }
  });

  document.getElementById("add-user-btn")?.addEventListener("click", () => openUserModal(null));
  document.getElementById("user-modal-close")?.addEventListener("click", closeUserModal);
  document.getElementById("user-modal-cancel")?.addEventListener("click", closeUserModal);

  document.getElementById("user-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("user-form-error");
    setMsg(errEl, "");
    const editId = document.getElementById("user-edit-id").value;
    const pwd = document.getElementById("user-password").value;

    try {
      if (editId) {
        const payload = {
          display_name: document.getElementById("user-display").value.trim(),
          role: document.getElementById("user-role").value
        };
        if (pwd) payload.password = pwd;
        await apiJson(`/api/admin/users/${editId}`, {
          method: "PUT",
          body: JSON.stringify(payload)
        });
      } else {
        await apiJson("/api/admin/users", {
          method: "POST",
          body: JSON.stringify({
            username: document.getElementById("user-username").value.trim(),
            display_name: document.getElementById("user-display").value.trim(),
            role: document.getElementById("user-role").value,
            password: pwd
          })
        });
      }
      closeUserModal();
      await loadAdminData();
    } catch (err) {
      setMsg(errEl, err.message);
    }
  });

  document.getElementById("settings-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("settings-error");
    const okEl = document.getElementById("settings-success");
    setMsg(errEl, "");
    setMsg(okEl, "");
    try {
      await apiJson("/api/admin/settings", {
        method: "PUT",
        body: JSON.stringify({
          siteTitle: document.getElementById("set-siteTitle").value.trim(),
          brandName: document.getElementById("set-brandName").value.trim(),
          headline: document.getElementById("set-headline").value.trim(),
          subtitle: document.getElementById("set-subtitle").value.trim(),
          footerNote: document.getElementById("set-footerNote").value.trim(),
          thMapDataBaseUrl: (document.getElementById("set-thMapDataBaseUrl")?.value || "").trim() || "/th-map/data"
        })
      });
      setMsg(okEl, "站点设置已保存，门户首页刷新即可生效。");
    } catch (err) {
      setMsg(errEl, err.message);
    }
  });


  document.getElementById("thmap-upload-btn")?.addEventListener("click", async () => {
    const errEl = document.getElementById("thmap-upload-error");
    const okEl = document.getElementById("thmap-upload-success");
    setMsg(errEl, "");
    setMsg(okEl, "");
    const fServers = document.getElementById("thmap-file-servers")?.files?.[0];
    const fTransfers = document.getElementById("thmap-file-transfers")?.files?.[0];
    const fSchedule = document.getElementById("thmap-file-schedule")?.files?.[0];
    if (!fServers && !fTransfers && !fSchedule) {
      setMsg(errEl, "请至少选择一个 JSON 文件");
      return;
    }
    const btn = document.getElementById("thmap-upload-btn");
    btn.disabled = true;
    try {
      const tasks = [];
      for (const [name, file] of [["servers.json", fServers], ["transfer_flows.json", fTransfers], ["activity_schedule.json", fSchedule]]) {
        if (!file) continue;
        const text = await file.text();
        tasks.push(
          fetch(`/api/admin/th-map/data/${name}`, {
            method: "PUT",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json" },
            body: text,
          }).then(async (r) => {
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(d.detail || `${name} 上传失败 (${r.status})`);
            return name;
          })
        );
      }
      const done = await Promise.all(tasks);
      await refreshThMapStatus();
      setMsg(okEl, `上传成功：${done.join("、")}，数据监控看板已立即生效。`);
    } catch (err) {
      setMsg(errEl, err.message);
    } finally {
      btn.disabled = false;
    }
  });


  document.getElementById("deploy-trigger-btn")?.addEventListener("click", async () => {
    const errEl = document.getElementById("deploy-error");
    const okEl = document.getElementById("deploy-success");
    setMsg(errEl, "");
    setMsg(okEl, "");
    const btn = document.getElementById("deploy-trigger-btn");
    btn.disabled = true;
    try {
      const res = await apiJson("/api/admin/deploy", { method: "POST" });
      const p = res.repos?.yudansan_aliyun || {};
      const t = res.repos?.th_map || {};
      setMsg(okEl, `更新完成：yudansan_aliyun(${p.old_rev}→${p.new_rev})，th_map(${t.old_rev}→${t.new_rev})。服务正在重启，请 3 秒后刷新页面。`);
      setTimeout(() => refreshDeployStatus(), 3500);
    } catch (err) {
      setMsg(errEl, err.message);
    } finally {
      btn.disabled = false;
    }
  });


  document.getElementById("relay-refresh-btn")?.addEventListener("click", () => {
    refreshQuotaRelayStatus();
  });

  document.getElementById("relay-token-input")?.addEventListener("input", (e) => {
    updateRelayCmd(e.target.value.trim());
  });

  document.getElementById("relay-copy-cmd-btn")?.addEventListener("click", async () => {
    const cmd = document.getElementById("relay-install-cmd")?.value || "";
    const okEl = document.getElementById("relay-success");
    const errEl = document.getElementById("relay-error");
    setMsg(errEl, "");
    try {
      await navigator.clipboard.writeText(cmd);
      setMsg(okEl, "已复制安装命令到剪贴板。");
    } catch {
      setMsg(errEl, "复制失败，请手动选中命令框复制。");
    }
  });

  async function submitRelayToken(payload) {
    const errEl = document.getElementById("relay-error");
    const okEl = document.getElementById("relay-success");
    setMsg(errEl, "");
    setMsg(okEl, "");
    try {
      const res = await apiJson("/api/admin/quota-relay/token", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      document.getElementById("relay-token-input").value = res.token;
      updateRelayCmd(res.token);
      setMsg(okEl, "RELAY_TOKEN 已更新并重启中转服务，请同步更新电脑端和手机端密钥。");
      await refreshQuotaRelayStatus();
    } catch (err) {
      setMsg(errEl, err.message);
    }
  }

  document.getElementById("relay-save-token-btn")?.addEventListener("click", () => {
    const token = (document.getElementById("relay-token-input")?.value || "").trim();
    submitRelayToken({ token });
  });

  document.getElementById("relay-gen-token-btn")?.addEventListener("click", () => {
    submitRelayToken({ generate: true });
  });

  document.getElementById("password-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("pwd-error");
    const okEl = document.getElementById("pwd-success");
    setMsg(errEl, "");
    setMsg(okEl, "");
    try {
      await apiJson("/api/auth/password", {
        method: "POST",
        body: JSON.stringify({
          old_password: document.getElementById("pwd-old").value,
          new_password: document.getElementById("pwd-new").value
        })
      });
      document.getElementById("pwd-old").value = "";
      document.getElementById("pwd-new").value = "";
      setMsg(okEl, "密码已更新。");
    } catch (err) {
      setMsg(errEl, err.message);
    }
  });

  bootstrap();
});
