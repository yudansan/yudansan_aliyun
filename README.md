# Cloud Portal · 外部访问欢迎入口

轻量级浅色极简门户，内置 **FastAPI + SQLite 账号与模块管理系统**，适合作为云服务器外部访问的统一欢迎页与服务导航入口。

## 核心能力

- **公开欢迎页 + 登录门禁控制**：访客可浏览欢迎页与「公开可见」模块；登录后可解锁「仅登录后可见」模块。
- **在线管理后台（`/admin.html`）**：
  - **模块管理**：在线新增、编辑、删除、启用/停用入口模块，控制公开或仅登录可见，无需手动改服务器文件。
  - **账号管理**：仅管理员可创建/分配账号（关闭公开注册），支持启用/禁用、角色切换（管理员 / 普通成员）、重置密码与删除。
  - **站点设置**：在线修改页面标题、品牌名、主副标题与页脚文案。
  - **修改密码**：所有已登录用户均可在后台修改自己的密码。
- **数据持久化**：SQLite 数据库（`data/portal.db`）与会话密钥（`data/.secret_key`）均保存在 `data/` 目录，容器重建不丢数据。

## 目录结构

```
yudansan_aliyun/
├─ index.html           # 服务导航门户（/portal/）
├─ admin.html           # 在线管理后台
├─ monitor.html         # 云服务器监控页（/monitor/）
├─ welcome/             # 独立 3D 星尘圣诞树欢迎页（index.html 极速版 / gesture.html 摄像头手势版）
├─ config.json          # 首次启动时的默认种子配置
├─ assets/
│  ├─ style.css         # 浅色极简主题样式
│  ├─ monitor.css       # 服务器监控页样式
│  ├─ app.js            # 门户渲染与登录弹窗交互
│  ├─ admin.js          # 管理后台逻辑
│  └─ monitor.js        # 服务器监控轮询与 SVG 趋势图
├─ server/
│  ├─ app.py            # FastAPI 主程序（页面 + 鉴权 + 管理 + 监控 API）
│  ├─ auth.py           # PBKDF2 密码哈希与 HMAC 会话 Cookie
│  ├─ db.py             # SQLite 初始化与种子数据导入
│  └─ monitor.py        # 服务器指标采集与历史环形缓存（psutil / procfs）
├─ requirements.txt
├─ Dockerfile
├─ docker-compose.yml
└─ nginx.conf           # 宿主机 Nginx 反向代理参考配置
```

---

## 云服务器部署说明

### 方式一：Docker Compose 一键部署（推荐）

#### A. 全新部署

```bash
# 1. 拉取仓库
git clone https://github.com/yudansan/yudansan_aliyun.git
cd yudansan_aliyun

# 2. （推荐）配置管理员初始密码与会话密钥
cat > .env << 'EOF'
PORTAL_ADMIN_USER=admin
PORTAL_ADMIN_PASSWORD=请改为你的强密码
PORTAL_SECRET_KEY=请改为随机长字符串
EOF

# 3. 构建并后台启动（监听宿主机 80 端口）
docker compose up -d --build
```

#### B. 从旧版纯静态版升级

如果你之前已经用纯静态 `Dockerfile` 启动了名为 `cloud-portal` 的容器并占用了 `80` 端口：

```bash
cd yudansan_aliyun
git pull

# 停掉并移除旧版纯静态容器
docker rm -f cloud-portal

# 启动新版（带 FastAPI + SQLite 账号系统）
docker compose up -d --build
```

> **注意**：`PORTAL_ADMIN_USER` 和 `PORTAL_ADMIN_PASSWORD` 仅在首次启动（`data/portal.db` 尚不存在）时生效；后续请直接在网页后台修改密码或管理账号。

---

### 方式二：宿主机 Nginx 反向代理 + HTTPS（生产推荐）

如果云服务器上已经运行了宿主机 Nginx（或需要配置域名与 HTTPS 证书）：

1. 修改 `docker-compose.yml` 中的端口映射，改为仅监听本机回环地址，例如：
   ```yaml
   ports:
     - "127.0.0.1:8000:80"
   ```
