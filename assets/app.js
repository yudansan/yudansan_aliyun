const FALLBACK_CONFIG = {
  siteTitle: "服务导航入口",
  brandName: "Cloud Portal",
  headline: "欢迎访问外部服务入口",
  subtitle: "统一入口门户，当前处于初始化阶段。后续新增的数据看板、业务工具与内部服务将陆续接入此处。",
  footerNote: "Cloud Entry Portal · Ready for Nginx / Docker",
  modules: [
    {
      id: "mod-analytics",
      name: "数据监控看板",
      tag: "预留入口",
      status: "reserved",
      description: "用于接入各类业务态势监控、指标看板与数据分析页面。",
      url: "",
      hint: "可在 config.json 中配置 url 并把 status 改为 active 即可启用"
    },
    {
      id: "mod-tools",
      name: "实用工具集",
      tag: "预留入口",
      status: "reserved",
      description: "用于挂载日常运维、数据查询或自动化辅助工具。",
      url: "",
      hint: "支持内部路径（如 /tools/）或外部 HTTPS 链接"
    }
  ]
};

function updateClock() {
  const clockEl = document.getElementById("live-clock");
  if (!clockEl) return;
  const now = new Date();
  const formatted = now.toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false
  });
  clockEl.textContent = formatted;
}

function createArrowIcon() {
  const span = document.createElement("span");
  span.className = "card-arrow";
  span.setAttribute("aria-hidden", "true");
  span.innerHTML =
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M5 12h14M13 6l6 6-6 6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  return span;
}

function openModal(mod) {
  const modal = document.getElementById("info-modal");
  const badge = document.getElementById("modal-badge");
  const title = document.getElementById("modal-title");
  const desc = document.getElementById("modal-desc");
  const hint = document.getElementById("modal-hint");

  if (!modal) return;
  badge.textContent = mod.tag || "预留入口";
  title.textContent = mod.name;
  desc.textContent = mod.description || "该模块暂未接入具体服务地址。";
  hint.textContent = mod.hint || "在 config.json 中配置 url 并将 status 设为 active 后即可跳转访问。";

  modal.hidden = false;
  document.getElementById("modal-close")?.focus();
}

function closeModal() {
  const modal = document.getElementById("info-modal");
  if (modal) modal.hidden = true;
}

function renderPortal(config) {
  document.title = `${config.siteTitle || "服务导航入口"} · ${config.brandName || "Cloud Portal"}`;

  const brandName = document.getElementById("brand-name");
  const heroTitle = document.getElementById("hero-title");
  const heroSubtitle = document.getElementById("hero-subtitle");
  const footerNote = document.getElementById("footer-note");
  const moduleCount = document.getElementById("module-count");
  const grid = document.getElementById("module-grid");

  if (brandName && config.brandName) brandName.textContent = config.brandName;
  if (heroTitle && config.headline) heroTitle.textContent = config.headline;
  if (heroSubtitle && config.subtitle) heroSubtitle.textContent = config.subtitle;
  if (footerNote && config.footerNote) footerNote.textContent = config.footerNote;

  const modules = Array.isArray(config.modules) ? config.modules : [];
  if (moduleCount) {
    const activeCount = modules.filter((m) => m.status === "active" && m.url).length;
    moduleCount.textContent =
      activeCount > 0 ? `${activeCount} 个已启用 / 共 ${modules.length} 个槽位` : `${modules.length} 个预留槽位`;
  }

  if (!grid) return;
  grid.innerHTML = "";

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
      el.addEventListener("click", () => openModal(mod));
    }

    const body = document.createElement("div");

    const top = document.createElement("div");
    top.className = "card-top";

    const title = document.createElement("h3");
    title.className = "card-title";
    title.textContent = mod.name || "未命名模块";

    const tag = document.createElement("span");
    tag.className = "card-tag";
    tag.textContent = mod.tag || (isActive ? "已启用" : "预留入口");

    top.appendChild(title);
    top.appendChild(tag);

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

async function init() {
  updateClock();
  setInterval(updateClock, 15000);

  document.getElementById("modal-close")?.addEventListener("click", closeModal);
  document.getElementById("modal-confirm")?.addEventListener("click", closeModal);
  document.getElementById("info-modal")?.addEventListener("click", (e) => {
    if (e.target.id === "info-modal") closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });

  try {
    const res = await fetch("./config.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const config = await res.json();
    renderPortal(config);
  } catch {
    renderPortal(FALLBACK_CONFIG);
  }
}

document.addEventListener("DOMContentLoaded", init);
