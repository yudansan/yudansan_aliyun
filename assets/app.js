const FALLBACK_CONFIG = {
  siteTitle: "服务导航入口",
  brandName: "Cloud Portal",
  headline: "欢迎访问外部服务入口",
  subtitle: "统一入口门户，当前处于初始化阶段。后续新增的数据看板、业务工具与内部服务将陆续接入此处。",
  footerNote: "Cloud Entry Portal · Ready for Docker / FastAPI",
  user: null,
  modules: []
};

function updateClock() {
  const clockEl = document.getElementById("live-clock");
  if (!clockEl) return;
  const now = new Date();
  clockEl.textContent = now.toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false
  });
}

function createArrowIcon() {
  const span = document.createElement("span");
  span.className = "card-arrow";
  span.setAttribute("aria-hidden", "true");
  span.innerHTML =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  return span;
}

function openInfoModal(mod) {
  const modal = document.getElementById("info-modal");
  if (!modal) return;
  document.getElementById("modal-badge").textContent = mod.tag || "预留入口";
  document.getElementById("modal-title").textContent = mod.name;
  document.getElementById("modal-desc").textContent = mod.description || "该模块暂未接入具体服务地址。";
  document.getElementById("modal-hint").textContent =
    mod.hint || "可在管理后台中配置目标 URL 并把状态设为「已启用」。";
  modal.hidden = false;
  document.getElementById("modal-close")?.focus();
}

function closeInfoModal() {
  const modal = document.getElementById("info-modal");
  if (modal) modal.hidden = true;
}

function openLoginModal() {
  const modal = document.getElementById("login-modal");
  const err = document.getElementById("login-error");
  if (err) {
    err.hidden = true;
    err.textContent = "";
  }
  if (modal) {
    modal.hidden = false;
    document.getElementById("login-username")?.focus();
  }
}

function closeLoginModal() {
  const modal = document.getElementById("login-modal");
  if (modal) modal.hidden = true;
}

function renderAuthHeader(user) {
  const container = document.getElementById("auth-actions");
  if (!container) return;
  container.innerHTML = "";

  if (!user) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-header";
    btn.id = "open-login-btn";
    btn.textContent = "登录";
    btn.addEventListener("click", openLoginModal);
    container.appendChild(btn);
    return;
  }

  const userChip = document.createElement("span");
  userChip.className = "user-chip";
  userChip.textContent = user.display_name || user.username;
  container.appendChild(userChip);

  const adminLink = document.createElement("a");
  adminLink.href = "./admin.html";
  adminLink.className = "btn-header";
  adminLink.id = "goto-admin-link";
  adminLink.textContent = user.role === "admin" ? "管理后台" : "账号设置";
  container.appendChild(adminLink);

  const logoutBtn = document.createElement("button");
  logoutBtn.type = "button";
  logoutBtn.className = "btn-header-ghost";
  logoutBtn.id = "logout-btn";
  logoutBtn.textContent = "退出";
  logoutBtn.addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" });
    window.location.reload();
  });
  container.appendChild(logoutBtn);
}