2. 重启容器：`docker compose up -d --build`。
3. 参考 `nginx.conf` 配置宿主机 Nginx，将请求反代到 `http://127.0.0.1:8000`；如需后续接入其他子服务（如 `/th-map/`），可在同一个 `server` 块中继续追加 `location` 规则。
4. 使用 Certbot 申请免费 HTTPS 证书：
   ```bash
   sudo certbot --nginx -d 你的域名
   ```

---

### 阿里云安全组与防火墙检查

- 确保阿里云控制台 **安全组入方向** 已放行 `80`（HTTP）端口；如启用 HTTPS，需同时放行 `443` 端口。
- 若服务器开启了 `ufw` 或 `firewalld`，请确认对应端口已放行。

### 默认管理员账号

首次启动且数据库为空时，系统会自动创建管理员账号（未配置 `.env` 时使用以下默认值）：

- 用户名：`admin`
- 初始密码：`Admin@123456`

**请务必在首次登录后，点击右上角「管理后台」→「修改密码」立即更改默认密码。**

### 常用运维与备份命令

```bash
# 查看运行状态与日志
docker compose ps
docker compose logs -f --tail=100

# 更新代码并重启（data/ 目录自动保留）
git pull && docker compose up -d --build

# 备份 SQLite 数据库（账号与模块配置均在此文件）
cp data/portal.db data/portal.db.bak.$(date +%F)
```

### 本地开发调试

```bash
pip install -r requirements.txt
uvicorn server.app:app --reload --port 8000
```

---

## TH Map（主服态势图）接入与数据配置

本项目不内嵌 `th_map` 源码，而是通过外部目录挂载/引用独立的 `th_map` 仓库（默认读取同级目录 `../th_map`，或通过 `TH_MAP_DIR` / `TH_MAP_HOST_DIR` 指定），并挂载在 `/th-map/`（态势图）、`/th-map/schedule.html`（全服活动排期表）与 `/th-map/queries.html`（数据查询中心：普通与 KVK 世界 BOSS 排行榜）。

### 1. 云服务器目录准备

```bash
# 在同一个父目录下分别克隆两个仓库（yudansan_aliyun 与 th_map 保持同级）
git clone https://github.com/yudansan/yudansan_aliyun.git
git clone https://github.com/yudansan/th_map.git
cd yudansan_aliyun
docker compose up -d --build
```

### 2. 数据上传目录（FTP / SFTP）

- 服务启动时会自动创建数据目录：`./data/th_map/`（容器内为 `/app/data/th_map`，可通过环境变量 `TH_MAP_DATA_DIR` 自定义）。
- 后续可通过 HTTP 上传接口（`PUT /api/admin/th-map/data/{filename}`）或管理后台将本地生成的以下三个文件定期上传至云服务器 `yudansan_aliyun/data/th_map/` 目录即可（**无需重启服务**）：
  - `servers.json`
  - `transfer_flows.json`
  - `activity_schedule.json`
  - `world_boss_index.json` + `world_boss/<YYYY-MM-DD>.json`（增量 Gzip 上传，自动清理窗口外旧日榜）
  - `kvk_world_boss_index.json` + `kvk_world_boss/<YYYY-MM-DD>.json`（增量 Gzip 上传，自动清理窗口外旧日榜）

### 3. 数据地址配置

- **后端数据源目录**：在 `docker-compose.yml` 中通过 `TH_MAP_DATA_DIR` 配置（默认 `/app/data/th_map`）。
- **前端请求基地址**：默认请求 `/th-map/data`（即 `/th-map/data/servers.json`、`/th-map/data/transfer_flows.json` 与 `/th-map/data/activity_schedule.json`）。如需切换为外部 CDN/OSS 地址或其他路径，可直接登录 `/admin.html` → **「站点设置」** → 修改 **「TH Map 数据基地址（`thMapDataBaseUrl`）」** 并保存，前端会自动从 `/api/th-map/config` 读取最新地址。