function renderPortal(config) {
  document.title = `${config.siteTitle || "服务导航入口"} · ${config.brandName || "Cloud Portal"}`;

  const brandName = document.getElementById("brand-name");
  const heroTitle = document.getElementById("hero-title");
  const heroSubtitle = document.getElementById("hero-subtitle");
  const footerNote = document.getElementById("footer-note");
  const appVersion = document.getElementById("app-version");
  const moduleCount = document.getElementById("module-count");
  const grid = document.getElementById("module-grid");

  if (brandName && config.brandName) brandName.textContent = config.brandName;
  if (heroTitle && config.headline) heroTitle.textContent = config.headline;
  if (heroSubtitle && config.subtitle) heroSubtitle.textContent = config.subtitle;
  if (footerNote && config.footerNote) footerNote.textContent = config.footerNote;
  if (appVersion && config.version) appVersion.textContent = config.version;

  renderAuthHeader(config.user || null);

  const modules = Array.isArray(config.modules) ? config.modules : [];
  if (moduleCount) {
    const activeCount = modules.filter((m) => m.status === "active" && m.url).length;
    moduleCount.textContent =
      activeCount > 0 ? `${activeCount} 个已启用 / 共 ${modules.length} 个槽位` : `${modules.length} 个预留槽位`;
  }

  if (!grid) return;
  grid.innerHTML = "";

  if (modules.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "暂无可展示的模块，请登录后在管理后台添加。";
    grid.appendChild(empty);
    return;
  }

  modules.forEach((mod) => {
    const isActive = mod.status === "active" && Boolean(mod.url);
    const el = document.createElement(isActive ? "a" : "button");

    el.id = mod.id || `module-${Math.random().toString(36).slice(2, 8)}`;
    el.className = `module-card ${isActive ? "is-active" : "is-reserved"}`;
    el.setAttribute("role", "listitem");

    if (isActive) {
      el.href = mod.url;
      if (/^https?:\/\//i.test(mod.url)) {
        el.target = "_blank";
        el.rel = "noopener noreferrer";
      }
    } else {
      el.type = "button";
      el.addEventListener("click", () => openInfoModal(mod));
    }

    const body = document.createElement("div");

    const top = document.createElement("div");
    top.className = "card-top";

    const title = document.createElement("h3");
    title.className = "card-title";
    title.textContent = mod.name || "未命名模块";

    const badges = document.createElement("div");
    badges.className = "card-badges";

    if (mod.visibility === "auth") {
      const lockTag = document.createElement("span");
      lockTag.className = "card-tag card-tag-auth";
      lockTag.textContent = "仅登录";
      badges.appendChild(lockTag);
    }

    const tag = document.createElement("span");
    tag.className = "card-tag";
    tag.textContent = mod.tag || (isActive ? "已启用" : "预留入口");
    badges.appendChild(tag);

    top.appendChild(title);
    top.appendChild(badges);

    const desc = document.createElement("p");
    desc.className = "card-desc";
    desc.textContent = mod.description || "";

    body.appendChild(top);
    body.appendChild(desc);

    const footer = document.createElement("div");
    footer.className = "card-footer";

    const actionText = document.createElement("span");
    actionText.textContent = isActive ? "进入服务" : "查看接入说明";
    footer.appendChild(actionText);
    footer.appendChild(createArrowIcon());

    el.appendChild(body);
    el.appendChild(footer);
    grid.appendChild(el);
  });
}

async function loadPortal() {
  try {
    const res = await fetch(`/api/portal?_t=${Date.now()}`, {
      cache: "no-store",
      credentials: "same-origin"
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderPortal(data);
  } catch {
    try {
      const fallbackRes = await fetch("./config.json", { cache: "no-store" });
      const fallbackData = await fallbackRes.json();
      renderPortal(fallbackData);
    } catch {
      renderPortal(FALLBACK_CONFIG);
    }
  }
}

async function handleLoginSubmit(e) {
  e.preventDefault();
  const username = document.getElementById("login-username").value.trim();
  const password = document.getElementById("login-password").value;
  const errEl = document.getElementById("login-error");
  const submitBtn = document.getElementById("login-submit");

  errEl.hidden = true;
  submitBtn.disabled = true;
  submitBtn.textContent = "登录中...";

  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "登录失败");
    }
    document.getElementById("login-password").value = "";
    closeLoginModal();
    window.location.reload();
  } catch (err) {
    errEl.textContent = err.message || "登录失败";
    errEl.hidden = false;
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "登录";
  }
}

function init() {
  updateClock();
  setInterval(updateClock, 15000);

  document.getElementById("modal-close")?.addEventListener("click", closeInfoModal);
  document.getElementById("modal-confirm")?.addEventListener("click", closeInfoModal);
  document.getElementById("info-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "info-modal") closeInfoModal();
  });

  document.getElementById("login-close")?.addEventListener("click", closeLoginModal);
  document.getElementById("login-cancel")?.addEventListener("click", closeLoginModal);
  document.getElementById("login-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "login-modal") closeLoginModal();
  });
  document.getElementById("login-form")?.addEventListener("submit", handleLoginSubmit);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeInfoModal();
      closeLoginModal();
    }
  });

  loadPortal();
}

document.addEventListener("DOMContentLoaded", init);
